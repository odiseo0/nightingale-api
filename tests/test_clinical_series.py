import unittest
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from src.api.analytics.application.clinical_cases import read_series
from src.api.analytics.domain.dependencies import DerivedInputs
from src.api.analytics.domain.queries import SeriesQuery
from src.api.analytics.domain.series import (
    SeriesEntry,
    SeriesSelection,
    age_on,
    select_valid_series,
)
from src.core import Ok


def entry(
    value: str,
    measured: date,
    version: int = 1,
    status: str = "valid",
    kind: str = "weight",
):
    return SeriesEntry(
        measurement_id=str(uuid7()),
        source_version=version,
        kind=kind,
        measured_at=measured,
        value=Decimal(value),
        unit="kg",
        record_status=status,
    )


class ClinicalSeriesTests(unittest.TestCase):
    def test_series_uses_only_valid_and_orders_by_fact_date(self):
        late_loaded = entry("69", date(2020, 1, 10))
        recent = entry("70", date(2026, 11, 1))
        historical = entry("65", date(2021, 3, 1))
        invalid = entry("700", date(2026, 11, 2), status="entered-in-error")

        selection = select_valid_series(
            [recent, invalid, late_loaded, historical], "weight"
        )

        self.assertEqual(
            [point.measured_at for point in selection.points],
            [date(2020, 1, 10), date(2021, 3, 1), date(2026, 11, 1)],
        )

    def test_correction_replaces_point_without_duplicate(self):
        measurement_id = str(uuid7())
        corrected = SeriesEntry(
            measurement_id=measurement_id,
            source_version=2,
            kind="weight",
            measured_at=date(2026, 11, 1),
            value=Decimal(70),
            unit="kg",
            record_status="valid",
        )
        old = SeriesEntry(
            measurement_id=measurement_id,
            source_version=1,
            kind="weight",
            measured_at=date(2026, 11, 1),
            value=Decimal(700),
            unit="kg",
            record_status="entered-in-error",
        )

        selection = select_valid_series([corrected, old], "weight")

        self.assertEqual(len(selection.points), 1)
        self.assertEqual(selection.points[0].source_version, 2)
        self.assertEqual(selection.points[0].value, Decimal(70))

    def test_age_on_measurement_and_future_date_rejected(self):
        birth = date(2020, 2, 29)
        age = age_on(birth, date(2026, 11, 18))
        assert age is not None
        self.assertEqual(age.age_years, 6)
        self.assertGreaterEqual(age.age_months, 80)
        self.assertIsNone(age_on(birth, date(2019, 1, 1)))

    def test_birth_change_or_correction_invalidates_derivatives(self):
        clean = DerivedInputs(selections=[SeriesSelection(points=[])])
        self.assertFalse(clean.invalidated)

        changed = DerivedInputs(
            selections=[SeriesSelection(points=[])], birth_date_changed=True
        )
        self.assertTrue(changed.invalidated)

    def test_pediatric_measurement_kinds_validate_units_ranges_and_series(self):
        from pydantic import ValidationError

        from src.api.clinical_records.domain.measurements import (
            RecordPatientMeasurementPayload,
        )

        for kind, unit, valid_value, invalid_value in (
            ("length", "cm", "64.5", "19"),
            ("height", "cm", "112", "44"),
            ("head_circumference", "cm", "42.3", "81"),
            ("respiratory_rate", "/min", "28", "3"),
            ("mid_upper_arm_circumference", "cm", "14.5", "4.9"),
            ("abdominal_circumference", "cm", "52.0", "200.1"),
            ("thoracic_circumference", "cm", "48.5", "14.9"),
            ("anterior_fontanelle", "cm", "1.5", "10.1"),
        ):
            payload = RecordPatientMeasurementPayload.model_validate(
                {
                    "patientId": str(uuid7()),
                    "kind": kind,
                    "value": valid_value,
                    "unit": unit,
                }
            )
            self.assertEqual(payload.kind, kind)
            with self.assertRaises(ValidationError):
                RecordPatientMeasurementPayload.model_validate(
                    {
                        "patientId": str(uuid7()),
                        "kind": kind,
                        "value": invalid_value,
                        "unit": unit,
                    }
                )
            item = SeriesEntry(
                measurement_id=str(uuid7()),
                source_version=1,
                kind=kind,
                measured_at=date(2026, 12, 11),
                value=Decimal(valid_value),
                unit=unit,
                record_status="valid",
            )
            selection = select_valid_series([item], kind)
            self.assertEqual(len(selection.points), 1)
            self.assertEqual(selection.points[0].measurement_kind, kind)


class ReadSeriesTimezoneTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_series_uses_account_time_zone_instead_of_utc(self):
        account_id = uuid7()
        patient_id = uuid7()
        # 2026-12-21T23:30:00-04:00 == 2026-12-22T03:30:00Z
        late_vet = datetime(2026, 12, 22, 3, 30, tzinfo=UTC)
        row = SimpleNamespace(
            id=uuid7(),
            version=1,
            kind="weight",
            measured_at=late_vet,
            value=Decimal("14.2"),
            systolic_value=None,
            diastolic_value=None,
            unit="kg",
            record_status="valid",
        )
        scope = SimpleNamespace(
            account=SimpleNamespace(id=account_id, time_zone="America/Caracas"),
            actor=SimpleNamespace(user_id=uuid7()),
        )

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        with (
            patch("src.api.analytics.application.clinical_cases.transaction", fake_tx),
            patch(
                "src.api.analytics.application.clinical_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(scope)),
            ),
            patch(
                "src.api.analytics.application.clinical_cases.clinical_patient",
                AsyncMock(return_value=SimpleNamespace(patient_id=patient_id)),
            ),
            patch(
                "src.api.analytics.application.clinical_cases.read_patient_measurements_page",
                AsyncMock(return_value=([row], 1)),
            ),
            patch(
                "src.api.analytics.application.clinical_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            res = await read_series(
                SimpleNamespace(),
                "tok",
                account_id,
                patient_id,
                SeriesQuery(kind="weight"),
            )

        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        self.assertEqual(res.value.points[0].measured_at, date(2026, 12, 21))


if __name__ == "__main__":
    unittest.main()
