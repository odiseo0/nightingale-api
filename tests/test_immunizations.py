import unittest
from uuid import uuid7

from pydantic import ValidationError

from src.api.clinical_records.domain.immunizations import (
    PatientImmunizationResponse,
    RecordPatientImmunizationPayload,
    UpdatePatientImmunizationPayload,
)
from src.api.sync.application.capabilities_cases import get_capabilities


class ImmunizationSchemaTests(unittest.TestCase):
    def test_reported_history_preserves_precision_and_optional_details(self):
        for day in ("2020", "2020-05", "2020-05-15"):
            with self.subTest(day=day):
                result = RecordPatientImmunizationPayload.model_validate(
                    {
                        "patientId": str(uuid7()),
                        "vaccineName": "PRIV-E13-VACUNA",
                        "occurrenceDate": day,
                        "recordKind": "reported",
                        "sourceType": "patient",
                    }
                )
                self.assertEqual(result.occurrence_date, day)
                self.assertIsNone(result.lot_number)

    def test_administered_here_requires_encounter(self):
        with self.assertRaises(ValidationError):
            RecordPatientImmunizationPayload.model_validate(
                {
                    "patientId": str(uuid7()),
                    "vaccineName": "Fixture",
                    "occurrenceDate": "2026-11-01",
                    "recordKind": "administered_here",
                }
            )

    def test_invalid_partial_date_and_empty_patch_fail(self):
        with self.assertRaises(ValidationError):
            RecordPatientImmunizationPayload.model_validate(
                {
                    "patientId": str(uuid7()),
                    "vaccineName": "Fixture",
                    "occurrenceDate": "2021-02-29",
                }
            )
        with self.assertRaises(ValidationError):
            UpdatePatientImmunizationPayload.model_validate({})

    def test_immunization_actions_are_offline(self):
        catalog = get_capabilities().value.operation_catalog
        self.assertTrue(
            {
                "RecordPatientImmunization",
                "UpdatePatientImmunization",
                "InvalidatePatientImmunization",
            }.issubset(catalog)
        )

    def test_extended_pediatric_immunization_fields_and_bounds(self):
        payload = RecordPatientImmunizationPayload.model_validate(
            {
                "patientId": str(uuid7()),
                "vaccineName": "Pentavalente",
                "occurrenceDate": "2026-12-01",
                "recordKind": "administered_here",
                "encounterId": str(uuid7()),
                "sourceType": "professional",
                "cvxCode": "120",
                "manufacturer": "Sanofi",
                "expirationDate": "2028-06-30",
                "fundingSource": "private",
                "adverseEventNote": "Febrícula transitoria",
            }
        )
        self.assertEqual(payload.cvx_code, "120")
        self.assertEqual(payload.funding_source, "private")

        with self.assertRaises(ValidationError):
            RecordPatientImmunizationPayload.model_validate(
                {
                    "patientId": str(uuid7()),
                    "vaccineName": "Pentavalente",
                    "occurrenceDate": "2026-12-01",
                    "cvxCode": "CVX-120",
                }
            )

        with self.assertRaises(ValidationError):
            UpdatePatientImmunizationPayload.model_validate(
                {
                    "fundingSource": None,
                }
            )


