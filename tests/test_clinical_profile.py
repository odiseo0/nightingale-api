import unittest
from datetime import date
from types import SimpleNamespace
from uuid import uuid7

from pydantic import ValidationError

from src.api.clinical_records.application.clinical_cases import (
    apply_clinical_operation,
    clinical_profile_response,
)
from src.api.clinical_records.domain.clinical import (
    ClinicalHistoryQuery,
    ClinicalProfileResponse,
    SetPatientPerinatalProfilePayload,
    SetPatientSexAtBirthPayload,
)
from src.api.clinical_records.repository.models import PatientClinicalProfileHistory
from src.api.sync.application.capabilities_cases import get_capabilities


class ClinicalProfileTests(unittest.TestCase):
    def test_payload_requires_explicit_sex_and_uses_unknown_source(self):
        payload = SetPatientSexAtBirthPayload.model_validate({"sexAtBirth": None})
        self.assertIsNone(payload.sex_at_birth)
        self.assertEqual(payload.source_type, "unknown")
        with self.assertRaises(ValidationError):
            SetPatientSexAtBirthPayload.model_validate({"sourceType": "patient"})
        with self.assertRaises(ValidationError):
            SetPatientSexAtBirthPayload.model_validate(
                {"sexAtBirth": "other", "actorUserId": str(uuid7())}
            )

    def test_birth_history_accepts_incremental_version_filter(self):
        self.assertEqual(
            ClinicalHistoryQuery.model_validate({"afterVersion": 2}).after_version, 2
        )
        with self.assertRaises(ValidationError):
            ClinicalHistoryQuery.model_validate({"afterVersion": -1})
        with self.assertRaises(ValidationError):
            ClinicalHistoryQuery.model_validate({"unknown": 1})

    def test_action_is_available_offline(self):
        capabilities = get_capabilities().value
        self.assertIn("SetPatientSexAtBirth", capabilities.operation_catalog)
        self.assertNotIn("SetPatientSexAtBirth", capabilities.online_only_actions)

    def test_age_uses_full_years_and_leap_day_rule(self):
        patient = SimpleNamespace(
            patient_id=uuid7(), birth_date=date(2000, 2, 29), version=3
        )
        profile = SimpleNamespace(
            sex_at_birth="unknown",
            source_type="patient",
            version=2,
            date_added=None,
            date_updated=None,
        )
        self.assertEqual(
            clinical_profile_response(profile, patient, date(2026, 2, 28)).age_years, 25
        )
        response = clinical_profile_response(profile, patient, date(2026, 3, 1))
        self.assertEqual(response.age_years, 26)
        self.assertEqual(response.patient_version, 3)
        self.assertEqual(response.age_as_of, date(2026, 3, 1))

    def test_missing_birth_date_produces_no_age(self):
        patient = SimpleNamespace(patient_id=uuid7(), birth_date=None, version=1)
        profile = SimpleNamespace(
            sex_at_birth=None,
            source_type="unknown",
            version=1,
            date_added=None,
            date_updated=None,
        )
        self.assertIsNone(
            clinical_profile_response(profile, patient, date(2026, 11, 15)).age_years
        )

    def test_perinatal_payload_validation_and_offline_capability(self):
        payload = SetPatientPerinatalProfilePayload.model_validate(
            {
                "gestationalAgeWeeks": 32,
                "gestationalAgeDays": 4,
                "birthWeightG": 1650,
                "sourceType": "external_document",
            }
        )
        self.assertEqual(payload.gestational_age_weeks, 32)
        self.assertEqual(payload.gestational_age_days, 4)
        self.assertEqual(payload.birth_weight_g, 1650)

        for invalid in (
            {},
            {"gestationalAgeWeeks": 21},
            {"gestationalAgeWeeks": 45},
            {"gestationalAgeWeeks": True},
            {"gestationalAgeWeeks": None, "gestationalAgeDays": 2},
            {"gestationalAgeDays": 7, "gestationalAgeWeeks": 35},
            {"birthWeightG": 199},
        ):
            with self.assertRaises(ValidationError):
                SetPatientPerinatalProfilePayload.model_validate(invalid)

        capabilities = get_capabilities().value
        self.assertIn("SetPatientPerinatalProfile", capabilities.operation_catalog)
        self.assertNotIn("SetPatientPerinatalProfile", capabilities.online_only_actions)

    def test_apply_clinical_operation_preserves_perinatal_and_sex_across_updates(self):
        import asyncio
        from datetime import UTC, datetime
        from unittest.mock import AsyncMock, patch

        from src.api.accounts.domain.accounts import AccountContext, ClinicalPermissions
        from src.api.authorization.domain.authorization import AuthenticatedActor
        from src.core import Err, Ok

        account_id = uuid7()
        patient_id = uuid7()
        user_id = uuid7()
        now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
        ctx = AccountContext(
            actor=AuthenticatedActor(
                user_id=user_id, device_id=uuid7(), token_id=uuid7()
            ),
            account=SimpleNamespace(
                id=account_id,
                time_zone="America/Caracas",
                status="active",
                enabled_specialty_modules=["pediatrics"],
            ),
            device_status="active",
            owner=True,
            clinical_permissions=ClinicalPermissions(),
        )
        patient = SimpleNamespace(
            patient_id=patient_id, birth_date=date(2026, 8, 1), version=1
        )
        stored: dict[str, object] = {}
        history_rows: list[PatientClinicalProfileHistory] = []

        async def fake_add(db, obj):
            if hasattr(obj, "sex_at_birth") and not hasattr(obj, "action"):
                stored["profile"] = obj

        async def fake_hist_add(db, obj):
            history_rows.append(obj)

        async def run():
            with (
                patch(
                    "src.api.clinical_records.application.clinical_cases.clinical_patient",
                    AsyncMock(return_value=patient),
                ),
                patch(
                    "src.api.clinical_records.application.clinical_cases.lock_clinical_patient",
                    AsyncMock(return_value=patient),
                ),
                patch(
                    "src.api.clinical_records.application.clinical_cases.clinical_server_time",
                    AsyncMock(return_value=now),
                ),
                patch(
                    "src.api.clinical_records.application.clinical_cases.clinical_today",
                    AsyncMock(return_value=date(2026, 12, 11)),
                ),
                patch(
                    "src.api.clinical_records.application.clinical_cases.dao_clinical_profiles.get_by",
                    AsyncMock(
                        side_effect=lambda *a, **kw: (
                            stored.get("profile")
                            or __import__(
                                "src.core.utils.utils", fromlist=["Empty"]
                            ).Empty
                        )
                    ),
                ),
                patch(
                    "src.api.clinical_records.application.clinical_cases.dao_clinical_profiles.add",
                    AsyncMock(side_effect=fake_add),
                ),
                patch(
                    "src.api.clinical_records.application.clinical_cases.dao_clinical_profiles.flush",
                    AsyncMock(),
                ),
                patch(
                    "src.api.clinical_records.application.clinical_cases.dao_clinical_profile_histories.add",
                    AsyncMock(side_effect=fake_hist_add),
                ),
            ):
                from src.api.authorization.domain.errors import AccessDenied

                denied_ctx = AccountContext(
                    actor=ctx.actor,
                    account=SimpleNamespace(
                        id=account_id,
                        time_zone="America/Caracas",
                        status="active",
                        enabled_specialty_modules=[],
                    ),
                    device_status="active",
                    owner=True,
                    clinical_permissions=ClinicalPermissions(),
                )
                denied = await apply_clinical_operation(
                    AsyncMock(),
                    denied_ctx,
                    "SetPatientPerinatalProfile",
                    patient_id,
                    0,
                    SetPatientPerinatalProfilePayload.model_validate(
                        {"gestationalAgeWeeks": 32, "gestationalAgeDays": 3}
                    ),
                    uuid7(),
                )
                self.assertIsInstance(denied, Err)
                assert isinstance(denied, Err)
                self.assertIsInstance(denied.error, AccessDenied)

                res1 = await apply_clinical_operation(
                    AsyncMock(),
                    ctx,
                    "SetPatientPerinatalProfile",
                    patient_id,
                    0,
                    SetPatientPerinatalProfilePayload.model_validate(
                        {
                            "gestationalAgeWeeks": 32,
                            "gestationalAgeDays": 3,
                            "birthWeightG": 1600,
                            "sourceType": "professional",
                        }
                    ),
                    uuid7(),
                )
                self.assertIsInstance(res1, Ok)
                assert isinstance(res1, Ok)
                assert isinstance(res1.value.state, ClinicalProfileResponse)
                self.assertEqual(res1.value.version, 1)
                self.assertEqual(res1.value.state.gestational_age_weeks, 32)
                self.assertIsNone(res1.value.state.sex_at_birth)

                res2 = await apply_clinical_operation(
                    AsyncMock(),
                    ctx,
                    "SetPatientSexAtBirth",
                    patient_id,
                    1,
                    SetPatientSexAtBirthPayload.model_validate(
                        {"sexAtBirth": "female", "sourceType": "professional"}
                    ),
                    uuid7(),
                )
                self.assertIsInstance(res2, Ok)
                assert isinstance(res2, Ok)
                assert isinstance(res2.value.state, ClinicalProfileResponse)
                self.assertEqual(res2.value.version, 2)
                self.assertEqual(res2.value.state.sex_at_birth, "female")
                self.assertEqual(res2.value.state.gestational_age_weeks, 32)
                self.assertEqual(res2.value.state.birth_weight_g, 1600)

                res3 = await apply_clinical_operation(
                    AsyncMock(),
                    ctx,
                    "SetPatientPerinatalProfile",
                    patient_id,
                    2,
                    SetPatientPerinatalProfilePayload.model_validate(
                        {"gestationalAgeWeeks": 33, "gestationalAgeDays": 0}
                    ),
                    uuid7(),
                )
                self.assertIsInstance(res3, Ok)
                assert isinstance(res3, Ok)
                assert isinstance(res3.value.state, ClinicalProfileResponse)
                self.assertEqual(res3.value.state.source_type, "professional")
                self.assertEqual(history_rows[-1].source_type, "professional")
                self.assertIsNone(res3.value.state.neonatal_jaundice)

                res4 = await apply_clinical_operation(
                    AsyncMock(),
                    ctx,
                    "SetPatientPerinatalProfile",
                    patient_id,
                    3,
                    SetPatientPerinatalProfilePayload.model_validate(
                        {
                            "deliveryMode": "cesarean",
                            "apgar1min": 8,
                            "apgar5min": 9,
                            "birthLengthCm": "48.50",
                            "birthHeadCircumferenceCm": "34.25",
                            "bloodTypeRh": "O+",
                            "prenatalVisitsCount": 9,
                            "prenatalComplicationsNote": "Sin complicaciones mayores",
                            "perinatalComplicationsNote": "Adaptación neonatal normal",
                            "nicuStayDays": 0,
                            "neonatalJaundice": False,
                        }
                    ),
                    uuid7(),
                )
                self.assertIsInstance(res4, Ok)
                assert isinstance(res4, Ok)
                assert isinstance(res4.value.state, ClinicalProfileResponse)
                self.assertEqual(res4.value.version, 4)
                self.assertEqual(res4.value.state.delivery_mode, "cesarean")
                self.assertEqual(res4.value.state.apgar_1min, 8)
                self.assertEqual(res4.value.state.apgar_5min, 9)
                self.assertEqual(str(res4.value.state.birth_length_cm), "48.50")
                self.assertEqual(
                    str(res4.value.state.birth_head_circumference_cm), "34.25"
                )
                self.assertEqual(res4.value.state.blood_type_rh, "O+")
                self.assertEqual(res4.value.state.prenatal_visits_count, 9)
                self.assertEqual(res4.value.state.nicu_stay_days, 0)
                self.assertFalse(res4.value.state.neonatal_jaundice)
                self.assertEqual(history_rows[-1].delivery_mode, "cesarean")
                self.assertEqual(history_rows[-1].apgar_5min, 9)

                res5 = await apply_clinical_operation(
                    AsyncMock(),
                    ctx,
                    "SetPatientSexAtBirth",
                    patient_id,
                    4,
                    SetPatientSexAtBirthPayload.model_validate(
                        {"sexAtBirth": "male", "sourceType": "professional"}
                    ),
                    uuid7(),
                )
                self.assertIsInstance(res5, Ok)
                assert isinstance(res5, Ok)
                assert isinstance(res5.value.state, ClinicalProfileResponse)
                self.assertEqual(res5.value.state.delivery_mode, "cesarean")
                self.assertEqual(res5.value.state.blood_type_rh, "O+")
                self.assertFalse(res5.value.state.neonatal_jaundice)

        asyncio.run(run())

    def test_extended_perinatal_payload_validation_and_camel_case(self):
        payload = SetPatientPerinatalProfilePayload.model_validate(
            {
                "deliveryMode": "vaginal",
                "apgar1min": 9,
                "apgar5min": 10,
                "birthLengthCm": "50.5",
                "birthHeadCircumferenceCm": "35.0",
                "bloodTypeRh": "A+",
                "prenatalVisitsCount": 12,
                "prenatalComplicationsNote": "Anemia leve corregida",
                "perinatalComplicationsNote": "Parto eutócico",
                "nicuStayDays": 2,
                "neonatalJaundice": True,
            }
        )
        dumped = payload.model_dump(mode="json", by_alias=True)
        for key in (
            "deliveryMode",
            "apgar1min",
            "apgar5min",
            "birthLengthCm",
            "birthHeadCircumferenceCm",
            "bloodTypeRh",
            "prenatalVisitsCount",
            "prenatalComplicationsNote",
            "perinatalComplicationsNote",
            "nicuStayDays",
            "neonatalJaundice",
        ):
            self.assertIn(key, dumped)

        for invalid in (
            {"apgar1min": -1},
            {"apgar1min": 11},
            {"apgar5min": 11},
            {"birthLengthCm": "19.9"},
            {"birthLengthCm": "70.1"},
            {"birthLengthCm": True},
            {"birthHeadCircumferenceCm": "14.9"},
            {"birthHeadCircumferenceCm": "55.1"},
            {"birthHeadCircumferenceCm": False},
            {"deliveryMode": "water"},
            {"bloodTypeRh": "C+"},
            {"prenatalVisitsCount": 41},
            {"nicuStayDays": -1},
            {"nicuStayDays": 366},
            {"neonatalJaundice": 1},
            {"prenatalComplicationsNote": "   "},
            {"perinatalComplicationsNote": "   "},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                SetPatientPerinatalProfilePayload.model_validate(invalid)


if __name__ == "__main__":
    unittest.main()
