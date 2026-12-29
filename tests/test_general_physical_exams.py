import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.accounts import (
    AccountContext,
    ClinicalPermissions,
    is_general_medicine_mode,
)
from src.api.accounts.domain.errors import AccountRuleError
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.clinical_records.application.general_exam_cases import (
    apply_general_physical_exam_operation,
    read_general_physical_exams,
)
from src.api.clinical_records.domain.general_exam import (
    GENERAL_EXAM_SYSTEMS,
    CaptureGeneralPhysicalExamPayload,
    GeneralPhysicalExamQuery,
    GeneralPhysicalExamResponse,
    InvalidateGeneralPhysicalExamPayload,
    UpdateGeneralPhysicalExamPayload,
)
from src.api.clinical_records.repository.models import GeneralPhysicalExam
from src.api.encounters.repository.dao import ClinicalEncounterDAO
from src.api.sync.application.capabilities_cases import get_capabilities
from src.core import Err, Ok
from src.core.schema import PaginatedResponse
from src.core.utils.utils import Empty


def _ctx(
    *, owner: bool = True, encounters: str = "read_write", modules=None, account=None
):
    return AccountContext(
        actor=AuthenticatedActor(user_id=uuid7(), device_id=uuid7(), token_id=uuid7()),
        account=account
        or SimpleNamespace(
            id=uuid7(),
            time_zone="America/Caracas",
            status="active",
            enabled_specialty_modules=modules if modules is not None else [],
        ),
        device_status="active",
        owner=owner,
        clinical_permissions=ClinicalPermissions(encounters=encounters),
    )


