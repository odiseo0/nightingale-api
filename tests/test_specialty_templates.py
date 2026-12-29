import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.accounts import AccountContext, ClinicalPermissions
from src.api.accounts.domain.errors import AccountRuleError
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.authorization.domain.errors import AccessDenied
from src.api.specialties.application.template_cases import apply_specialty_operation
from src.api.specialties.domain.records import (
    CaptureSpecialtyRecordPayload,
    SpecialtyRecordResponse,
    SpecialtyRecordValue,
    UpdateSpecialtyRecordPayload,
)
from src.api.specialties.domain.templates import (
    CreateSpecialtyTemplatePayload,
    SpecialtyTemplateField,
    SpecialtyTemplateResponse,
    UpdateSpecialtyTemplatePayload,
)
from src.api.specialties.repository.models import (
    SpecialtyRecordValueRow,
    SpecialtyTemplate,
    SpecialtyTemplateFieldRow,
)
from src.core import Err, Ok
from src.core.utils.utils import Empty

FIELD = {
    "fieldKey": "motivo",
    "label": "Motivo",
    "fieldKind": "text",
    "displayOrder": 1,
}


class SpecialtyTemplateSchemaTests(unittest.TestCase):
    def test_template_with_unique_typed_fields(self):
        result = CreateSpecialtyTemplatePayload.model_validate(
            {
                "name": "PRIV-E19-ODONTO-CONSULTA",
                "fields": [
                    FIELD,
                    {
                        "fieldKey": "dolor",
                        "label": "Dolor",
                        "fieldKind": "boolean",
                        "displayOrder": 2,
                    },
                ],
            }
        )
        self.assertEqual(result.specialty, "dentistry")
        self.assertFalse(result.fields[1].required)

    def test_duplicate_keys_and_bad_options_fail(self):
        with self.assertRaises(ValidationError):
            CreateSpecialtyTemplatePayload.model_validate(
                {
                    "name": "X",
                    "fields": [FIELD, dict(FIELD, label="Otro")],
                }
            )
        with self.assertRaises(ValidationError):
            SpecialtyTemplateField.model_validate(
                {
                    "fieldKey": "a",
                    "label": "A",
                    "fieldKind": "text",
                    "options": "solo",
                    "displayOrder": 1,
                }
            )

    def test_empty_patch_fails(self):
        with self.assertRaises(ValidationError):
            UpdateSpecialtyTemplatePayload.model_validate({})

    def test_record_value_is_single_typed_and_absent_fields_stay_absent(self):
        with self.assertRaises(ValidationError):
            SpecialtyRecordValue.model_validate({"fieldKey": "a"})
        with self.assertRaises(ValidationError):
            SpecialtyRecordValue.model_validate(
                {
                    "fieldKey": "a",
                    "valueText": "x",
                    "valueBoolean": True,
                }
            )
        record = CaptureSpecialtyRecordPayload.model_validate(
            {
                "patientId": str(uuid7()),
                "templateId": str(uuid7()),
                "values": [{"fieldKey": "motivo", "valueText": "Revisión"}],
            }
        )
        self.assertEqual(len(record.values), 1)

    def test_record_patch_requires_a_field(self):
        with self.assertRaises(ValidationError):
            UpdateSpecialtyRecordPayload.model_validate({})

    def test_template_accepts_pediatrics_and_rejects_unknown_specialty(self):
        ped = CreateSpecialtyTemplatePayload.model_validate(
            {
                "name": "PED-CONTROL-SANO",
                "specialty": "pediatrics",
                "fields": [FIELD],
            }
        )
        self.assertEqual(ped.specialty, "pediatrics")

        with self.assertRaises(ValidationError):
            CreateSpecialtyTemplatePayload.model_validate(
                {
                    "name": "INVALID",
                    "specialty": "cardiology",
                    "fields": [FIELD],
                }
            )

    def test_template_accepts_general_for_create_and_update(self):
        general = CreateSpecialtyTemplatePayload.model_validate(
            {
                "name": "GEN-ANTECEDENTES",
                "specialty": "general",
                "fields": [FIELD],
            }
        )
        self.assertEqual(general.specialty, "general")

        updated = UpdateSpecialtyTemplatePayload.model_validate(
            {
                "name": "GEN-ANTECEDENTES-V2",
                "specialty": "general",
                "fields": [
                    FIELD,
                    {
                        "fieldKey": "alergia",
                        "label": "Alergia",
                        "fieldKind": "boolean",
                        "displayOrder": 2,
                    },
                ],
            }
        )
        self.assertEqual(updated.specialty, "general")
        self.assertEqual(len(updated.fields), 2)

        with self.assertRaises(ValidationError):
            CreateSpecialtyTemplatePayload.model_validate(
                {
                    "name": "GEN-DUP-ORDER",
                    "specialty": "general",
                    "fields": [
                        FIELD,
                        {
                            "fieldKey": "otro",
                            "label": "Otro",
                            "fieldKind": "text",
                            "displayOrder": 1,
                        },
                    ],
                }
            )
        with self.assertRaises(ValidationError):
            CreateSpecialtyTemplatePayload.model_validate(
                {
                    "name": "GEN-DUP-KEY",
                    "specialty": "general",
                    "fields": [FIELD, dict(FIELD, label="Otro", displayOrder=2)],
                }
            )
        with self.assertRaises(ValidationError):
            SpecialtyTemplateField.model_validate(
                {
                    "fieldKey": "tipo",
                    "label": "Tipo",
                    "fieldKind": "text",
                    "options": "A| ",
                    "displayOrder": 1,
                }
            )


