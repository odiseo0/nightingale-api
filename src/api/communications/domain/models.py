import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator, model_validator

from src.core.schema import BaseModel

_TEMPLATE_LANGUAGE_RE = re.compile(r"^[a-z]{2}(?:_[A-Z]{2})?$")

CommunicationChannel = Literal["whatsapp", "email"]
CommunicationJobKind = Literal[
    "appointment_reminder",
    "billing_grant",
    "document_grant",
    "inventory_restock_order",
    "subscription_notice",
    "account_invitation",
    "device_security_alert",
    "neutral_follow_up",
    "waitlist_offer",
]
CommunicationJobStatus = Literal[
    "scheduled",
    "queued",
    "processing",
    "sent",
    "retry_pending",
    "outcome_unknown",
    "delivered",
    "read",
    "responded",
    "failed",
    "cancelled",
]
CommunicationAttemptOutcome = Literal[
    "sent",
    "temp_failure",
    "perm_failure",
    "outcome_unknown",
    "cancelled_pre_send",
]
PreferredChannel = Literal["whatsapp", "email", "both"]

# State machine from docs/communications.md §5.3.
# Critically, outcome_unknown CANNOT transition directly to processing or queued
# without first reconciling against the provider (CM-D06).
# Out-of-order read webhooks on sent jobs and retry exhaustion -> failed are allowed.
ALLOWED_JOB_TRANSITIONS: dict[CommunicationJobStatus, frozenset[CommunicationJobStatus]] = {
    "scheduled": frozenset({"queued", "cancelled"}),
    "queued": frozenset({"processing", "cancelled"}),
    "processing": frozenset(
        {"sent", "retry_pending", "outcome_unknown", "failed", "cancelled"}
    ),
    "retry_pending": frozenset({"processing", "cancelled", "failed"}),
    "outcome_unknown": frozenset({"sent", "retry_pending", "failed"}),
    "sent": frozenset({"delivered", "read", "failed", "responded"}),
    "delivered": frozenset({"read", "responded"}),
    "read": frozenset({"responded"}),
    "responded": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
}


class InvalidJobTransitionError(ValueError):
    """Raised when a communication_jobs state transition violates CM-D06."""


def can_transition_job(
    current: CommunicationJobStatus, target: CommunicationJobStatus
) -> bool:
    return target in ALLOWED_JOB_TRANSITIONS[current]


def assert_valid_job_transition(
    current: CommunicationJobStatus, target: CommunicationJobStatus
) -> None:
    if not can_transition_job(current, target):
        raise InvalidJobTransitionError(
            f"Illegal communication job transition: {current} -> {target}"
        )


class AccountCommunicationSettingsView(BaseModel):
    account_id: UUID
    reminder_offsets_minutes: list[int] = Field(default_factory=list)
    quiet_start_min: int | None = Field(default=None, ge=0, le=1439)
    quiet_end_min: int | None = Field(default=None, ge=0, le=1439)
    email_fallback_enabled: bool = True
    template_language: str = "es"
    provider_phone_number_id: str | None = None
    version: int = Field(ge=1)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reminder_offsets_minutes", mode="before")
    @classmethod
    def _reject_bool_offsets(cls, value: object) -> object:
        if isinstance(value, list):
            for item in value:
                if isinstance(item, bool):
                    raise ValueError("reminder_offsets_minutes must not contain booleans")
        return value

    @model_validator(mode="after")
    def _validate_settings_invariants(self) -> "AccountCommunicationSettingsView":
        seen: set[int] = set()
        for offset in self.reminder_offsets_minutes:
            if isinstance(offset, bool) or offset <= 0:
                raise ValueError("reminder_offsets_minutes values must be positive ints")
            if offset in seen:
                raise ValueError("reminder_offsets_minutes must not contain duplicates")
            seen.add(offset)

        if (self.quiet_start_min is None) != (self.quiet_end_min is None):
            raise ValueError(
                "quiet_start_min and quiet_end_min must both be set or both be null"
            )
        if (
            self.quiet_start_min is not None
            and self.quiet_start_min == self.quiet_end_min
        ):
            raise ValueError("quiet_start_min and quiet_end_min must differ")

        if not _TEMPLATE_LANGUAGE_RE.fullmatch(self.template_language):
            raise ValueError("template_language must match 'xx' or 'xx_YY'")
        return self


class PatientCommunicationPreferencesView(BaseModel):
    account_id: UUID
    patient_id: UUID
    whatsapp_opt_out: bool = False
    email_opt_out: bool = False
    preferred_channel: PreferredChannel = "whatsapp"
    opt_out_reason: str | None = None
    updated_at: datetime
    version: int = Field(ge=1)

    model_config = ConfigDict(extra="forbid")


class CommunicationJobSummary(BaseModel):
    id: UUID
    account_id: UUID | None
    job_kind: CommunicationJobKind
    channel: CommunicationChannel
    status: CommunicationJobStatus
    scheduled_at: datetime
    attempts_count: int = Field(ge=0)
    last_error_code: str | None = None
    delivered_at: datetime | None = None
    read_at: datetime | None = None
    responded_at: datetime | None = None
    cancelled_at: datetime | None = None

    model_config = ConfigDict(extra="forbid")
