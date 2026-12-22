import re
from urllib.parse import urlparse

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.settings.api_settings import api_settings

_FLOW_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def _validate_http_endpoint(value: str | None) -> str | None:
    if value is None:
        return None

    url = urlparse(value)

    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.username is not None
        or url.password is not None
        or url.query
        or url.fragment
        or (url.port is not None and not 1 <= url.port <= 65535)
    ):
        raise ValueError("El endpoint OIDC no es válido")

    if url.scheme == "http" and (
        api_settings.environment == "production"
        or url.hostname not in ("localhost", "127.0.0.1", "::1")
    ):
        raise ValueError("OIDC requiere HTTPS fuera de loopback local")

    return value


class OIDCSettings(BaseSettings):
    issuer: str | None = None
    jwks_uri: str | None = None
    public_client_id: str = "nightingale-desktop-test"
    audience: str = "nightingale-api"
    tls_ca_file: str | None = None
    authentik_base_url: str | None = None
    authentik_flow_slug: str = "default-authentication-flow"
    authentik_invalidation_flow_slug: str = "default-invalidation-flow"
    authentik_mfa_ttl_seconds: int = Field(default=300, ge=30, le=900)
    authentik_timeout_seconds: float = Field(default=10.0, gt=0, le=30.0)
    authentik_api_token: str | None = Field(default=None, repr=False)
    authentik_register_rate_limit: int = Field(default=10, ge=1, le=1000)
    authentik_register_rate_window_seconds: int = Field(default=600, ge=10, le=86400)

    @property
    def effective_issuer(self) -> str | None:
        return self.issuer or self.authentik_base_url

    @field_validator("authentik_api_token")
    @classmethod
    def normalize_authentik_api_token(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in stripped):
            raise ValueError("El token de API de Authentik no es válido")
        return stripped

    @field_validator("issuer", "jwks_uri")
    @classmethod
    def validate_endpoint(cls, value: str | None) -> str | None:
        return _validate_http_endpoint(value)

    @field_validator("authentik_base_url")
    @classmethod
    def validate_authentik_base_url(cls, value: str | None) -> str | None:
        validated = _validate_http_endpoint(value)
        return validated.rstrip("/") if validated is not None else None

    @field_validator("authentik_flow_slug", "authentik_invalidation_flow_slug")
    @classmethod
    def validate_flow_slug(cls, value: str) -> str:
        if not _FLOW_SLUG_RE.fullmatch(value):
            raise ValueError("El slug de flujo Authentik no es válido")
        return value

    model_config = SettingsConfigDict(
        env_prefix="OIDC_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )


oidc_settings = OIDCSettings()