def _ctx(*, modules=None, specialty_templates: str = "read_write"):
    return AccountContext(
        actor=AuthenticatedActor(user_id=uuid7(), device_id=uuid7(), token_id=uuid7()),
        account=SimpleNamespace(
            id=uuid7(),
            time_zone="America/Caracas",
            status="active",
            enabled_specialty_modules=modules if modules is not None else [],
        ),
        device_status="active",
        owner=True,
        clinical_permissions=ClinicalPermissions(
            specialty_templates=specialty_templates
        ),
    )


class SpecialtyTemplateGeneralUseCaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_general_account_creates_general_template_and_rejects_other_specialties(
        self,
    ):
        ctx = _ctx(modules=[])
        now = datetime(2026, 12, 27, 19, 30, tzinfo=UTC)
        template_id = uuid7()
        payload = CreateSpecialtyTemplatePayload.model_validate(
            {
                "name": "GEN-NOTAS-ADICIONALES",
                "specialty": "general",
                "fields": [FIELD],
            }
        )

        stored_fields = []

        async def _replace_fields(_db, _account_id, _tid, _ver, rows):
            stored_fields.clear()
            stored_fields.extend(rows)

        with (
            patch(
                "src.api.specialties.application.template_cases.dao_templates.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.specialties.application.template_cases.dao_templates.add",
                AsyncMock(),
            ) as add_tpl,
            patch(
                "src.api.specialties.application.template_cases.dao_template_fields.replace_for_version",
                AsyncMock(side_effect=_replace_fields),
            ),
            patch(
                "src.api.specialties.application.template_cases.dao_template_fields.for_version",
                AsyncMock(side_effect=lambda *_args: list(stored_fields)),
            ),
            patch(
                "src.api.specialties.application.template_cases.dao_template_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.template_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
        ):
            res = await apply_specialty_operation(
                SimpleNamespace(),
                ctx,
                "CreateSpecialtyTemplate",
                template_id,
                0,
                payload,
                uuid7(),
            )
            self.assertIsInstance(res, Ok)
            assert isinstance(res, Ok)
            effect = res.value
            assert isinstance(effect.state, SpecialtyTemplateResponse)
            self.assertEqual(effect.state.specialty, "general")
            self.assertEqual(effect.changes[0].entity_type, "specialty_template")
            self.assertEqual(effect.changes[0].audience, "clinical_specialty_templates")
            add_tpl.assert_awaited_once()

            for blocked in ("dentistry", "pediatrics"):
                bad_payload = CreateSpecialtyTemplatePayload.model_validate(
                    {
                        "name": f"BLOCKED-{blocked}",
                        "specialty": blocked,
                        "fields": [FIELD],
                    }
                )
                denied = await apply_specialty_operation(
                    SimpleNamespace(),
                    ctx,
                    "CreateSpecialtyTemplate",
                    uuid7(),
                    0,
                    bad_payload,
                    uuid7(),
                )
                self.assertEqual(denied, Err(AccessDenied()))

    async def test_update_general_template_preserves_specialty_and_blocks_cross_profile_mutation(
        self,
    ):
        ctx = _ctx(modules=[])
        now = datetime(2026, 12, 27, 19, 35, tzinfo=UTC)
        template_id = uuid7()
        row = SpecialtyTemplate(
            id=template_id,
            account_id=ctx.account.id,
            name="GEN-ORIGINAL",
            specialty="general",
            template_status="active",
            change_note=None,
            created_by_user_id=ctx.actor.user_id,
            updated_by_user_id=ctx.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        stored_fields = [
            SpecialtyTemplateFieldRow(
                id=uuid7(),
                account_id=ctx.account.id,
                template_id=template_id,
                template_version=2,
                field_key="motivo",
                label="Motivo v2",
                field_kind="text",
                required=False,
                options=None,
                display_order=1,
            )
        ]

        with (
            patch(
                "src.api.specialties.application.template_cases.dao_templates.get_by",
                AsyncMock(return_value=row),
            ),
            patch(
                "src.api.specialties.application.template_cases.dao_templates.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.template_cases.dao_template_fields.replace_for_version",
                AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.template_cases.dao_template_fields.for_version",
                AsyncMock(return_value=stored_fields),
            ),
            patch(
                "src.api.specialties.application.template_cases.dao_template_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.template_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
        ):
            bad_update = UpdateSpecialtyTemplatePayload.model_validate(
                {
                    "name": "GEN-CROSS-PROFILE",
                    "specialty": "pediatrics",
                    "fields": [FIELD],
                }
            )
            rejected = await apply_specialty_operation(
                SimpleNamespace(),
                ctx,
                "UpdateSpecialtyTemplate",
                template_id,
                1,
                bad_update,
                uuid7(),
            )
            self.assertEqual(rejected, Err(AccountRuleError("VALIDATION_ERROR")))

            good_update = UpdateSpecialtyTemplatePayload.model_validate(
                {
                    "name": "GEN-UPDATED",
                    "specialty": "general",
                    "fields": [
                        {
                            "fieldKey": "motivo",
                            "label": "Motivo v2",
                            "fieldKind": "text",
                            "displayOrder": 1,
                        }
                    ],
                }
            )
            res = await apply_specialty_operation(
                SimpleNamespace(),
                ctx,
                "UpdateSpecialtyTemplate",
                template_id,
                1,
                good_update,
                uuid7(),
            )
            self.assertIsInstance(res, Ok)
            assert isinstance(res, Ok)
            assert isinstance(res.value.state, SpecialtyTemplateResponse)
            self.assertEqual(res.value.state.specialty, "general")
            self.assertEqual(res.value.state.version, 2)

    async def test_capture_specialty_record_for_general_template(self):
        ctx = _ctx(modules=[])
        now = datetime(2026, 12, 27, 19, 40, tzinfo=UTC)
        template_id = uuid7()
        record_id = uuid7()
        patient_id = uuid7()
        template_row = SpecialtyTemplate(
            id=template_id,
            account_id=ctx.account.id,
            name="GEN-TEMPLATE",
            specialty="general",
            template_status="active",
            change_note=None,
            created_by_user_id=ctx.actor.user_id,
            updated_by_user_id=ctx.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        template_fields = [
            SpecialtyTemplateFieldRow(
                id=uuid7(),
                account_id=ctx.account.id,
                template_id=template_id,
                template_version=1,
                field_key="motivo",
                label="Motivo",
                field_kind="text",
                required=True,
                options=None,
                display_order=1,
            )
        ]
        stored_values: list[SpecialtyRecordValueRow] = []

        async def _replace_values(_db, _account_id, _rid, _ver, rows):
            stored_values.clear()
            stored_values.extend(rows)

        payload = CaptureSpecialtyRecordPayload.model_validate(
            {
                "patientId": str(patient_id),
                "templateId": str(template_id),
                "values": [{"fieldKey": "motivo", "valueText": "Control general"}],
            }
        )

        with (
            patch(
                "src.api.specialties.application.template_cases.dao_specialty_records.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.specialties.application.template_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.specialties.application.template_cases.valid_encounter_for_record",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.api.specialties.application.template_cases.dao_templates.get_by",
                AsyncMock(return_value=template_row),
            ),
            patch(
                "src.api.specialties.application.template_cases.dao_template_fields.for_version",
                AsyncMock(return_value=template_fields),
            ),
            patch(
                "src.api.specialties.application.template_cases.dao_specialty_records.add",
                AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.template_cases.dao_specialty_record_values.replace_for_version",
                AsyncMock(side_effect=_replace_values),
            ),
            patch(
                "src.api.specialties.application.template_cases.dao_specialty_record_values.for_record_version",
                AsyncMock(side_effect=lambda *_args: list(stored_values)),
            ),
            patch(
                "src.api.specialties.application.template_cases.dao_specialty_record_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.template_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.specialties.application.template_cases.project_stage3_entry",
                AsyncMock(),
            ) as project_timeline,
        ):
            res = await apply_specialty_operation(
                SimpleNamespace(),
                ctx,
                "CaptureSpecialtyRecord",
                record_id,
                0,
                payload,
                uuid7(),
            )
            self.assertIsInstance(res, Ok)
            assert isinstance(res, Ok)
            effect = res.value
            assert isinstance(effect.state, SpecialtyRecordResponse)
            self.assertEqual(effect.changes[0].entity_type, "specialty_record")
            self.assertEqual(effect.changes[0].audience, "clinical_specialty_templates")
            self.assertEqual(effect.state.values[0].value_text, "Control general")
            project_timeline.assert_awaited_once()
            self.assertEqual(
                project_timeline.call_args.kwargs["source_section"],
                "specialty_templates",
            )

    async def test_existing_dentistry_and_pediatrics_templates_stay_enabled_with_modules(
        self,
    ):
        now = datetime(2026, 12, 27, 19, 45, tzinfo=UTC)
        for specialty in ("dentistry", "pediatrics"):
            ctx = _ctx(modules=[specialty])
            template_id = uuid7()
            payload = CreateSpecialtyTemplatePayload.model_validate(
                {
                    "name": f"MOD-{specialty}",
                    "specialty": specialty,
                    "fields": [FIELD],
                }
            )
            stored_fields = []

            async def _replace_fields(
                _db, _account_id, _tid, _ver, rows, _stored=stored_fields
            ):
                _stored.clear()
                _stored.extend(rows)

            with (
                patch(
                    "src.api.specialties.application.template_cases.dao_templates.get_by",
                    AsyncMock(return_value=Empty),
                ),
                patch(
                    "src.api.specialties.application.template_cases.dao_templates.add",
                    AsyncMock(),
                ),
                patch(
                    "src.api.specialties.application.template_cases.dao_template_fields.replace_for_version",
                    AsyncMock(side_effect=_replace_fields),
                ),
                patch(
                    "src.api.specialties.application.template_cases.dao_template_fields.for_version",
                    AsyncMock(
                        side_effect=lambda *_args, _stored=stored_fields: list(_stored)
                    ),
                ),
                patch(
                    "src.api.specialties.application.template_cases.dao_template_histories.add",
                    AsyncMock(),
                ),
                patch(
                    "src.api.specialties.application.template_cases.clinical_server_time",
                    AsyncMock(return_value=now),
                ),
            ):
                res = await apply_specialty_operation(
                    SimpleNamespace(),
                    ctx,
                    "CreateSpecialtyTemplate",
                    template_id,
                    0,
                    payload,
                    uuid7(),
                )
                self.assertIsInstance(res, Ok)
                assert isinstance(res, Ok)
                assert isinstance(res.value.state, SpecialtyTemplateResponse)
                self.assertEqual(res.value.state.specialty, specialty)

    def test_update_specialty_template_rejects_null_name(self):
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            UpdateSpecialtyTemplatePayload.model_validate(
                {"name": None, "fields": [FIELD]}
            )


if __name__ == "__main__":
    unittest.main()
