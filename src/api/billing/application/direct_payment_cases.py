from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Annotated, Literal
from uuid import UUID

from pydantic import UUID7, ConfigDict, Field, StringConstraints

from src.api.accounts.domain.errors import AccountNotFound, AccountObjectNotFound
from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.billing.application.charge_cases import billing_scope
from src.api.billing.application.review_cases import (
    IdempotencyConflictError,
    PaymentExceedsBalanceError,
    VersionConflictError,
)
from src.api.billing.domain.charges import BalanceView, ChargeNotIssuedError
from src.api.billing.domain.money import BcvRate, charge_balance
from src.api.billing.domain.payments import (
    CurrencyMismatchError,
    VerifiedPayment,
    convert_verified,
)
from src.api.billing.repository.dao import dao_charges, dao_exchange_rates, dao_payments
from src.core import Err, Ok, Result
from src.core.db import savepoint, transaction
from src.core.db.dao import DAOIntegrityError
from src.core.schema import BaseModel, PaginatedResponse
from src.core.utils.utils import Empty, datetime_now

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


class DirectPaymentRequest(BaseModel):
    """Cash or other payment received directly by the practice (staff_entry);
    never a simulated patient report (D26)."""

    model_config = ConfigDict(extra="forbid")

    operation_id: UUID7
    expected_version: Annotated[int, Field(ge=1)]
    paid_on: date
    amount: Annotated[
        Decimal,
        Field(
            gt=0,
            le=Decimal("9999999999.99"),
            decimal_places=2,
            allow_inf_nan=False,
        ),
    ]
    currency: Literal["USD", "VES"]
    method: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    reference_last4: Annotated[str, Field(pattern=r"^[0-9]{4}$")] | None = None
    evidence_note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class PaymentResponse(BaseModel):
    payment_id: UUID
    charge_id: UUID
    patient_id: UUID
    origin: Literal["patient_report", "staff_entry"]
    amount: Decimal
    currency: str
    source_amount: Decimal | None = None
    exchange_rate: Decimal | None = None
    exchange_rate_date: date | None = None
    exchange_rate_source: str | None = None
    paid_on: date
    method: str
    reference_last4: str | None = None
    evidence_note: str | None = None
    status: str
    registered_by: UUID
    created_at: datetime
    updated_at: datetime
    version: int
    balance: BalanceView | None = None


def payment_response(row, balance=None) -> PaymentResponse:
    return PaymentResponse(
        payment_id=row.id,
        charge_id=row.charge_id,
        patient_id=row.patient_id,
        origin=row.origin,
        amount=row.amount,
        currency=row.currency,
        source_amount=row.source_amount,
        exchange_rate=row.exchange_rate,
        exchange_rate_date=row.exchange_rate_date,
        exchange_rate_source=row.exchange_rate_source,
        paid_on=row.paid_on,
        method=row.method,
        reference_last4=row.reference_last4,
        evidence_note=row.evidence_note,
        status=row.status,
        registered_by=row.registered_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
        version=row.version,
        balance=None
        if balance is None
        else BalanceView(
            paid=balance.paid,
            outstanding=balance.outstanding,
            state=balance.state,
        ),
    )


async def _direct_replay_or_conflict(
    db: AsyncSession,
    account_id: UUID,
    charge,
    data: DirectPaymentRequest,
    existing,
) -> Result[PaymentResponse, IdempotencyConflictError]:
    verified_replay = VerifiedPayment(
        paid_on=data.paid_on,
        amount=data.amount,
        currency=data.currency,
        method=data.method,
        reference_last4=data.reference_last4,
    )
    replay_amount = verified_replay.amount
    if verified_replay.currency != charge.currency:
        if (
            existing.exchange_rate is None
            or existing.exchange_rate_date is None
            or existing.exchange_rate_source is None
        ):
            return Err(IdempotencyConflictError())
        try:
            replay_amount, _ = convert_verified(
                verified_replay,
                charge.currency,
                BcvRate(
                    rate_ves_per_usd=existing.exchange_rate,
                    rate_date=existing.exchange_rate_date,
                    source=existing.exchange_rate_source,
                ),
            )
        except CurrencyMismatchError:
            return Err(IdempotencyConflictError())
    elif existing.exchange_rate is not None:
        return Err(IdempotencyConflictError())
    if (
        existing.charge_id != charge.id
        or existing.origin != "staff_entry"
        or existing.paid_on != data.paid_on
        or existing.method != data.method
        or existing.reference_last4 != data.reference_last4
        or existing.evidence_note != data.evidence_note
        or existing.amount != replay_amount
        or (
            verified_replay.currency != charge.currency
            and existing.source_amount is not None
            and existing.source_amount != data.amount
        )
    ):
        return Err(IdempotencyConflictError())
    amounts = await dao_payments.active_amounts_of(db, charge.id, account_id)
    balance = charge_balance(charge.amount, amounts)
    return Ok(payment_response(existing, balance))


