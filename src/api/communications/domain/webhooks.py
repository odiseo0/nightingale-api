import hashlib
from typing import Literal

from pydantic import ConfigDict, Field

from src.core.schema import BaseModel

KapsoWebhookEventType = Literal[
    "whatsapp.message.received",
    "whatsapp.message.sent",
    "whatsapp.message.delivered",
    "whatsapp.message.read",
    "whatsapp.message.failed",
]


class KapsoButtonReply(BaseModel):
    id: str = Field(min_length=1, max_length=256)
    title: str = Field(min_length=1, max_length=256)

    model_config = ConfigDict(extra="ignore")


class KapsoInteractivePayload(BaseModel):
    type: str = Field(min_length=1, max_length=64)
    button_reply: KapsoButtonReply | None = None

    model_config = ConfigDict(extra="ignore")


class KapsoWebhookMessage(BaseModel):
    id: str = Field(min_length=1, max_length=256)
    from_number: str | None = Field(default=None, alias="from")
    type: str | None = None
    status: str | None = None
    timestamp: str | None = None
    interactive: KapsoInteractivePayload | None = None

    model_config = ConfigDict(extra="ignore")


class KapsoWebhookEnvelope(BaseModel):
    event: KapsoWebhookEventType
    event_id: str | None = None
    phone_number_id: str | None = None
    message: KapsoWebhookMessage | None = None

    model_config = ConfigDict(extra="ignore")


def derive_provider_event_key(
    envelope: KapsoWebhookEnvelope, raw_body: bytes
) -> str:
    """Derive a deterministic deduplication key for at-most-once webhook handling."""
    if envelope.event_id and envelope.event_id.strip():
        return f"evt:{envelope.event_id.strip()}"
    if envelope.message and envelope.message.id.strip():
        return f"{envelope.event}:{envelope.message.id.strip()}"
    digest = hashlib.sha256(raw_body).hexdigest()
    return f"{envelope.event}:sha256:{digest}"
