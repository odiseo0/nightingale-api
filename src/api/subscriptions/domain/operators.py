from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    ConfigDict,
    Field,
    StringConstraints,
    field_serializer,
)

from src.core.schema import BaseModel

# Closed platform actions (api-v1.md §14.1); separate from account RBAC (D23).
OperatorAction = Literal["review", "catalog", "rates", "operators", "metrics"]

OperatorStatus = Literal["active", "revoked"]


class OperatorModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlatformOperator(OperatorModel):
    """Platform actor for subscription review; never a member of any account."""

    operator_id: UUID
    display_name: Annotated[str, Field(min_length=1)]
    actions: Annotated[frozenset[OperatorAction], Field(min_length=1)]
    status: OperatorStatus = "active"
    version: Annotated[int, Field(ge=1)] = 1


class OperatorAccessDeniedError(PermissionError):
    pass


def ensure_operator_action(
    operator: PlatformOperator, credential_revoked: bool, action: OperatorAction
) -> None:
    """Every operator request re-checks identity, credential and action (D23)."""
    if operator.status != "active" or credential_revoked:
        raise OperatorAccessDeniedError("operator credential is not valid")

    if action not in operator.actions:
        raise OperatorAccessDeniedError(f"operator lacks the {action} action")


def revoke_operator(operator: PlatformOperator) -> PlatformOperator:
    if operator.status == "revoked":
        raise OperatorAccessDeniedError("operator is already revoked")

    return operator.model_copy(
        update={"status": "revoked", "version": operator.version + 1}
    )


class OperatorCreateRequest(OperatorModel):
    operation_id: UUID
    oidc_issuer: str = Field(min_length=1)
    oidc_subject: str = Field(min_length=1)
    display_name: str = Field(min_length=1)
    actions: frozenset[OperatorAction] = Field(min_length=1)


class OperatorView(OperatorModel):
    operator_id: UUID
    display_name: str
    actions: list[str]
    status: Literal["active", "revoked"]
    version: int


class OperatorResponse(OperatorModel):
    operator: OperatorView


class OperatorPage(OperatorModel):
    items: list[OperatorView]
    total: int


class OperatorTokenIssued(OperatorModel):
    token_type: Literal["Bearer"] = "Bearer"
    access_token: str = Field(repr=False)
    operator_id: UUID
    issued_at: datetime


class OperatorLoginRequest(OperatorModel):
    identifier: str = Field(min_length=1, max_length=254)
    password: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=1, max_length=1024)
    ] = Field(repr=False)


class OperatorMfaRequest(OperatorModel):
    challenge_id: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=1, max_length=256)
    ]
    code: str = Field(min_length=1, max_length=32)


class OperatorLoginAuthenticated(OperatorModel):
    status: Literal["authenticated"] = "authenticated"
    credential: OperatorTokenIssued


class OperatorLoginMfaRequired(OperatorModel):
    status: Literal["mfa_required"] = "mfa_required"
    challenge_id: Annotated[str, StringConstraints(strip_whitespace=False)]
    methods: list[str]
    expires_at: AwareDatetime

    @field_serializer("expires_at")
    def serialize_expires_at(self, value: datetime) -> str:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


OperatorLoginResponse = Annotated[
    OperatorLoginAuthenticated | OperatorLoginMfaRequired,
    Field(discriminator="status"),
]