async def register_direct_payment(
    db: AsyncSession, context, charge_id: UUID, data: DirectPaymentRequest
) -> Result[
    PaymentResponse,
    AccountObjectNotFound
    | ChargeNotIssuedError
    | VersionConflictError
    | IdempotencyConflictError
    | PaymentExceedsBalanceError
    | CurrencyMismatchError,
]:
    """Direct staff payment with its own origin and evidence note; same
    currency, balance and single-effect rules as an approval (D26)."""
    account_id = context.account.id
    charge = await dao_charges.by_id_for_update(db, charge_id, account_id)

    if charge is Empty:
        return Err(AccountObjectNotFound())

    existing = await dao_payments.get(db, data.operation_id)
    if existing is not Empty:
        if existing.account_id != account_id:
            return Err(AccountObjectNotFound())
        return await _direct_replay_or_conflict(db, account_id, charge, data, existing)

    if charge.status != "issued":
        return Err(ChargeNotIssuedError())

    if charge.version != data.expected_version:
        return Err(VersionConflictError())

    verified = VerifiedPayment(
        paid_on=data.paid_on,
        amount=data.amount,
        currency=data.currency,
        method=data.method,
        reference_last4=data.reference_last4,
    )
    rate_row = None
    rate = None
    if verified.currency != charge.currency:
        if charge.currency != "USD":
            return Err(CurrencyMismatchError("only USD charges support VES conversion"))
        rate_row = await dao_exchange_rates.applicable(db, account_id, verified.paid_on)

        if rate_row is Empty:
            return Err(CurrencyMismatchError())

        rate = BcvRate(
            rate_ves_per_usd=rate_row.rate_ves_per_usd,
            rate_date=rate_row.rate_date,
            source=rate_row.source,
        )

    try:
        applied, conversion = convert_verified(verified, charge.currency, rate)
    except CurrencyMismatchError as error:
        return Err(error)
    amounts = await dao_payments.active_amounts_of(db, charge.id, account_id)
    balance = charge_balance(charge.amount, amounts)

    if balance.paid + applied > charge.amount:
        return Err(PaymentExceedsBalanceError())

    payment_id = data.operation_id
    try:
        async with savepoint(db):
            await dao_payments.insert_payment(
                db,
                {
                    "id": payment_id,
                    "account_id": account_id,
                    "charge_id": charge.id,
                    "patient_id": charge.patient_id,
                    "origin": "staff_entry",
                    "origin_report_id": None,
                    "amount": applied,
                    "currency": charge.currency,
                    "amount_usd": None if conversion is None else conversion.amount_usd,
                    "source_amount": None
                    if conversion is None
                    else conversion.source_amount,
                    "exchange_rate": None if conversion is None else conversion.exchange_rate,
                    "exchange_rate_date": None
                    if conversion is None
                    else conversion.exchange_rate_date,
                    "exchange_rate_source": None
                    if conversion is None
                    else conversion.exchange_rate_source,
                    "paid_on": data.paid_on,
                    "method": data.method,
                    "reference_last4": data.reference_last4,
                    "evidence_note": data.evidence_note,
                    "registered_by": context.actor.user_id,
                },
            )
    except DAOIntegrityError:
        raced = await dao_payments.get(db, payment_id)
        if raced is Empty:
            raise
        if raced.account_id != account_id:
            return Err(AccountObjectNotFound())
        return await _direct_replay_or_conflict(db, account_id, charge, data, raced)
    await record_control(
        db,
        ControlAudit(
            account_id=account_id,
            actor_user_id=context.actor.user_id,
            actor_device_id=context.actor.device_id,
            action="RegisterDirectPatientPayment",
            object_type="patient_payment",
            object_key=str(payment_id),
            outcome="accepted",
            correlation_id=data.operation_id,
            occurred_at=datetime_now(),
        ),
    )
    row = await dao_payments.by_id_in_account(db, payment_id, account_id)
    new_balance = charge_balance(charge.amount, [*amounts, applied])

    return Ok(payment_response(row, new_balance))


async def list_payments(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    page: int,
    shows: int,
    charge_id: UUID | None = None,
    patient_id: UUID | None = None,
    status: str | None = None,
    origin: str | None = None,
    paid_from: date | None = None,
    paid_until: date | None = None,
) -> Result[
    PaginatedResponse[PaymentResponse],
    InvalidCredential | AccessDenied | AccountNotFound,
]:
    """Authorized paginated payment ledger (billing_read)."""
    async with transaction(db):
        scope = await billing_scope(
            db, credential, account_id, ("billing_read", "billing_review")
        )

        if isinstance(scope, Err):
            return scope

        rows, total = await dao_payments.page_payments(
            db,
            account_id,
            page,
            shows,
            charge_id=charge_id,
            patient_id=patient_id,
            status=status,
            origin=origin,
            paid_from=paid_from,
            paid_until=paid_until,
        )
        response = PaginatedResponse[PaymentResponse](
            items=[payment_response(row) for row in rows], total=total
        )

    return Ok(response)
