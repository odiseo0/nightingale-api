from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    Text,
    desc,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.core.db.model import Base


class AiCreditBalance(Base):
    __tablename__: str = "ai_credit_balances"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"], ["nightingale.accounts.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("balance_micro_usd >= 0", name="balance_nonneg"),
        CheckConstraint("reserved_micro_usd >= 0", name="reserved_nonneg"),
        CheckConstraint("total_credited_micro_usd >= 0", name="credited_nonneg"),
        CheckConstraint("total_billed_micro_usd >= 0", name="billed_nonneg"),
        CheckConstraint("version >= 1", name="version"),
        CheckConstraint("isfinite(created_at)", name="created_finite"),
        CheckConstraint(
            "isfinite(updated_at) AND updated_at >= created_at",
            name="updated_finite",
        ),
        CheckConstraint(
            "total_billed_micro_usd <= total_credited_micro_usd "
            "AND (balance_micro_usd::numeric + reserved_micro_usd::numeric) "
            "= (total_credited_micro_usd::numeric - total_billed_micro_usd::numeric)",
            name="invariant",
        ),
        {"schema": "nightingale"},
    )

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    balance_micro_usd: Mapped[int] = mapped_column(BigInteger, server_default="0")
    reserved_micro_usd: Mapped[int] = mapped_column(BigInteger, server_default="0")
    total_credited_micro_usd: Mapped[int] = mapped_column(
        BigInteger, server_default="0"
    )
    total_billed_micro_usd: Mapped[int] = mapped_column(BigInteger, server_default="0")
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.current_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.current_timestamp()
    )


class AiCreditTopupReport(Base):
    __tablename__: str = "ai_credit_topup_reports"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"], ["nightingale.accounts.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["bcv_rate_id"],
            ["nightingale.bcv_exchange_rates.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["submitted_by"], ["nightingale.app_users.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["reviewed_by_operator_id"],
            ["nightingale.platform_operators.id"],
            ondelete="RESTRICT",
        ),
        Index(
            "ix_ai_credit_topup_reports_account",
            "account_id",
            desc("created_at"),
            desc("id"),
        ),
        Index("ix_ai_credit_topup_reports_status", "status", "created_at", "id"),
        {"schema": "nightingale"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column()
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    credit_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    credit_micro_usd: Mapped[int] = mapped_column(BigInteger)
    payment_currency: Mapped[str] = mapped_column(Text)
    expected_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    bcv_rate_id: Mapped[UUID | None] = mapped_column(nullable=True)
    bcv_rate_ves: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    bcv_rate_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    bcv_rate_fetched_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    fx_spread_bps: Mapped[int] = mapped_column(Integer, server_default="0")
    effective_rate_ves: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 6), nullable=True
    )
    declared_paid_on: Mapped[date] = mapped_column(Date)
    declared_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    declared_method: Mapped[str] = mapped_column(Text)
    declared_reference_last4: Mapped[str | None] = mapped_column(Text, nullable=True)
    declared_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_by: Mapped[UUID] = mapped_column()
    review_operation_id: Mapped[UUID | None] = mapped_column(unique=True, nullable=True)
    reviewed_by_operator_id: Mapped[UUID | None] = mapped_column(nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    verified_paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    verified_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.current_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.current_timestamp()
    )


class AiCreditTopupEvidence(Base):
    __tablename__: str = "ai_credit_topup_evidences"
    __table_args__ = (
        ForeignKeyConstraint(
            ["report_id"],
            ["nightingale.ai_credit_topup_reports.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["uploaded_by"], ["nightingale.app_users.id"], ondelete="RESTRICT"
        ),
        {"schema": "nightingale"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    report_id: Mapped[UUID] = mapped_column(unique=True)
    storage_key: Mapped[str] = mapped_column(Text, unique=True)
    content_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(Text)
    uploaded_by: Mapped[UUID] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.current_timestamp()
    )


class AiCreditLedger(Base):
    __tablename__: str = "ai_credit_ledger"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"], ["nightingale.accounts.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["topup_report_id"],
            ["nightingale.ai_credit_topup_reports.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["actor_user_id"], ["nightingale.app_users.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["operator_id"],
            ["nightingale.platform_operators.id"],
            ondelete="RESTRICT",
        ),
        Index(
            "ix_ai_credit_ledger_account_created",
            "account_id",
            desc("created_at"),
            desc("id"),
        ),
        {"schema": "nightingale"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column()
    entry_kind: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    request_id: Mapped[UUID | None] = mapped_column(unique=True, nullable=True)
    topup_report_id: Mapped[UUID | None] = mapped_column(unique=True, nullable=True)
    provider_preference: Mapped[str | None] = mapped_column(Text, nullable=True)
    task_kind: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_slug: Mapped[str | None] = mapped_column(Text, nullable=True)
    openrouter_generation_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    completion_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    reserved_micro_usd: Mapped[int] = mapped_column(BigInteger, server_default="0")
    provider_cost_micro_usd: Mapped[int] = mapped_column(BigInteger, server_default="0")
    markup_bps: Mapped[int] = mapped_column(Integer, server_default="0")
    billed_micro_usd: Mapped[int] = mapped_column(BigInteger, server_default="0")
    margin_micro_usd: Mapped[int] = mapped_column(BigInteger, server_default="0")
    uncollected_micro_usd: Mapped[int] = mapped_column(BigInteger, server_default="0")
    credit_micro_usd: Mapped[int] = mapped_column(BigInteger, server_default="0")
    balance_after_micro_usd: Mapped[int] = mapped_column(BigInteger)
    actor_user_id: Mapped[UUID | None] = mapped_column(nullable=True)
    operator_id: Mapped[UUID | None] = mapped_column(nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    settled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.current_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.current_timestamp()
    )
