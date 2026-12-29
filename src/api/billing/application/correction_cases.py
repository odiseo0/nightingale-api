from typing import TYPE_CHECKING, Annotated
from uuid import UUID

from pydantic import UUID7, ConfigDict, Field, StringConstraints

from src.api.accounts.domain.errors import AccountObjectNotFound
from src.api.audit.application.audit_cases import find_control_event, record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.billing.application.direct_payment_cases import (
    PaymentResponse,
    payment_response,
)
from src.api.billing.application.review_cases import (
    IdempotencyConflictError,
    VersionConflictError,
)
from src.api.billing.domain.money import charge_balance
from src.api.billing.repository.dao import dao_charges, dao_payments
from src.core import Err, Ok, Result
from src.core.db import savepoint
from src.core.db.dao import DAOIntegrityError
from src.core.schema import BaseModel
from src.core.utils.utils import Empty, datetime_now

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


class PaymentAnnulmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_id: UUID7
    expected_version: Annotated[int, Field(ge=1)]
    # The reason never claims a refund; no money moves back (D27).
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class PaymentAlreadyAnnulledError(Exception):
    pass


async def annul_payment(
    db: AsyncSession, context, payment_id: UUID, data: PaymentAnnulmentRequest
) -> Result[
    PaymentResponse,
    AccountObjectNotFound
    | PaymentAlreadyAnnulledError
    | VersionConflictError
    | IdempotencyConflictError,
]:
    """Annulment excludes the payment from the active balance without deleting
    the report, evidence or receipt, and never affirms a refund (§13.5, D27).
    The charge row lock serializes the balance effect with approvals."""
    account_id = context.account.id
    payment = await dao_payments.by_id_in_account(db, payment_id, account_id)

    if payment is Empty:
        return Err(AccountObjectNotFound())

    charge = await dao_charges.by_id_for_update(db, payment.charge_id, account_id)

    if charge is Empty:
        return Err(AccountObjectNotFound())

    payment = await dao_payments.by_id_in_account(db, payment_id, account_id)
    if payment is Empty:
        return Err(AccountObjectNotFound())

    prior = await find_control_event(
        db, account_id, "AnnulPatientPayment", data.operation_id
    )
    if prior is not Empty:
        if (
            prior.object_key == str(payment_id)
            and payment.status == "annulled"
            and payment.annulment_reason == data.reason
        ):
            amounts = await dao_payments.active_amounts_of(db, charge.id, account_id)
            balance = charge_balance(charge.amount, amounts)
            return Ok(payment_response(payment, balance))
        return Err(IdempotencyConflictError())

    if payment.status == "annulled":
        return Err(PaymentAlreadyAnnulledError())

    if payment.version != data.expected_version:
        return Err(VersionConflictError())

    now = datetime_now()
    try:
        async with savepoint(db):
            applied = await dao_payments.annul(
                db,
                payment_id,
                account_id,
                data.expected_version,
                now,
                context.actor.user_id,
                data.reason,
            )

            if not applied:
                return Err(PaymentAlreadyAnnulledError())

            await record_control(
                db,
                ControlAudit(
                    account_id=account_id,
                    actor_user_id=context.actor.user_id,
                    actor_device_id=context.actor.device_id,
                    action="AnnulPatientPayment",
                    object_type="patient_payment",
                    object_key=str(payment_id),
                    outcome="accepted",
                    correlation_id=data.operation_id,
                    occurred_at=now,
                ),
                flush=True,
            )
    except DAOIntegrityError:
        prior = await find_control_event(
            db, account_id, "AnnulPatientPayment", data.operation_id
        )
        if prior is Empty:
            raise
        payment = await dao_payments.by_id_in_account(db, payment_id, account_id)
        if (
            payment is not Empty
            and prior.object_key == str(payment_id)
            and payment.status == "annulled"
            and payment.annulment_reason == data.reason
        ):
            amounts = await dao_payments.active_amounts_of(db, charge.id, account_id)
            balance = charge_balance(charge.amount, amounts)
            return Ok(payment_response(payment, balance))
        return Err(IdempotencyConflictError())

    row = await dao_payments.by_id_in_account(db, payment_id, account_id)
    amounts = await dao_payments.active_amounts_of(db, charge.id, account_id)
    balance = charge_balance(charge.amount, amounts)

    return Ok(payment_response(row, balance))
