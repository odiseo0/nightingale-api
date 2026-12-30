import ipaddress
import math
import re
from urllib.parse import urlparse

from pydantic import SecretStr

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_IDENTIFIER_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def normalize_optional_text(
    value: str | None, *, label: str, forbid_whitespace: bool = False
) -> str | None:
    if value is None:
        return None
    if has_control_chars(value):
        raise ValueError(f"{label} contiene caracteres no válidos")
    stripped = value.strip()
    if not stripped:
        return None
    if forbid_whitespace and any(ch.isspace() for ch in stripped):
        raise ValueError(f"{label} no debe contener espacios")
    return stripped


def normalize_optional_secret(
    value: SecretStr | str | None, *, label: str
) -> SecretStr | None:
    if value is None:
        return None
    raw = value.get_secret_value() if isinstance(value, SecretStr) else value
    if has_control_chars(raw):
        raise ValueError(f"{label} contiene caracteres no válidos")
    stripped = raw.strip()
    if not stripped:
        return None
    return SecretStr(stripped)


def secret_to_str(value: SecretStr | str | None) -> str | None:
    if value is None:
        return None
    raw = value.get_secret_value() if isinstance(value, SecretStr) else value
    stripped = raw.strip()
    return stripped if stripped else None


def validate_single_email_address(value: str, *, label: str) -> str:
    if has_control_chars(value):
        raise ValueError(f"{label} no es válido")
    stripped = value.strip()
    if (
        not stripped
        or any(ch.isspace() for ch in stripped)
        or "," in stripped
        or ";" in stripped
    ):
        raise ValueError(f"{label} no es válido")
    parts = stripped.split("@")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError(f"{label} no es válido")
    domain = parts[1].lower()
    if domain != "localhost" and (
        "." not in domain
        or domain.startswith(".")
        or domain.endswith(".")
        or ".." in domain
    ):
        raise ValueError(f"{label} no es válido")
    return stripped


def validate_identifier_segment(value: str, *, label: str) -> str:
    if has_control_chars(value):
        raise ValueError(f"{label} contiene caracteres no válidos")
    stripped = value.strip()
    if (
        not stripped
        or stripped in (".", "..")
        or not _IDENTIFIER_SEGMENT_RE.fullmatch(stripped)
    ):
        raise ValueError(f"{label} no es un identificador válido")
    return stripped


def normalize_smtp_host(value: str | None, *, label: str = "SMTP_HOST") -> str | None:
    normalized = normalize_optional_text(value, label=label, forbid_whitespace=True)
    if normalized is None:
        return None
    if normalized.startswith("[") or normalized.endswith("]"):
        if not (normalized.startswith("[") and normalized.endswith("]")):
            raise ValueError(f"{label} no es válido")
        inner = normalized[1:-1]
        try:
            ipaddress.IPv6Address(inner)
        except ValueError as error:
            raise ValueError(f"{label} no es válido") from error
        return inner
    return normalized


def validate_http_endpoint(
    value: str, *, label: str, forbid_path: bool = False
) -> str:
    if has_control_chars(value):
        raise ValueError(f"{label} no es válido")
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{label} no es válido")
    url = urlparse(stripped)
    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.username is not None
        or url.password is not None
        or url.query
        or url.fragment
        or (url.port is not None and not 1 <= url.port <= 65535)
    ):
        raise ValueError(f"{label} no es válido")
    if forbid_path and url.path not in ("", "/"):
        raise ValueError(f"{label} no debe incluir ruta base")
    return stripped.rstrip("/")


def validate_positive_timeout(value: float, *, label: str) -> float:
    if isinstance(value, bool) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{label} must be a finite positive number")
    return float(value)