class GeneralPhysicalExamsTests(unittest.IsolatedAsyncioTestCase):
    def test_is_general_medicine_mode_and_domain_defaults(self):
        self.assertTrue(is_general_medicine_mode(_ctx(modules=[])))
        self.assertFalse(is_general_medicine_mode(_ctx(modules=["pediatrics"])))
        self.assertFalse(is_general_medicine_mode(_ctx(modules=["dentistry"])))

        now = datetime(2026, 12, 27, 19, 0, tzinfo=UTC)
        payload = CaptureGeneralPhysicalExamPayload.model_validate(
            {"patientId": uuid7(), "examinedAt": now}
        )
        for system in GENERAL_EXAM_SYSTEMS:
            self.assertEqual(getattr(payload, f"{system}_status"), "not_examined")
            self.assertIsNone(getattr(payload, f"{system}_note"))

        with self.assertRaises(ValidationError):
            CaptureGeneralPhysicalExamPayload.model_validate(
                {
                    "patientId": uuid7(),
                    "examinedAt": now,
                    "cardiopulmonaryStatus": "not_examined",
                    "cardiopulmonaryNote": "Ruidos cardíacos rítmicos",
                }
            )

        with self.assertRaises(ValidationError):
            UpdateGeneralPhysicalExamPayload.model_validate(
                {"abdomenStatus": "not_examined", "abdomenNote": "Blando depresible"}
            )

        caps = get_capabilities().value
        for action in (
            "CaptureGeneralPhysicalExam",
            "UpdateGeneralPhysicalExam",
            "InvalidateGeneralPhysicalExam",
        ):
            self.assertIn(action, caps.operation_catalog)
            self.assertNotIn(action, caps.online_only_actions)

    async def test_capture_update_invalidate_and_d31_historical_preservation(self):
        gp_ctx = _ctx(modules=[])
        ped_ctx = _ctx(
            modules=["pediatrics"],
            account=SimpleNamespace(
                id=gp_ctx.account.id,
                time_zone="America/Caracas",
                status="active",
                enabled_specialty_modules=["pediatrics"],
            ),
        )
        patient_id = uuid7()
        encounter_id = uuid7()
        exam_id = uuid7()
        now = datetime(2026, 12, 27, 19, 0, tzinfo=UTC)

        stored: dict[object, GeneralPhysicalExam] = {}
        histories: list[object] = []

        async def fake_get_by(db, *, where, **kwargs):
            return stored.get(where["id"], Empty)

        async def fake_add(db, row):
            stored[row.id] = row
            return row

        async def fake_add_hist(db, row):
            histories.append(row)
            return row

        fake_db = object()
        with (
            patch(
                "src.api.clinical_records.application.general_exam_cases.dao_general_physical_exams.get_by",
                side_effect=fake_get_by,
            ),
            patch(
                "src.api.clinical_records.application.general_exam_cases.dao_general_physical_exams.add",
                side_effect=fake_add,
            ),
            patch(
                "src.api.clinical_records.application.general_exam_cases.dao_general_physical_exams.flush",
                new=AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.general_exam_cases.dao_general_physical_exams.active_for_encounter",
                new=AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.clinical_records.application.general_exam_cases.dao_general_physical_exam_histories.add",
                side_effect=fake_add_hist,
            ),
            patch(
                "src.api.clinical_records.application.general_exam_cases.lock_clinical_patient",
                new=AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_records.application.general_exam_cases.valid_encounter_for_record",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.clinical_records.application.general_exam_cases.is_encounter_closed",
                new=AsyncMock(return_value=False),
            ),
            patch(
                "src.api.clinical_records.application.general_exam_cases.clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_records.application.general_exam_cases.project_general_physical_exam",
                new=AsyncMock(),
            ),
        ):
            cap = await apply_general_physical_exam_operation(
                fake_db,
                gp_ctx,
                "CaptureGeneralPhysicalExam",
                exam_id,
                0,
                CaptureGeneralPhysicalExamPayload.model_validate(
                    {
                        "patientId": patient_id,
                        "encounterId": encounter_id,
                        "examinedAt": now,
                        "cardiopulmonaryStatus": "normal",
                        "cardiopulmonaryNote": "Sin soplos ni agregados",
                    }
                ),
                uuid7(),
            )
            self.assertIsInstance(cap, Ok)
            assert isinstance(cap, Ok)
            self.assertEqual(cap.value.version, 1)
            self.assertEqual(cap.value.changes[0].audience, "clinical_encounters")

            # Merged not_examined + existing note must reject
            bad_upd = await apply_general_physical_exam_operation(
                fake_db,
                gp_ctx,
                "UpdateGeneralPhysicalExam",
                exam_id,
                1,
                UpdateGeneralPhysicalExamPayload.model_validate(
                    {"cardiopulmonaryStatus": "not_examined"}
                ),
                uuid7(),
            )
            self.assertIsInstance(bad_upd, Err)
            assert isinstance(bad_upd, Err)
            assert isinstance(bad_upd.error, AccountRuleError)
            self.assertEqual(bad_upd.error.code, "VALIDATION_ERROR")

            upd = await apply_general_physical_exam_operation(
                fake_db,
                gp_ctx,
                "UpdateGeneralPhysicalExam",
                exam_id,
                1,
                UpdateGeneralPhysicalExamPayload.model_validate(
                    {
                        "abdomenStatus": "abnormal",
                        "abdomenNote": "Dolor leve en fosa ilíaca derecha",
                    }
                ),
                uuid7(),
            )
            self.assertIsInstance(upd, Ok)
            assert isinstance(upd, Ok)
            self.assertEqual(upd.value.version, 2)

            # Pediatric account cannot capture/edit general exams
            denied_ped = await apply_general_physical_exam_operation(
                fake_db,
                ped_ctx,
                "CaptureGeneralPhysicalExam",
                uuid7(),
                0,
                CaptureGeneralPhysicalExamPayload.model_validate(
                    {"patientId": patient_id, "examinedAt": now}
                ),
                uuid7(),
            )
            self.assertIsInstance(denied_ped, Err)
            assert isinstance(denied_ped, Err)
            self.assertIsInstance(denied_ped.error, AccountRuleError)
            assert isinstance(denied_ped.error, AccountRuleError)
            self.assertEqual(denied_ped.error.code, "SPECIALTY_MODULE_DISABLED")

            # D31: historical read remains available when Pediatrics is later enabled
            class _Tx:
                async def __aenter__(self):
                    return None

                async def __aexit__(self, *args):
                    return False

            with (
                patch(
                    "src.api.clinical_records.application.general_exam_cases.transaction",
                    return_value=_Tx(),
                ),
                patch(
                    "src.api.clinical_records.application.general_exam_cases.clinical_read_scope",
                    new=AsyncMock(return_value=Ok(ped_ctx)),
                ),
                patch(
                    "src.api.clinical_records.application.general_exam_cases.clinical_patient",
                    new=AsyncMock(return_value=SimpleNamespace(id=patient_id)),
                ),
                patch(
                    "src.api.clinical_records.application.general_exam_cases.dao_general_physical_exams.page",
                    new=AsyncMock(return_value=([stored[exam_id]], 1)),
                ),
                patch(
                    "src.api.clinical_records.application.general_exam_cases.record_clinical_read",
                    new=AsyncMock(),
                ),
            ):
                hist_read = await read_general_physical_exams(
                    fake_db,
                    "tok",
                    gp_ctx.account.id,
                    patient_id,
                    GeneralPhysicalExamQuery(),
                )
                self.assertIsInstance(hist_read, Ok)
                assert isinstance(hist_read, Ok)
                assert isinstance(hist_read.value, PaginatedResponse)
                self.assertEqual(hist_read.value.total, 1)

            inv = await apply_general_physical_exam_operation(
                fake_db,
                gp_ctx,
                "InvalidateGeneralPhysicalExam",
                exam_id,
                2,
                InvalidateGeneralPhysicalExamPayload.model_validate(
                    {"correctionReason": "Corrección"}
                ),
                uuid7(),
            )
            self.assertIsInstance(inv, Ok)
            assert isinstance(inv, Ok)
            assert isinstance(inv.value.state, GeneralPhysicalExamResponse)
            self.assertEqual(inv.value.state.record_status, "entered-in-error")

    async def test_d58_linked_non_confidential_child_types_includes_general_physical_exams(
        self,
    ):
        called_sqls: list[str] = []

        class FakeDb:
            async def scalar(self, stmt, params):
                sql = str(stmt)
                called_sqls.append(sql)
                return 1 if "general_physical_exams" in sql else None

        found = await ClinicalEncounterDAO(
            SimpleNamespace()
        ).linked_non_confidential_child_types(FakeDb(), uuid7(), uuid7())
        self.assertIn("general_physical_exams", found)

    async def test_invalidate_allowed_after_module_enabled_and_type_hints_resolve(self):
        import typing

        from src.api.accounts.domain.accounts import ProfessionalPayload
        from src.api.clinical_records.repository.dao import GeneralPhysicalExamDAO

        self.assertTrue(
            typing.get_type_hints(GeneralPhysicalExamDAO.active_for_encounter)
        )
        self.assertTrue(typing.get_type_hints(ProfessionalPayload.present_fields))

        ped_ctx = _ctx(modules=["pediatrics"])
        now = datetime(2026, 12, 27, 19, 30, tzinfo=UTC)
        exam_id = uuid7()
        patient_id = uuid7()
        row = GeneralPhysicalExam(
            id=exam_id,
            account_id=ped_ctx.account.id,
            patient_id=patient_id,
            encounter_id=None,
            examined_at=now,
            captured_at_local=None,
            general_appearance_status="normal",
            general_appearance_note="Conservado",
            head_ent_status="not_examined",
            head_ent_note=None,
            neck_thyroid_status="not_examined",
            neck_thyroid_note=None,
            cardiopulmonary_status="not_examined",
            cardiopulmonary_note=None,
            abdomen_status="not_examined",
            abdomen_note=None,
            genitourinary_status="not_examined",
            genitourinary_note=None,
            musculoskeletal_extremities_status="not_examined",
            musculoskeletal_extremities_note=None,
            neurological_skin_status="not_examined",
            neurological_skin_note=None,
            summary_notes=None,
            record_status="valid",
            correction_reason=None,
            created_by_user_id=ped_ctx.actor.user_id,
            updated_by_user_id=ped_ctx.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        with (
            patch(
                "src.api.clinical_records.application.general_exam_cases.dao_general_physical_exams.get_by",
                new=AsyncMock(return_value=row),
            ),
            patch(
                "src.api.clinical_records.application.general_exam_cases.dao_general_physical_exams.flush",
                new=AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.general_exam_cases.dao_general_physical_exam_histories.add",
                new=AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.general_exam_cases.clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_records.application.general_exam_cases.project_general_physical_exam",
                new=AsyncMock(),
            ),
        ):
            inv = await apply_general_physical_exam_operation(
                SimpleNamespace(),
                ped_ctx,
                "InvalidateGeneralPhysicalExam",
                exam_id,
                1,
                InvalidateGeneralPhysicalExamPayload.model_validate(
                    {"correctionReason": "Limpieza D58"}
                ),
                uuid7(),
            )
            self.assertIsInstance(inv, Ok)
            assert isinstance(inv, Ok)
            assert isinstance(inv.value.state, GeneralPhysicalExamResponse)
            self.assertEqual(inv.value.state.record_status, "entered-in-error")


if __name__ == "__main__":
    unittest.main()