class ImmunizationUseCaseAndCertificateTests(unittest.IsolatedAsyncioTestCase):
    async def test_persist_update_entered_in_error_and_confidential_exclusion(self):
        from datetime import UTC, date, datetime
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        from src.api.clinical_records.application.immunizations_cases import (
            apply_immunization_operation,
            default_schedule_profile_for_account,
            valid_immunization_details_for_certificate,
        )
        from src.api.clinical_records.domain.immunizations import (
            InvalidatePatientImmunizationPayload,
        )
        from src.core import Ok
        from src.core.utils.utils import Empty

        account_id = uuid7()
        patient_id = uuid7()
        user_id = uuid7()
        public_enc_id = uuid7()
        conf_enc_id = uuid7()
        now = datetime(2025, 6, 15, 12, 0, tzinfo=UTC)
        ctx = SimpleNamespace(
            account=SimpleNamespace(
                id=account_id, location_country="CO", time_zone="America/Bogota"
            ),
            actor=SimpleNamespace(user_id=user_id),
            owner=True,
            clinical_permissions=SimpleNamespace(
                immunizations="read_write", encounters="read_write"
            ),
        )

        # AUD-12: country-derived default profile
        self.assertEqual(
            default_schedule_profile_for_account(
                SimpleNamespace(location_country="VE")
            ),
            "ve_pai_svpp",
        )
        self.assertEqual(
            default_schedule_profile_for_account(
                SimpleNamespace(location_country="CO")
            ),
            "cdc_cdsi",
        )
        self.assertEqual(
            default_schedule_profile_for_account(
                SimpleNamespace(location_country=None)
            ),
            "cdc_cdsi",
        )

        # Persist + Update + Invalidate flow
        imm_id = uuid7()
        stored: dict[object, object] = {}

        async def _add(_db, row):
            stored[row.id] = row

        async def _get(_db, where, **_kwargs):
            return stored.get(where["id"], Empty)

        with (
            patch(
                "src.api.clinical_records.application.immunizations_cases.dao_immunizations.get_by",
                side_effect=_get,
            ),
            patch(
                "src.api.clinical_records.application.immunizations_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_records.application.immunizations_cases.clinical_today",
                AsyncMock(return_value=date(2025, 6, 15)),
            ),
            patch(
                "src.api.clinical_records.application.immunizations_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_records.application.immunizations_cases.dao_immunizations.add",
                side_effect=_add,
            ),
            patch(
                "src.api.clinical_records.application.immunizations_cases.dao_immunizations.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.immunizations_cases.dao_immunization_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.immunizations_cases.project_immunization",
                AsyncMock(),
            ),
        ):
            rec = await apply_immunization_operation(
                SimpleNamespace(),
                ctx,
                "RecordPatientImmunization",
                imm_id,
                0,
                RecordPatientImmunizationPayload(
                    patient_id=patient_id,
                    vaccine_name="Hepatitis B",
                    occurrence_date="2025-05-01",
                    record_kind="reported",
                    source_type="external_document",
                ),
                uuid7(),
            )
            self.assertIsInstance(rec, Ok)
            assert isinstance(rec, Ok)
            assert isinstance(rec.value.state, PatientImmunizationResponse)
            self.assertEqual(rec.value.state.record_status, "valid")

            upd = await apply_immunization_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePatientImmunization",
                imm_id,
                1,
                UpdatePatientImmunizationPayload(
                    cvx_code="08", manufacturer="GlaxoSmithKline"
                ),
                uuid7(),
            )
            self.assertIsInstance(upd, Ok)
            assert isinstance(upd, Ok)
            assert isinstance(upd.value.state, PatientImmunizationResponse)
            self.assertEqual(upd.value.state.cvx_code, "08")

            inv = await apply_immunization_operation(
                SimpleNamespace(),
                ctx,
                "InvalidatePatientImmunization",
                imm_id,
                2,
                InvalidatePatientImmunizationPayload(
                    correction_reason="Registro duplicado"
                ),
                uuid7(),
            )
            self.assertIsInstance(inv, Ok)
            assert isinstance(inv, Ok)
            assert isinstance(inv.value.state, PatientImmunizationResponse)
            self.assertEqual(inv.value.state.record_status, "entered-in-error")

        # AUD-05: confidential-encounter dose is strictly excluded from VAC snapshot
        pub_row = SimpleNamespace(
            id=uuid7(),
            patient_id=patient_id,
            encounter_id=public_enc_id,
            vaccine_name="BCG",
            cvx_code="19",
            occurrence_date="2025-01-02",
            record_kind="administered_here",
            source_type="professional",
            captured_at_local=None,
            product_name="BCG-SSI",
            dose_description="0.05 ml ID",
            lot_number="L1",
            route="intradermal",
            body_site="deltoid_left",
            location_text="Consultorio 1",
            administrator_name="Enf. Ana",
            manufacturer="Serum",
            expiration_date=None,
            funding_source="public",
            adverse_event_note=None,
            contraindication_note=None,
            record_status="valid",
            correction_reason=None,
            date_added=now,
            date_updated=now,
            version=1,
        )
        conf_row = SimpleNamespace(
            **{
                **pub_row.__dict__,
                "id": uuid7(),
                "encounter_id": conf_enc_id,
                "vaccine_name": "VPH",
            }
        )
        indep_row = SimpleNamespace(
            **{
                **pub_row.__dict__,
                "id": uuid7(),
                "encounter_id": None,
                "vaccine_name": "SRP",
            }
        )

        async def _enc_check(_db, _acc, _pat, enc_id, *, include_confidential=False):
            return enc_id == public_enc_id or include_confidential

        with (
            patch(
                "src.api.clinical_records.application.immunizations_cases.dao_immunizations.page",
                AsyncMock(return_value=([pub_row, conf_row, indep_row], 3)),
            ),
            patch(
                "src.api.clinical_records.application.immunizations_cases.encounter_for_record",
                side_effect=_enc_check,
            ),
        ):
            cert_doses = await valid_immunization_details_for_certificate(
                SimpleNamespace(), account_id, patient_id
            )
        self.assertEqual([d.vaccine_name for d in cert_doses], ["BCG", "SRP"])


if __name__ == "__main__":
    unittest.main()
