import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.ai_credits.domain.money import (
    compute_eur_from_effective_ves,
    compute_eur_from_usd,
)
from src.api.authorization.domain.errors import AccessDenied
from src.api.subscriptions.application import payment_methods_cases
from src.api.subscriptions.domain.money import usd_to_eur
from src.api.subscriptions.domain.payment_methods import (
    OperatorPlatformPaymentMethodUpdateRequest,
    PlatformPaymentField,
)
from src.api.subscriptions.domain.quotes import BcvRateCreateRequest
from src.core import Err, Ok
from src.core.utils.utils import Empty

ROOT = Path(__file__).resolve().parents[1]


class PlatformPaymentMethodsDomainTests(unittest.IsolatedAsyncioTestCase):
    def test_usd_to_eur_and_ai_credits_eur_helpers(self) -> None:
        self.assertEqual(
            usd_to_eur(Decimal("18.00"), Decimal("400.000000"), Decimal("450.000000")),
            Decimal("16.00"),
        )
        self.assertEqual(
            compute_eur_from_usd(
                Decimal("10.00"), Decimal("400.000000"), Decimal("450.000000")
            ),
            Decimal("8.89"),
        )
        # $20.00 * 60.00 effective VES / 450.00 EUR = 1200 / 450 = 2.666... -> 2.67
        self.assertEqual(
            compute_eur_from_effective_ves(
                Decimal("20.00"), Decimal("60.000000"), Decimal("450.000000")
            ),
            Decimal("2.67"),
        )

    def test_operator_payment_method_update_request_validates_fields(self) -> None:
        req = OperatorPlatformPaymentMethodUpdateRequest(
            expected_version=1,
            label="Pago móvil",
            currency="VES",
            display_order=2,
            is_active=True,
            is_test_data=False,
            fields=[
                PlatformPaymentField(
                    key="phone",
                    label="Teléfono",
                    value="0414-1234567",
                    copyable=True,
                )
            ],
            instructions="Envía el monto exacto.",
        )
        self.assertEqual(req.currency, "VES")
        self.assertFalse(req.is_test_data)

        with self.assertRaises(ValidationError):
            OperatorPlatformPaymentMethodUpdateRequest(
                expected_version=1,
                label="Pago móvil",
                currency="VES",
                display_order=2,
                is_active=True,
                is_test_data=False,
                fields=[
                    PlatformPaymentField(key="dup", label="A", value="1", copyable=True),
                    PlatformPaymentField(key="dup", label="B", value="2", copyable=True),
                ],
            )

    def test_bcv_rate_create_request_rejects_overflow_values(self) -> None:
        with self.assertRaises(ValidationError):
            BcvRateCreateRequest(
                operation_id=uuid7(),
                rate_date=date(2026, 12, 31),
                rate_ves_per_usd=Decimal("1000000000000.000000"),
                source="BCV",
            )
        with self.assertRaises(ValidationError):
            BcvRateCreateRequest(
                operation_id=uuid7(),
                rate_date=date(2026, 12, 31),
                rate_ves_per_usd=Decimal("400.000000"),
                rate_ves_per_eur=Decimal("1000000000000.000000"),
                source="BCV",
            )

    def test_migration_grants_update_and_creates_eur_guard_trigger(self) -> None:
        sql = (
            ROOT / "migrations/versions/20261231_01_bcv_eur_and_payment_methods.py"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "GRANT UPDATE (rate_ves_per_eur) ON nightingale.bcv_exchange_rates TO nightingale_runtime",
            sql,
        )
        self.assertIn("guard_bcv_exchange_rates_eur_backfill", sql)
        self.assertIn("ck_platform_payment_methods_created_at_finite", sql)
        self.assertIn("ck_platform_payment_methods_updated_at_finite", sql)

    async def test_get_account_payment_config_requires_owner(self) -> None:
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def noop_tx(_db):
            yield

        non_owner_ctx = SimpleNamespace(owner=False)
        with (
            patch.object(payment_methods_cases, "transaction", noop_tx),
            patch.object(
                payment_methods_cases,
                "get_account_context",
                AsyncMock(return_value=Ok(non_owner_ctx)),
            ),
        ):
            res = await payment_methods_cases.get_account_payment_config(
                AsyncMock(), "tok", uuid7()
            )
        self.assertIsInstance(res, Err)
        assert isinstance(res, Err)
        self.assertIsInstance(res.error, AccessDenied)

    async def test_update_operator_payment_method_enforces_currency_last_active_and_audits(
        self,
    ) -> None:
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def noop_tx(_db):
            yield

        actor = SimpleNamespace(id=uuid7())
        row = SimpleNamespace(
            id=uuid7(),
            code="pago_movil",
            label="Pago móvil",
            currency="VES",
            display_order=2,
            is_active=True,
            is_test_data=True,
            fields=[
                {"key": "phone", "label": "Teléfono", "value": "0414-0000000", "copyable": True}
            ],
            instructions="Inst",
            version=1,
            updated_at=datetime.now(UTC),
        )
        updated_row = SimpleNamespace(**{**row.__dict__, "version": 2, "is_test_data": False})

        bad_currency_req = OperatorPlatformPaymentMethodUpdateRequest(
            expected_version=1,
            label="Pago móvil",
            currency="USD",
            display_order=2,
            is_active=True,
            is_test_data=False,
            fields=[
                PlatformPaymentField(key="phone", label="Teléfono", value="0414-1111111", copyable=True)
            ],
        )
        with (
            patch.object(payment_methods_cases, "transaction", noop_tx),
            patch.object(
                payment_methods_cases,
                "authenticate_operator",
                AsyncMock(return_value=Ok(actor)),
            ),
            patch.object(
                payment_methods_cases.dao_platform_payment_methods,
                "by_code_for_update",
                AsyncMock(return_value=row),
            ),
        ):
            res_bad = await payment_methods_cases.update_operator_payment_method(
                AsyncMock(), "op-tok", "pago_movil", bad_currency_req
            )
        self.assertIsInstance(res_bad, Err)
        assert isinstance(res_bad, Err)
        self.assertIsInstance(res_bad.error, payment_methods_cases.InvalidMethodCurrency)

        deactivate_req = bad_currency_req.model_copy(
            update={"currency": "VES", "is_active": False}
        )
        with (
            patch.object(payment_methods_cases, "transaction", noop_tx),
            patch.object(
                payment_methods_cases,
                "authenticate_operator",
                AsyncMock(return_value=Ok(actor)),
            ),
            patch.object(
                payment_methods_cases.dao_platform_payment_methods,
                "by_code_for_update",
                AsyncMock(return_value=row),
            ),
            patch.object(
                payment_methods_cases.dao_platform_payment_methods,
                "count_active_excluding",
                AsyncMock(return_value=0),
            ),
        ):
            res_last = await payment_methods_cases.update_operator_payment_method(
                AsyncMock(), "op-tok", "pago_movil", deactivate_req
            )
        self.assertIsInstance(res_last, Err)
        assert isinstance(res_last, Err)
        self.assertIsInstance(res_last.error, payment_methods_cases.LastActiveMethod)

        ok_req = bad_currency_req.model_copy(update={"currency": "VES", "is_active": True})
        mock_audit = AsyncMock()
        with (
            patch.object(payment_methods_cases, "transaction", noop_tx),
            patch.object(
                payment_methods_cases,
                "authenticate_operator",
                AsyncMock(return_value=Ok(actor)),
            ),
            patch.object(
                payment_methods_cases.dao_platform_payment_methods,
                "by_code_for_update",
                AsyncMock(return_value=row),
            ),
            patch.object(
                payment_methods_cases.dao_platform_payment_methods,
                "update_method",
                AsyncMock(return_value=updated_row),
            ),
            patch.object(payment_methods_cases, "record_control", mock_audit),
        ):
            res_ok = await payment_methods_cases.update_operator_payment_method(
                AsyncMock(), "op-tok", "pago_movil", ok_req
            )
        self.assertIsInstance(res_ok, Ok)
        mock_audit.assert_awaited_once()

        with (
            patch.object(payment_methods_cases, "transaction", noop_tx),
            patch.object(
                payment_methods_cases,
                "authenticate_operator",
                AsyncMock(return_value=Ok(actor)),
            ),
            patch.object(
                payment_methods_cases.dao_platform_payment_methods,
                "by_code_for_update",
                AsyncMock(return_value=Empty),
            ),
        ):
            res_missing = await payment_methods_cases.update_operator_payment_method(
                AsyncMock(), "op-tok", "pago_movil", ok_req
            )
        self.assertIsInstance(res_missing, Err)
        assert isinstance(res_missing, Err)
        self.assertIsInstance(res_missing.error, payment_methods_cases.PaymentMethodNotFound)


if __name__ == "__main__":
    unittest.main()
