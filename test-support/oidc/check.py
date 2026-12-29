import base64
import hashlib
import json
import os
import secrets
import ssl
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

import httpx

ROOT = Path(__file__).resolve().parents[2]
# Use `localhost` rather than `127.0.0.1` so TLS sends SNI and Authentik's router
# serves the Brand certificate instead of the hardcoded fallback certificate.
BASE_URL = os.environ.get(
    "NIGHTINGALE_AUTHENTIK_BASE_URL", "https://localhost:19443"
).rstrip("/")
ISSUER = f"{BASE_URL}/application/o/nightingale-test/"
JWKS_URI = f"{ISSUER}jwks/"
FLOW_SLUG = "default-authentication-flow"
INVALIDATION_FLOW_SLUG = "default-invalidation-flow"
CLIENT_ID = "nightingale-desktop-test"
REDIRECT_URI = "http://127.0.0.1:18765/callback"

FIXTURE_USERS = [
    {"username": "fixture-owner", "password": "Fixture-only-2026!"},
    {"username": "fixture-assistant", "password": "Fixture-only-2026!"},
    {"username": "fixture-outsider", "password": "Fixture-only-2026!"},
]
OPERATOR_USER = {"username": "fixture-operator", "password": "Fixture-only-2026!"}


def resolve_certificate() -> Path:
    configured = os.environ.get("OIDC_TLS_CA_FILE")
    if configured:
        candidate = Path(configured)
        if not candidate.is_absolute():
            candidate = ROOT / candidate
        if candidate.is_file():
            return candidate

    certificate = ROOT / ".tmp/authentik-certs/nightingale-fixture/fullchain.pem"
    if not certificate.is_file():
        certificate.parent.mkdir(parents=True, exist_ok=True)
        exported = subprocess.run(
            [
                "docker",
                "compose",
                "cp",
                "authentik-server:/certs/nightingale-fixture/fullchain.pem",
                str(certificate),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert exported.returncode == 0, (
            exported.stderr
            or exported.stdout
            or "Failed to export Authentik CA certificate"
        )

    assert certificate.is_file(), f"Authentik CA certificate not found: {certificate}"
    return certificate


def _same_origin(target: str) -> str | None:
    resolved = urljoin(f"{BASE_URL}/", target)
    base_parts = urlparse(BASE_URL)
    target_parts = urlparse(resolved)
    if (target_parts.scheme, target_parts.netloc) != (
        base_parts.scheme,
        base_parts.netloc,
    ):
        return None
    return resolved


def _step_flow(
    client: httpx.Client,
    method: str,
    path: str,
    payload: dict[str, str] | None = None,
) -> dict[str, object]:
    headers = {"Accept": "application/json", "Referer": f"{BASE_URL}/"}
    if method == "POST":
        headers["X-CSRFToken"] = client.cookies.get("authentik_csrf", "")
    response = client.request(method, path, json=payload, headers=headers)
    for _ in range(5):
        if response.status_code not in (301, 302, 303):
            break
        location = response.headers.get("location")
        assert location, "Redirect without Location header"
        next_url = _same_origin(location)
        assert next_url is not None, (
            f"Unexpected cross-origin flow redirect: {location}"
        )
        response = client.get(
            next_url, headers={"Accept": "application/json", "Referer": f"{BASE_URL}/"}
        )
    assert response.status_code in (200, 400), (
        f"Flow Executor HTTP {response.status_code}"
    )
    return response.json()


def flow_login(client: httpx.Client, user: dict[str, str]) -> dict[str, object]:
    flow_path = f"{BASE_URL}/api/v3/flows/executor/{FLOW_SLUG}/?query="
    stage = _step_flow(client, "GET", flow_path)
    assert stage.get("component") == "ak-stage-identification", stage

    ident_payload = {
        "component": "ak-stage-identification",
        "uid_field": user["username"],
    }
    if stage.get("password_fields") is True:
        ident_payload["password"] = user["password"]
    stage = _step_flow(client, "POST", flow_path, ident_payload)
    assert not stage.get("response_errors"), stage

    if stage.get("component") == "ak-stage-password":
        stage = _step_flow(
            client,
            "POST",
            flow_path,
            {"component": "ak-stage-password", "password": user["password"]},
        )
        assert not stage.get("response_errors"), stage

    assert (
        stage.get("component") == "xak-flow-redirect"
        and stage.get("final_redirect") is True
    ), stage
    me = client.get(
        f"{BASE_URL}/api/v3/core/users/me/", headers={"Accept": "application/json"}
    )
    assert me.status_code == 200, f"/users/me returned {me.status_code}"
    return me.json()["user"]


def authorize(
    client: httpx.Client, endpoint: str, user: dict[str, str]
) -> tuple[str, str]:
    me = client.get(
        f"{BASE_URL}/api/v3/core/users/me/", headers={"Accept": "application/json"}
    )
    if (
        me.status_code != 200
        or me.json().get("user", {}).get("username") != user["username"]
    ):
        flow_login(client, user)

    verifier = secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    state = secrets.token_urlsafe(24)
    response = client.get(
        endpoint,
        params={
            "client_id": CLIENT_ID,
            "redirect_uri": REDIRECT_URI,
            "response_type": "code",
            "scope": "openid profile email nightingale-api",
            "state": state,
            "nonce": secrets.token_urlsafe(24),
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        },
        follow_redirects=False,
    )
    callback = urlparse(REDIRECT_URI)
    for _ in range(5):
        if response.status_code not in (301, 302, 303):
            break
        location = urlparse(response.headers["location"])
        if (location.scheme, location.netloc, location.path) == (
            callback.scheme,
            callback.netloc,
            callback.path,
        ):
            query = parse_qs(location.query)
            assert query.get("state") == [state], "Authorization state changed"
            assert "code" in query, f"Authorization error redirect: {query}"
            return query["code"][0], verifier
        next_url = _same_origin(response.headers["location"])
        assert next_url is not None, (
            f"Unexpected authorize redirect: {response.headers['location']}"
        )
        response = client.get(next_url, follow_redirects=False)

    raise AssertionError(
        f"PKCE authorize did not redirect to callback (HTTP {response.status_code})"
    )


def exchange(
    client: httpx.Client, endpoint: str, code: str, verifier: str
) -> httpx.Response:
    return client.post(
        endpoint,
        data={
            "client_id": CLIENT_ID,
            "grant_type": "authorization_code",
            "redirect_uri": REDIRECT_URI,
            "code": code,
            "code_verifier": verifier,
        },
    )


def main() -> None:
    certificate = resolve_certificate()
    tls = ssl.create_default_context(cafile=str(certificate))
    subjects: set[str] = set()
    authorization = ""
    token_endpoint = ""

    for user in [*FIXTURE_USERS, OPERATOR_USER]:
        with httpx.Client(
            timeout=15, trust_env=False, verify=tls, follow_redirects=False
        ) as client:
            response = client.get(f"{ISSUER}.well-known/openid-configuration")
            assert response.status_code == 200, "Authentik discovery failed"

            discovery = response.json()
            assert discovery["issuer"] == ISSUER
            assert discovery["jwks_uri"] == JWKS_URI

            jwks = client.get(JWKS_URI).json()
            rsa_keys = [
                k
                for k in jwks.get("keys", [])
                if k.get("kty") == "RSA" and k.get("alg", "RS256") == "RS256"
            ]
            assert rsa_keys, "Authentik JWKS missing RS256 RSA key"

            authorization = discovery["authorization_endpoint"]
            token_endpoint = discovery["token_endpoint"]

            me_user = flow_login(client, user)
            uid = me_user["uid"]
            assert isinstance(uid, str) and uid

            code, verifier = authorize(client, authorization, user)
            response = exchange(client, token_endpoint, code, verifier)
            assert response.status_code == 200, (
                f"PKCE code exchange failed: {response.text}"
            )

            token = response.json()["access_token"]
            raw_header, payload, _ = token.split(".")
            header = json.loads(
                base64.urlsafe_b64decode(raw_header + "=" * (-len(raw_header) % 4))
            )
            claims = json.loads(
                base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
            )

            assert header.get("alg") == "RS256", header
            assert claims["iss"] == ISSUER
            audience = claims["aud"]
            assert "nightingale-api" in (
                audience if isinstance(audience, list) else [audience]
            )
            assert claims.get("azp") == CLIENT_ID
            assert claims["sub"] == uid, (
                f"JWT sub {claims['sub']!r} != users/me uid {uid!r}"
            )

            subjects.add(claims["sub"])

            reused = exchange(client, token_endpoint, code, verifier)
            assert reused.status_code == 400, "Provider accepted a reused code"

            code, _ = authorize(client, authorization, user)
            bad_verifier = exchange(
                client, token_endpoint, code, secrets.token_urlsafe(48)
            )
            assert bad_verifier.status_code == 400, (
                "Provider accepted the wrong verifier"
            )

    assert len(subjects) == len(FIXTURE_USERS) + 1, "Fixture users share a subject"

    # Verify wrong password triggers response_errors in Flow Executor and password grant is rejected.
    with httpx.Client(
        timeout=15, trust_env=False, verify=tls, follow_redirects=False
    ) as client:
        flow_path = f"{BASE_URL}/api/v3/flows/executor/{FLOW_SLUG}/?query="
        stage = _step_flow(client, "GET", flow_path)
        if stage.get("password_fields") is True:
            bad = _step_flow(
                client,
                "POST",
                flow_path,
                {
                    "component": "ak-stage-identification",
                    "uid_field": FIXTURE_USERS[0]["username"],
                    "password": "Wrong-password!",
                },
            )
        else:
            _step_flow(
                client,
                "POST",
                flow_path,
                {
                    "component": "ak-stage-identification",
                    "uid_field": FIXTURE_USERS[0]["username"],
                },
            )
            bad = _step_flow(
                client,
                "POST",
                flow_path,
                {"component": "ak-stage-password", "password": "Wrong-password!"},
            )
        assert (
            bad.get("response_errors") and bad.get("component") != "xak-flow-redirect"
        )

        grant = client.post(
            token_endpoint,
            data={
                "client_id": CLIENT_ID,
                "grant_type": "password",
                "username": FIXTURE_USERS[0]["username"],
                "password": FIXTURE_USERS[0]["password"],
            },
        )
        assert grant.status_code == 400, "Provider accepted a password grant"

    print(
        "Authentik OIDC checks passed (RS256, sub == uid, Flow Executor, PKCE S256 "
        "for four fixture users; reused codes, wrong verifiers, bad password and password grants rejected)."
    )


if __name__ == "__main__":
    main()
