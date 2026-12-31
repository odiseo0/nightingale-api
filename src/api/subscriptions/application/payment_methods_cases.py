from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Literal
from uuid import UUID, uuid7

from src.api.accounts.application.accounts_cases import get_account_context
from src.api.accounts.domain.errors import AccountNotFound
from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.subscriptions.application.operator_cases import authenticate_operator
from src.api.subscriptions.application.quote_cases import (
    CARACAS,
    get_applicable_global_bcv_rate,
)
from src.api.subscriptions.domain.payment_methods import (
    EXPECTED_CURRENCY_BY_CODE,
    OperatorPlatformPaymentMethodsResponse,
    OperatorPlatformPaymentMethodUpdateRequest,
    PlatformExchangeRateView,
    PlatformPaymentConfigResponse,
    PlatformPaymentField,
    PlatformPaymentMethodCode,
    PlatformPaymentMethodView,
)
from src.api.subscriptions.repository.dao import dao_platform_payment_methods
from src.core import Err, Ok, Result
from src.core.constants import CORRELATION_ID
from src.core.db import transaction
from src.core.utils.utils import Empty, datetime_now

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class PaymentMethodNotFound:
    pass


@dataclass(frozen=True, slots=True)
class VersionConflict:
    pass


@dataclass(frozen=True, slots=True)
class InvalidMethodCurrency:
    pass


@dataclass(frozen=True, slots=True)
class LastActiveMethod:
    pass


def _as_method_code(value: str) -> PlatformPaymentMethodCode:
    if value == "binance_usdt":
        return "binance_usdt"
    if value == "pago_movil":
        return "pago_movil"
    if value == "bank_transfer":
        return "bank_transfer"
    raise ValueError(f"Unexpected platform payment method code: {value!r}")


def _as_currency(value: str) -> Literal["USD", "VES"]:
    if value == "USD":
        return "USD"
    if value == "VES":
        return "VES"
    raise ValueError(f"Unexpected platform payment method currency: {value!r}")


def _method_view(row) -> PlatformPaymentMethodView:
    fields = [PlatformPaymentField.model_validate(item) for item in row.fields]
    return PlatformPaymentMethodView(
        code=_as_method_code(row.code),
        label=row.label,
        currency=_as_currency(row.currency),
        display_order=row.display_order,
        is_active=row.is_active,
        is_test_data=row.is_test_data,
        fields=fields,
        instructions=row.instructions,
        version=row.version,
        updated_at=row.updated_at,
    )


async def get_account_payment_config(
    db: AsyncSession, credential: str | None, account_id: UUID
) -> Result[
    PlatformPaymentConfigResponse,
    InvalidCredential | AccountNotFound | AccessDenied,
]:
    async with transaction(db):
        context = await get_account_context(
            db, credential, account_id, require_device=True
        )
        match context:
            case Err(error):
                return Err(error)
            case Ok(account):
                pass

        if not account.owner:
            return Err(AccessDenied())

        rows = await dao_platform_payment_methods.list_active(db)
        today_caracas = datetime_now().astimezone(CARACAS).date()
        rate = await get_applicable_global_bcv_rate(db, today_caracas)

    exchange_rate = (
        PlatformExchangeRateView(
            rate_date=rate.rate_date,
            rate_ves_per_usd=rate.rate_ves_per_usd,
            rate_ves_per_eur=rate.rate_ves_per_eur,
            source=rate.source,
            fetched_at=rate.created_at,
        )
        if rate is not None
        else None
    )
    return Ok(
        PlatformPaymentConfigResponse(
            methods=[_method_view(row) for row in rows],
            exchange_rate=exchange_rate,
        )
    )


async def list_operator_payment_methods(
    db: AsyncSession, token: str | None
) -> Result[OperatorPlatformPaymentMethodsResponse, InvalidCredential | AccessDenied]:
    operator = await authenticate_operator(db, token, "catalog")
    match operator:
        case Err(error):
            return Err(error)
        case Ok(_):
            pass

    rows = await dao_platform_payment_methods.list_all(db)
    return Ok(
        OperatorPlatformPaymentMethodsResponse(
            items=[_method_view(row) for row in rows]
        )
    )


async def update_operator_payment_method(
    db: AsyncSession,
    token: str | None,
    code: str,
    payload: OperatorPlatformPaymentMethodUpdateRequest,
) -> Result[
    PlatformPaymentMethodView,
    InvalidCredential
    | AccessDenied
    | PaymentMethodNotFound
    | VersionConflict
    | InvalidMethodCurrency
    | LastActiveMethod,
]:
    async with transaction(db):
        operator = await authenticate_operator(db, token, "catalog")
        match operator:
            case Err(error):
                return Err(error)
            case Ok(actor):
                pass

        row = await dao_platform_payment_methods.by_code_for_update(db, code)
        if row is Empty:
            return Err(PaymentMethodNotFound())

        method_code = _as_method_code(row.code)
        if EXPECTED_CURRENCY_BY_CODE[method_code] != payload.currency:
            return Err(InvalidMethodCurrency())

        if row.version != payload.expected_version:
            return Err(VersionConflict())

        if not payload.is_active:
            remaining = await dao_platform_payment_methods.count_active_excluding(
                db, row.id
            )
            if remaining == 0:
                return Err(LastActiveMethod())

        updated = await dao_platform_payment_methods.update_method(
            db,
            row.id,
            expected_version=payload.expected_version,
            label=payload.label,
            currency=payload.currency,
            display_order=payload.display_order,
            is_active=payload.is_active,
            is_test_data=payload.is_test_data,
            fields=[item.model_dump(mode="json") for item in payload.fields],
            instructions=payload.instructions,
        )
        if updated is None:
            return Err(VersionConflict())

        await record_control(
            db,
            ControlAudit(
                account_id=None,
                operator_ref=str(actor.id),
                action="UpdatePlatformPaymentMethod",
                object_type="platform_payment_method",
                object_key=code,
                outcome="accepted",
                correlation_id=CORRELATION_ID.get() or uuid7(),
                occurred_at=datetime_now(),
            ),
        )

        return Ok(_method_view(updated))
