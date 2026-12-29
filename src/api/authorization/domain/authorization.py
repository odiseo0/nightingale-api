import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    UUID7,
    AwareDatetime,
    ConfigDict,
    Field,
    StringConstraints,
    field_serializer,
    field_validator,
)

from src.core.schema import AdministrativeResponse, BaseModel

_EMAIL_LOCAL_RE = re.compile(r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+$")
_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


@dataclass(frozen=True, slots=True)
class ExternalIdentity:
    issuer: str
    subject: str
    display_name: str


@dataclass(frozen=True, slots=True)
class AuthenticatedActor:
    user_id: UUID
    device_id: UUID
    token_id: UUID


class DeviceRegistrationRequest(BaseModel):
    device_name: str = Field(min_length=1)
    client_version: str = Field(min_length=1)
    local_schema_version: int = Field(strict=True, gt=0, le=2_147_483_647)

    model_config = ConfigDict(extra="forbid")


class TokenRotationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DeviceTokenIssued(BaseModel):
    token_type: Literal["Bearer"] = "Bearer"
    access_token: Annotated[str, StringConstraints(strip_whitespace=False)] = Field(
        repr=False
    )
    token_id: UUID7
    device_id: UUID7
    user_id: UUID7
    issued_at: AwareDatetime

    @field_serializer("issued_at")
    def serialize_issued_at(self, value: datetime) -> str:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class AuthConfigResponse(BaseModel):
    issuer: Annotated[str, StringConstraints(strip_whitespace=False)]
    public_client_id: Annotated[str, StringConstraints(strip_whitespace=False)]
    audience: Annotated[str, StringConstraints(strip_whitespace=False)]
    authorization_flow: Literal["authorization_code"] = "authorization_code"
    pkce_method: Literal["S256"] = "S256"
    authentication_mode: Literal["native_credentials"] = "native_credentials"
    mfa_supported: bool = True
    registration_supported: bool = False


class NativeRegisterRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=150)
    email: str = Field(min_length=3, max_length=254)
    username: str = Field(min_length=3, max_length=150, pattern=r"^[A-Za-z0-9._@+-]+$")
    password: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=8, max_length=1024)
    ] = Field(repr=False)
    device_name: str = Field(min_length=1, max_length=150)
    client_version: str = Field(min_length=1, max_length=64)
    local_schema_version: int = Field(strict=True, gt=0, le=2_147_483_647)

    @field_validator("full_name", "device_name", "client_version", mode="before")
    @classmethod
    def validate_no_control_chars(cls, value: object) -> object:
        if isinstance(value, str) and any(
            ord(ch) < 32 or ord(ch) == 127 for ch in value
        ):
            raise ValueError("El campo contiene caracteres no válidos")
        return value

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        normalized = value.lower()
        if (
            any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in normalized)
            or normalized.count("@") != 1
        ):
            raise ValueError("El correo electrónico no es válido")
        local, domain = normalized.split("@", 1)
        if (
            not local
            or not domain
            or len(local) > 64
            or len(domain) > 253
            or local.startswith(".")
            or local.endswith(".")
            or ".." in local
            or _EMAIL_LOCAL_RE.fullmatch(local) is None
        ):
            raise ValueError("El correo electrónico no es válido")
        labels = domain.split(".")
        if (
            len(labels) < 2
            or any(_DOMAIN_LABEL_RE.fullmatch(label) is None for label in labels)
            or len(labels[-1]) < 2
            or labels[-1].isdigit()
        ):
            raise ValueError("El correo electrónico no es válido")
        return normalized

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.lower()

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("La contraseña no es válida")
        return value

    model_config = ConfigDict(extra="forbid")


class NativeLoginRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=254)
    password: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=1, max_length=1024)
    ] = Field(repr=False)
    device_name: str = Field(min_length=1)
    client_version: str = Field(min_length=1)
    local_schema_version: int = Field(strict=True, gt=0, le=2_147_483_647)

    model_config = ConfigDict(extra="forbid")


class NativeMfaRequest(BaseModel):
    challenge_id: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=1, max_length=256)
    ]
    code: str = Field(min_length=1, max_length=32)

    model_config = ConfigDict(extra="forbid")


class NativeLoginAuthenticated(BaseModel):
    status: Literal["authenticated"] = "authenticated"
    oidc_issuer: Annotated[str, StringConstraints(strip_whitespace=False)]
    oidc_subject: Annotated[str, StringConstraints(strip_whitespace=False)]
    display_name: str
    credential: DeviceTokenIssued


class NativeLoginMfaRequired(BaseModel):
    status: Literal["mfa_required"] = "mfa_required"
    challenge_id: Annotated[str, StringConstraints(strip_whitespace=False)]
    methods: list[str]
    expires_at: AwareDatetime

    @field_serializer("expires_at")
    def serialize_expires_at(self, value: datetime) -> str:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


NativeLoginResponse = Annotated[
    NativeLoginAuthenticated | NativeLoginMfaRequired,
    Field(discriminator="status"),
]


class UserIdentity(BaseModel):
    id: UUID7
    display_name: str
    status: Literal["active", "inactive"]
    oidc_issuer: Annotated[str, StringConstraints(strip_whitespace=False)]
    oidc_subject: Annotated[str, StringConstraints(strip_whitespace=False)]
    version: int


class DeviceResponse(AdministrativeResponse):
    id: UUID7
    user_id: UUID7
    display_name: str
    status: Literal["active", "revoked"]
    client_version: str
    local_schema_version: int
    last_seen_at: AwareDatetime | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int
