from datetime import datetime
from uuid import UUID

from sqlalchemy import Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.db.model import Base


class AuditEvent(Base):
    __table_args__ = (
        Index(
            "uq_audit_events_annul_payment_op",
            "account_id",
            "action",
            "correlation_id",
            unique=True,
            postgresql_where=text(
                "action = 'AnnulPatientPayment' AND outcome = 'accepted' AND correlation_id IS NOT NULL"
            ),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID | None]
    actor_kind: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID | None]
    actor_device_id: Mapped[UUID | None]
    operator_ref: Mapped[str | None] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    object_type: Mapped[str] = mapped_column(Text)
    object_key: Mapped[object | None] = mapped_column(JSONB(none_as_null=True))
    outcome: Mapped[str] = mapped_column(Text)
    operation_id: Mapped[UUID | None]
    correlation_id: Mapped[UUID]
    occurred_at: Mapped[datetime]
