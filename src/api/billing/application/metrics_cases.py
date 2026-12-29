from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import Field

from src.core.schema import BaseModel

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

from src.api.billing.repository.dao import dao_metrics
from src.api.services.application.services_cases import service_ids_of_professional


class CurrencyAmount(BaseModel):
    currency: str
    amount: Decimal


class BillingMetricsResponse(BaseModel):
    """D28 panel: charged/outstanding by issue date, collected by approval
    (registration) date; totals always per currency, never revalued."""

    charged: list[CurrencyAmount]
    collected: list[CurrencyAmount]
    outstanding: list[CurrencyAmount]
    pending_review: int
    partially_paid: int
    paid_charges: int
    annulments: list[CurrencyAmount]
    basis_charged_by: str = "issueDate"
    basis_collected_by: str = "approvalDate"
    from_: datetime = Field(alias="from")
    until: datetime


def _amounts(values: dict) -> list[CurrencyAmount]:
    return [
        CurrencyAmount(currency=currency, amount=amount)
        for currency, amount in sorted(values.items())
    ]


async def billing_metrics(
    db: AsyncSession,
    account_id: UUID,
    since: datetime,
    until: datetime,
    *,
    professional_id: UUID | None = None,
    service_id: UUID | None = None,
    patient_id: UUID | None = None,
    currency: str | None = None,
) -> BillingMetricsResponse:
    service_ids: list[UUID] | None = None
    if professional_id is not None:
        offered = await service_ids_of_professional(db, account_id, professional_id)
        if service_id is not None:
            service_ids = [sid for sid in offered if sid == service_id]
        else:
            service_ids = offered
    elif service_id is not None:
        service_ids = [service_id]

    panel = await dao_metrics.panel(
        db,
        account_id,
        since,
        until,
        patient_id=patient_id,
        service_ids=service_ids,
        currency=currency,
    )

    return BillingMetricsResponse.model_validate(
        {
            "charged": _amounts(panel["charged"]),
            "collected": _amounts(panel["collected"]),
            "outstanding": _amounts(panel["outstanding"]),
            "pending_review": panel["pending_review"],
            "partially_paid": panel["partially_paid"],
            "paid_charges": panel["paid_charges"],
            "annulments": _amounts(panel["annulments"]),
            "from": since,
            "until": until,
        }
    )
