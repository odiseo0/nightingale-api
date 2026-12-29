from typing import TYPE_CHECKING

from src.api.accounts.domain.accounts import AccountContext
from src.api.billing.domain.charges import BalanceView, ChargeResponse
from src.api.billing.domain.money import charge_balance
from src.api.billing.domain.payments import BillingPaymentProjection
from src.api.billing.repository.dao import dao_charges, dao_payments
from src.api.sync.domain.downloads import SyncItem
from src.core.db import is_bound_session

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


_DEFAULT_PAGE_LIST = dao_charges.page_list


async def snapshot_billing(db: AsyncSession, context: AccountContext) -> list[SyncItem]:
    """Financial snapshot for the closed billing audience (§16.1): issued or
    cancelled charges with their balance and all payments by reference. Drafts,
    captures, receipts, rates and grant secrets never travel here."""
    if not (context.owner or context.billing_permissions.granted("billing_read")):
        return []

    account_id = context.account.id
    items: list[SyncItem] = []
    if is_bound_session(db) and dao_charges.page_list == _DEFAULT_PAGE_LIST:
        charges = await dao_charges.for_snapshot(db, account_id)
    else:
        charges = []
        page = 1
        while True:
            batch, total = await dao_charges.page_list(db, account_id, page, 500)
            charges.extend(batch)
            if not batch or len(charges) >= total:
                break
            page += 1
    payments_by_charge: dict = {}

    rows = await dao_payments.all_for_account(db, account_id)
    for row in rows:
        payments_by_charge.setdefault(row.charge_id, []).append(row)
        items.append(
            SyncItem(
                entity_type="billing_payment",
                entity_key=row.id,
                entity_version=row.version,
                state=BillingPaymentProjection(
                    payment_id=row.id,
                    charge_id=row.charge_id,
                    patient_id=row.patient_id,
                    origin=row.origin,
                    amount=row.amount,
                    currency=row.currency,
                    status=row.status,
                    paid_on=row.paid_on,
                    registered_by=row.registered_by,
                    updated_at=row.updated_at,
                    version=row.version,
                ),
            )
        )

    for charge in charges:
        if charge.status == "draft":
            continue

        amounts = [
            row.amount
            for row in payments_by_charge.get(charge.id, [])
            if row.status == "active"
        ]
        balance = charge_balance(charge.amount, amounts)
        items.append(
            SyncItem(
                entity_type="billing_charge",
                entity_key=charge.id,
                entity_version=charge.version,
                state=ChargeResponse(
                    charge_id=charge.id,
                    patient_id=charge.patient_id,
                    appointment_id=charge.appointment_id,
                    encounter_id=charge.encounter_id,
                    service_id=charge.service_id,
                    description=charge.description,
                    amount=charge.amount,
                    currency=charge.currency,
                    price_source=charge.price_source,
                    status=charge.status,
                    balance=BalanceView(
                        paid=balance.paid,
                        outstanding=balance.outstanding,
                        state=balance.state,
                    ),
                    issued_at=charge.issued_at,
                    cancelled_at=charge.cancelled_at,
                    created_at=charge.created_at,
                    version=charge.version,
                ),
            )
        )

    return items
