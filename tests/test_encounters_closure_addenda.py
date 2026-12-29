import os
import unittest
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    "postgresql+asyncpg://fixture:fictional@127.0.0.1:1/fixture",
)
os.environ.setdefault(
    "API_SYNC_SIGNING_KEY",
    "fixture-local-dev-sync-signing-key-only-2026",
)

from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from src.api.accounts.domain.accounts import (
    AccountContext,
    AccountResponse,
    BillingPermissions,
    ClinicalDocumentPermissions,
    ClinicalPermissions,
    InventoryPermissions,
    ProfessionalResponse,
)
from src.api.accounts.domain.errors import (
    AccountNotFound,
    AccountObjectNotFound,
    AccountRuleError,
)
from src.api.accounts.domain.policies import projection_allowed, projection_audiences
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.clinical_records.application import general_exam_cases
from src.api.clinical_records.application.access_cases import clinical_result_section
from src.api.clinical_records.domain.general_exam import (
    CaptureGeneralPhysicalExamPayload,
    GeneralPhysicalExamResponse,
    InvalidateGeneralPhysicalExamPayload,
    UpdateGeneralPhysicalExamPayload,
)
from src.api.encounters.application import (
    addenda_cases,
    diagnoses_cases,
    encounters_cases,
)
from src.api.encounters.domain.addenda import (
    AddPatientEncounterAddendumPayload,
    ClinicalEncounterAddendumResponse,
)
from src.api.encounters.domain.diagnoses import (
    AddEncounterDiagnosisPayload,
    EncounterDiagnosisResponse,
    InvalidateEncounterDiagnosisPayload,
    UpdateEncounterDiagnosisPayload,
)
from src.api.encounters.domain.encounters import (
    ClosePatientEncounterPayload,
    InvalidatePatientEncounterPayload,
    PatientEncounterHistoryResponse,
    PatientEncounterResponse,
    UpdatePatientEncounterPayload,
)
from src.api.sync.application.operations_cases import (
    _assert_receipt_confidentiality_access,
)
from src.api.sync.application.snapshot_cases import _snapshot_item_audience
from src.api.sync.domain.downloads import PROJECTION_SCHEMAS, SyncItem
from src.application import app
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import PageQuery
from src.core.utils.utils import Empty


def _context(
    *,
    owner: bool = True,
    encounters_level: str = "read_write",
    modules: list[str] | None = None,
) -> AccountContext:
    now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
    user_id = uuid7()
    account_id = uuid7()
    return AccountContext(
        actor=AuthenticatedActor(
            user_id=user_id,
            device_id=uuid7(),
            token_id=uuid7(),
        ),
        account=AccountResponse(
            id=account_id,
            kind="independent",
            owner_user_id=user_id if owner else uuid7(),
            display_name="Consulta General",
            time_zone="America/Caracas",
            location_name="Sede",
            location_address="Av. 1",
            location_country="VE",
            location_state="Miranda",
            location_city="Caracas",
            status="active",
            no_show_grace_minutes=15,
            reminders_enabled=True,
            reminder_include_appointment_link=True,
            enabled_specialty_modules=modules or [],
            created_at=now,
            updated_at=now,
            version=1,
        ),
        device_status="active",
        owner=owner,
        clinical_permissions=ClinicalPermissions(encounters=encounters_level),
        billing_permissions=BillingPermissions(),
        clinical_document_permissions=ClinicalDocumentPermissions(),
        inventory_permissions=InventoryPermissions(),
    )


def _encounter_row(
    context: AccountContext,
    *,
    patient_id=None,
    encounter_id=None,
    record_status: str = "valid",
    clinical_lock_status: str = "open",
    closed_at: datetime | None = None,
    closed_by_user_id=None,
    is_confidential: bool = False,
    version: int = 1,
) -> SimpleNamespace:
    now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
    return SimpleNamespace(
        id=encounter_id or uuid7(),
        account_id=context.account.id,
        patient_id=patient_id or uuid7(),
        appointment_id=None,
        attending_professional_id=uuid7(),
        assistant_user_id=None,
        occurred_at=now - timedelta(hours=1),
        ended_at=None,
        captured_at_local=None,
        reason="Control general",
        reason_source_type="patient",
        history_present_illness=None,
        findings=None,
        assessment=None,
        indications=None,
        encounter_kind="general",
        informant_contact_id=None,
        ice_ideas=None,
        ice_concerns=None,
        ice_expectations=None,
        why_now_note=None,
        socrates_summary=None,
        is_adolescent_confidential=is_confidential,
        record_status=record_status,
        correction_reason=None,
        clinical_lock_status=clinical_lock_status,
        closed_at=closed_at,
        closed_by_user_id=closed_by_user_id,
        created_by_user_id=context.actor.user_id,
        updated_by_user_id=context.actor.user_id,
        date_added=now - timedelta(hours=1),
        date_updated=now - timedelta(hours=1),
        version=version,
    )


def _professional(context: AccountContext) -> ProfessionalResponse:
    now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
    return ProfessionalResponse(
        id=uuid7(),
        user_id=context.actor.user_id,
        public_name="Dr. Titular",
        status="active",
        created_at=now,
        updated_at=now,
        version=1,
    )


class EncounterClosureAndAddendaTests(unittest.IsolatedAsyncioTestCase):
    async def test_legacy_encounter_json_defaults_lock_status_open(self) -> None:
        now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
        legacy = {
            "encounterId": str(uuid7()),
            "patientId": str(uuid7()),
            "appointmentId": None,
            "attendingProfessionalId": str(uuid7()),
            "assistantUserId": None,
            "occurredAt": now.isoformat().replace("+00:00", "Z"),
            "endedAt": None,
            "capturedAtLocal": None,
            "reason": "Motivo legado",
            "reasonSourceType": "patient",
            "historyPresentIllness": None,
            "findings": None,
            "assessment": None,
            "indications": None,
            "recordStatus": "valid",
            "correctionReason": None,
            "createdAt": now.isoformat().replace("+00:00", "Z"),
            "updatedAt": now.isoformat().replace("+00:00", "Z"),
            "version": 1,
        }
        parsed = PatientEncounterResponse.model_validate(legacy)
        self.assertEqual(parsed.clinical_lock_status, "open")
        self.assertIsNone(parsed.closed_at)
        self.assertIsNone(parsed.closed_by_user_id)

        history_payload = {
            k: v for k, v in legacy.items() if k not in ("createdAt", "updatedAt")
        }
        history = PatientEncounterHistoryResponse.model_validate(
            {
                **history_payload,
                "action": "closed",
                "actorUserId": str(uuid7()),
                "operationId": str(uuid7()),
                "changedAt": now.isoformat().replace("+00:00", "Z"),
            }
        )
        self.assertEqual(history.action, "closed")
        self.assertEqual(history.clinical_lock_status, "open")

    async def test_close_encounter_requires_active_owner_professional(self) -> None:
        now = datetime(2026, 12, 28, 12, 30, tzinfo=UTC)
        owner = _context(owner=True)
        assistant = _context(owner=False)
        row = _encounter_row(owner)
        prof = _professional(owner)

        # Assistant rejected before version check (zero oracle).
        with patch.object(
            encounters_cases.dao_encounters, "get_by", new=AsyncMock(return_value=row)
        ):
            res_assistant = await encounters_cases.apply_encounter_operation(
                SimpleNamespace(),
                assistant,
                "ClosePatientEncounter",
                row.id,
                999,
                ClosePatientEncounterPayload(),
                uuid7(),
                None,
            )
        self.assertIsInstance(res_assistant, Err)
        assert isinstance(res_assistant, Err)
        self.assertIsInstance(res_assistant.error, AccessDenied)

        # Owner without active professional profile rejected before version oracle.
        with (
            patch.object(
                encounters_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=row),
            ),
            patch.object(
                encounters_cases,
                "own_professional",
                new=AsyncMock(return_value=Err(AccountRuleError("NOT_FOUND"))),
            ),
        ):
            res_no_prof = await encounters_cases.apply_encounter_operation(
                SimpleNamespace(),
                owner,
                "ClosePatientEncounter",
                row.id,
                999,
                ClosePatientEncounterPayload(),
                uuid7(),
                None,
            )
        self.assertIsInstance(res_no_prof, Err)
        assert isinstance(res_no_prof, Err)
        self.assertIsInstance(res_no_prof.error, AccessDenied)

        # Active owner professional closes encounter and writes 'closed' history.
        record_history = AsyncMock()
        project_encounter = AsyncMock()
        with (
            patch.object(
                encounters_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=row),
            ),
            patch.object(encounters_cases.dao_encounters, "flush", new=AsyncMock()),
            patch.object(
                encounters_cases,
                "clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch.object(
                encounters_cases,
                "own_professional",
                new=AsyncMock(return_value=Ok(prof)),
            ),
            patch.object(
                encounters_cases,
                "account_professional",
                new=AsyncMock(return_value=Ok(prof)),
            ),
            patch.object(encounters_cases, "record_history", new=record_history),
            patch.object(encounters_cases, "project_encounter", new=project_encounter),
            patch.object(
                encounters_cases.dao_encounter_diagnoses,
                "list_for_encounter",
                new=AsyncMock(return_value=[]),
            ),
        ):
            res = await encounters_cases.apply_encounter_operation(
                SimpleNamespace(),
                owner,
                "ClosePatientEncounter",
                row.id,
                1,
                ClosePatientEncounterPayload(),
                uuid7(),
                None,
            )
        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        state = res.value.state
        assert isinstance(state, PatientEncounterResponse)
        self.assertEqual(state.clinical_lock_status, "closed")
        self.assertEqual(state.closed_at, now)
        self.assertEqual(state.closed_by_user_id, owner.actor.user_id)
        self.assertEqual(state.version, 2)
        assert record_history.await_args is not None
        self.assertEqual(record_history.await_args.args[3], "closed")
        project_encounter.assert_awaited_once()

    async def test_closed_encounter_rejects_update_and_double_close(self) -> None:
        now = datetime(2026, 12, 28, 12, 30, tzinfo=UTC)
        owner = _context(owner=True)
        prof = _professional(owner)
        row = _encounter_row(
            owner,
            clinical_lock_status="closed",
            closed_at=now - timedelta(minutes=10),
            closed_by_user_id=owner.actor.user_id,
            version=2,
        )

        with (
            patch.object(
                encounters_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=row),
            ),
            patch.object(
                encounters_cases,
                "clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
        ):
            res_update = await encounters_cases.apply_encounter_operation(
                SimpleNamespace(),
                owner,
                "UpdatePatientEncounter",
                row.id,
                2,
                UpdatePatientEncounterPayload(findings="Intento tardío"),
                uuid7(),
                None,
            )
        self.assertIsInstance(res_update, Err)
        assert isinstance(res_update, Err)
        self.assertIsInstance(res_update.error, AccountRuleError)
        assert isinstance(res_update.error, AccountRuleError)
        self.assertEqual(res_update.error.code, "ENCOUNTER_CLOSED")

        with (
            patch.object(
                encounters_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=row),
            ),
            patch.object(
                encounters_cases,
                "clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch.object(
                encounters_cases,
                "own_professional",
                new=AsyncMock(return_value=Ok(prof)),
            ),
            patch.object(
                encounters_cases,
                "account_professional",
                new=AsyncMock(return_value=Ok(prof)),
            ),
        ):
            res_close = await encounters_cases.apply_encounter_operation(
                SimpleNamespace(),
                owner,
                "ClosePatientEncounter",
                row.id,
                2,
                ClosePatientEncounterPayload(),
                uuid7(),
                None,
            )
        self.assertIsInstance(res_close, Err)
        assert isinstance(res_close, Err)
        self.assertIsInstance(res_close.error, AccountRuleError)
        assert isinstance(res_close.error, AccountRuleError)
        self.assertEqual(res_close.error.code, "ENCOUNTER_CLOSED")

    async def test_invalidate_closed_encounter_requires_owner_and_reason(self) -> None:
        now = datetime(2026, 12, 28, 12, 30, tzinfo=UTC)
        owner = _context(owner=True)
        assistant = _context(owner=False)
        closed_at = now - timedelta(minutes=10)
        row = _encounter_row(
            owner,
            clinical_lock_status="closed",
            closed_at=closed_at,
            closed_by_user_id=owner.actor.user_id,
            version=2,
        )

        # Assistant cannot invalidate closed encounter (even with stale version).
        with patch.object(
            encounters_cases.dao_encounters, "get_by", new=AsyncMock(return_value=row)
        ):
            res_assistant = await encounters_cases.apply_encounter_operation(
                SimpleNamespace(),
                assistant,
                "InvalidatePatientEncounter",
                row.id,
                99,
                InvalidatePatientEncounterPayload(correction_reason="Error"),
                uuid7(),
                None,
            )
        self.assertIsInstance(res_assistant, Err)
        assert isinstance(res_assistant, Err)
        self.assertIsInstance(res_assistant.error, AccessDenied)

        # Owner without correction_reason rejected.
        with (
            patch.object(
                encounters_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=row),
            ),
            patch.object(
                encounters_cases,
                "clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
        ):
            res_missing_reason = await encounters_cases.apply_encounter_operation(
                SimpleNamespace(),
                owner,
                "InvalidatePatientEncounter",
                row.id,
                2,
                InvalidatePatientEncounterPayload(correction_reason=None),
                uuid7(),
                None,
            )
        self.assertIsInstance(res_missing_reason, Err)
        assert isinstance(res_missing_reason, Err)
        self.assertIsInstance(res_missing_reason.error, AccountRuleError)
        assert isinstance(res_missing_reason.error, AccountRuleError)
        self.assertEqual(res_missing_reason.error.code, "VALIDATION_ERROR")

        # Owner with correction_reason succeeds and preserves closure metadata.
        with (
            patch.object(
                encounters_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=row),
            ),
            patch.object(encounters_cases.dao_encounters, "flush", new=AsyncMock()),
            patch.object(
                encounters_cases,
                "clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch.object(encounters_cases, "record_history", new=AsyncMock()),
            patch.object(encounters_cases, "project_encounter", new=AsyncMock()),
            patch.object(
                encounters_cases.dao_encounter_diagnoses,
                "list_for_encounter",
                new=AsyncMock(return_value=[]),
            ),
            patch.object(
                encounters_cases.dao_encounter_addenda,
                "list_for_encounter",
                new=AsyncMock(return_value=[]),
            ),
        ):
            res_ok = await encounters_cases.apply_encounter_operation(
                SimpleNamespace(),
                owner,
                "InvalidatePatientEncounter",
                row.id,
                2,
                InvalidatePatientEncounterPayload(
                    correction_reason="Paciente equivocado"
                ),
                uuid7(),
                None,
            )
        self.assertIsInstance(res_ok, Ok)
        assert isinstance(res_ok, Ok)
        assert isinstance(res_ok.value.state, PatientEncounterResponse)
        self.assertEqual(res_ok.value.state.record_status, "entered-in-error")
        self.assertEqual(res_ok.value.state.clinical_lock_status, "closed")
        self.assertEqual(res_ok.value.state.closed_at, closed_at)
        self.assertEqual(res_ok.value.state.correction_reason, "Paciente equivocado")

    async def test_addendum_rules_confidentiality_and_sync_audiences(self) -> None:
        now = datetime(2026, 12, 28, 13, 0, tzinfo=UTC)
        owner = _context(owner=True, modules=["pediatrics", "adolescent_medicine"])
        assistant = _context(owner=False)
        patient_id = uuid7()

        open_enc = _encounter_row(
            owner, patient_id=patient_id, clinical_lock_status="open"
        )
        void_enc = _encounter_row(
            owner,
            patient_id=patient_id,
            record_status="entered-in-error",
            clinical_lock_status="closed",
            closed_at=now - timedelta(minutes=5),
            closed_by_user_id=owner.actor.user_id,
        )
        closed_enc = _encounter_row(
            owner,
            patient_id=patient_id,
            clinical_lock_status="closed",
            closed_at=now - timedelta(minutes=5),
            closed_by_user_id=owner.actor.user_id,
            is_confidential=True,
        )

        # Rejected on open encounter and entered-in-error encounter.
        for target_enc in (open_enc, void_enc):
            with (
                patch.object(
                    addenda_cases.dao_encounter_addenda,
                    "get_by",
                    new=AsyncMock(return_value=Empty),
                ),
                patch.object(
                    addenda_cases,
                    "lock_clinical_patient",
                    new=AsyncMock(return_value=object()),
                ),
                patch.object(
                    addenda_cases.dao_encounters,
                    "get_by",
                    new=AsyncMock(return_value=target_enc),
                ),
            ):
                res = await addenda_cases.apply_encounter_addendum_operation(
                    SimpleNamespace(),
                    owner,
                    "AddPatientEncounterAddendum",
                    uuid7(),
                    0,
                    AddPatientEncounterAddendumPayload(
                        patient_id=patient_id,
                        encounter_id=target_enc.id,
                        body="Nota posterior",
                    ),
                    uuid7(),
                    None,
                )
            self.assertIsInstance(res, Err)
            assert isinstance(res, Err)
            self.assertIsInstance(res.error, AccountRuleError)
            assert isinstance(res.error, AccountRuleError)
            self.assertEqual(res.error.code, "INVALID_STATE_TRANSITION")

        # Assistant blocked on confidential closed encounter.
        with (
            patch.object(
                addenda_cases.dao_encounter_addenda,
                "get_by",
                new=AsyncMock(return_value=Empty),
            ),
            patch.object(
                addenda_cases,
                "lock_clinical_patient",
                new=AsyncMock(return_value=object()),
            ),
            patch.object(
                addenda_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=closed_enc),
            ),
        ):
            res_conf_asst = await addenda_cases.apply_encounter_addendum_operation(
                SimpleNamespace(),
                assistant,
                "AddPatientEncounterAddendum",
                uuid7(),
                0,
                AddPatientEncounterAddendumPayload(
                    patient_id=patient_id,
                    encounter_id=closed_enc.id,
                    body="Intento asistente",
                ),
                uuid7(),
                None,
            )
        self.assertIsInstance(res_conf_asst, Err)
        assert isinstance(res_conf_asst, Err)
        self.assertIsInstance(res_conf_asst.error, AccessDenied)

        # Owner succeeds on closed confidential encounter; inherits confidentiality and audience 'owner'.
        add_mock = AsyncMock()
        timeline_mock = AsyncMock()
        addendum_id = uuid7()
        with (
            patch.object(
                addenda_cases.dao_encounter_addenda,
                "get_by",
                new=AsyncMock(return_value=Empty),
            ),
            patch.object(addenda_cases.dao_encounter_addenda, "add", new=add_mock),
            patch.object(
                addenda_cases,
                "lock_clinical_patient",
                new=AsyncMock(return_value=object()),
            ),
            patch.object(
                addenda_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=closed_enc),
            ),
            patch.object(
                addenda_cases, "clinical_server_time", new=AsyncMock(return_value=now)
            ),
            patch.object(
                addenda_cases, "project_encounter_addendum", new=timeline_mock
            ),
        ):
            res_ok = await addenda_cases.apply_encounter_addendum_operation(
                SimpleNamespace(),
                owner,
                "AddPatientEncounterAddendum",
                addendum_id,
                0,
                AddPatientEncounterAddendumPayload(
                    patient_id=patient_id,
                    encounter_id=closed_enc.id,
                    body="Resultado tardío de laboratorio revisado.",
                ),
                uuid7(),
                None,
            )
        self.assertIsInstance(res_ok, Ok)
        assert isinstance(res_ok, Ok)
        state = res_ok.value.state
        assert isinstance(state, ClinicalEncounterAddendumResponse)
        self.assertTrue(state.is_adolescent_confidential)
        self.assertEqual(res_ok.value.changes[0].audience, "owner")
        self.assertEqual(
            res_ok.value.changes[0].entity_type, "clinical_encounter_addendum"
        )
        timeline_mock.assert_awaited_once()

        # PROJECTION_SCHEMAS, projection_audiences & snapshot audience checks.
        self.assertIs(
            PROJECTION_SCHEMAS["clinical_encounter_addendum"],
            ClinicalEncounterAddendumResponse,
        )
        self.assertEqual(
            projection_audiences()["clinical_encounter_addendum"],
            ("clinical_encounters", "owner"),
        )
        sync_item = SyncItem(
            entity_type="clinical_encounter_addendum",
            entity_key=addendum_id,
            entity_version=1,
            state=state,
        )
        self.assertEqual(_snapshot_item_audience(sync_item), "owner")
        self.assertFalse(
            projection_allowed(
                "clinical_encounter_addendum",
                "owner",
                owner=False,
                sections=["encounters"],
            )
        )
        self.assertTrue(
            projection_allowed(
                "clinical_encounter_addendum",
                "owner",
                owner=True,
                sections=["encounters"],
            )
        )

    async def test_closed_encounter_allows_late_report_and_document_links(self) -> None:
        owner = _context(owner=True)
        patient_id = uuid7()
        row = _encounter_row(
            owner,
            patient_id=patient_id,
            record_status="valid",
            clinical_lock_status="closed",
            closed_at=datetime(2026, 12, 28, 12, 30, tzinfo=UTC),
            closed_by_user_id=owner.actor.user_id,
        )
        with patch.object(
            encounters_cases.dao_encounters, "get_by", new=AsyncMock(return_value=row)
        ):
            self.assertTrue(
                await encounters_cases.encounter_for_record(
                    SimpleNamespace(), owner.account.id, patient_id, row.id
                )
            )
            self.assertTrue(
                await encounters_cases.valid_encounter_for_record(
                    SimpleNamespace(), owner.account.id, patient_id, row.id
                )
            )

    async def test_d58_escalation_blocks_non_confidential_addenda(self) -> None:
        now = datetime(2026, 12, 28, 12, 30, tzinfo=UTC)
        owner = _context(owner=True, modules=["pediatrics", "adolescent_medicine"])
        row = _encounter_row(owner, clinical_lock_status="open", is_confidential=False)
        with (
            patch.object(
                encounters_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=row),
            ),
            patch.object(
                encounters_cases,
                "clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch.object(
                encounters_cases.dao_encounters,
                "linked_non_confidential_child_types",
                new=AsyncMock(return_value=["clinical_encounter_addenda"]),
            ),
        ):
            res = await encounters_cases.apply_encounter_operation(
                SimpleNamespace(),
                owner,
                "UpdatePatientEncounter",
                row.id,
                1,
                UpdatePatientEncounterPayload(is_adolescent_confidential=True),
                uuid7(),
                None,
            )
        self.assertIsInstance(res, Err)
        assert isinstance(res, Err)
        self.assertIsInstance(res.error, AccountRuleError)
        assert isinstance(res.error, AccountRuleError)
        self.assertEqual(res.error.code, "INVALID_STATE_TRANSITION")
        self.assertIn(
            ("linkedChildren", "clinical_encounter_addenda"), res.error.details
        )

    def test_close_payload_forbids_extra_fields(self) -> None:
        with self.assertRaises(ValidationError):
            ClosePatientEncounterPayload.model_validate({"unexpected": True})

    def test_close_encounter_receipt_records_encounters_section(self) -> None:
        self.assertEqual(
            clinical_result_section(
                "ClosePatientEncounter", ClosePatientEncounterPayload()
            ),
            "encounters",
        )

    async def test_invalidate_closed_encounter_removes_addenda_from_sync_and_timeline(
        self,
    ) -> None:
        now = datetime(2026, 12, 28, 13, 0, tzinfo=UTC)
        owner = _context(owner=True)
        row = _encounter_row(
            owner,
            clinical_lock_status="closed",
            closed_at=now - timedelta(minutes=10),
            closed_by_user_id=owner.actor.user_id,
            version=2,
        )
        addendum = SimpleNamespace(
            id=uuid7(),
            patient_id=row.patient_id,
            encounter_id=row.id,
            date_added=now - timedelta(minutes=5),
            version=1,
            is_adolescent_confidential=False,
        )
        timeline_mock = AsyncMock()
        with (
            patch.object(
                encounters_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=row),
            ),
            patch.object(encounters_cases.dao_encounters, "flush", new=AsyncMock()),
            patch.object(
                encounters_cases,
                "clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch.object(encounters_cases, "record_history", new=AsyncMock()),
            patch.object(encounters_cases, "project_encounter", new=AsyncMock()),
            patch.object(
                encounters_cases.dao_encounter_addenda,
                "list_for_encounter",
                new=AsyncMock(return_value=[addendum]),
            ),
            patch.object(encounters_cases, "project_stage3_entry", new=timeline_mock),
        ):
            res = await encounters_cases.apply_encounter_operation(
                SimpleNamespace(),
                owner,
                "InvalidatePatientEncounter",
                row.id,
                2,
                InvalidatePatientEncounterPayload(correction_reason="Error de ficha"),
                uuid7(),
                None,
            )
        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        timeline_mock.assert_awaited_once()
        assert timeline_mock.await_args is not None
        self.assertEqual(
            timeline_mock.await_args.kwargs["entry_type"],
            "clinical_encounter_addendum",
        )
        assert timeline_mock.await_args is not None
        self.assertEqual(
            timeline_mock.await_args.kwargs["record_status"], "entered-in-error"
        )
        removals = [
            c
            for c in res.value.changes
            if c.entity_type == "clinical_encounter_addendum"
            and c.change_kind == "remove"
        ]
        self.assertEqual(len(removals), 1)
        self.assertEqual(removals[0].entity_key, str(addendum.id))
        self.assertIsNone(removals[0].state)
        self.assertEqual(removals[0].audience, "clinical_encounters")

    async def test_receipt_confidentiality_blocks_assistant_for_addendum(self) -> None:
        owner = _context(owner=True)
        assistant = _context(owner=False)
        addendum_id = uuid7()
        receipt = SimpleNamespace(
            result_json={},
            entity_type="clinical_encounter_addendum",
            entity_key=str(addendum_id),
        )
        with patch.object(
            addenda_cases,
            "is_encounter_addendum_confidential",
            new=AsyncMock(return_value=True),
        ):
            self.assertFalse(
                await _assert_receipt_confidentiality_access(
                    SimpleNamespace(), assistant, receipt
                )
            )
            self.assertTrue(
                await _assert_receipt_confidentiality_access(
                    SimpleNamespace(), owner, receipt
                )
            )

    async def test_closed_encounter_locks_diagnoses_and_general_exams(self) -> None:
        now = datetime(2026, 12, 28, 13, 0, tzinfo=UTC)
        owner = _context(owner=True, modules=[])
        patient_id = uuid7()
        closed_enc = _encounter_row(
            owner,
            patient_id=patient_id,
            clinical_lock_status="closed",
            closed_at=now - timedelta(minutes=10),
            closed_by_user_id=owner.actor.user_id,
            version=2,
        )
        diag_row = SimpleNamespace(
            id=uuid7(),
            account_id=owner.account.id,
            patient_id=patient_id,
            encounter_id=closed_enc.id,
            is_adolescent_confidential=False,
            record_status="valid",
            version=1,
        )
        with (
            patch.object(
                diagnoses_cases.dao_encounter_diagnoses,
                "get_by",
                new=AsyncMock(return_value=Empty),
            ),
            patch.object(
                diagnoses_cases,
                "lock_clinical_patient",
                new=AsyncMock(return_value=object()),
            ),
            patch.object(
                diagnoses_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=closed_enc),
            ),
        ):
            r_add = await diagnoses_cases.apply_encounter_diagnosis_operation(
                SimpleNamespace(),
                owner,
                "AddEncounterDiagnosis",
                uuid7(),
                0,
                AddEncounterDiagnosisPayload(
                    patient_id=patient_id,
                    encounter_id=closed_enc.id,
                    label="HTA",
                    diagnosis_role="primary",
                ),
                uuid7(),
            )
        self.assertIsInstance(r_add, Err)
        assert isinstance(r_add, Err)
        assert isinstance(r_add.error, AccountRuleError)
        self.assertEqual(r_add.error.code, "ENCOUNTER_CLOSED")

        for action, payload in (
            ("UpdateEncounterDiagnosis", UpdateEncounterDiagnosisPayload(label="X")),
            (
                "InvalidateEncounterDiagnosis",
                InvalidateEncounterDiagnosisPayload(correction_reason="Error"),
            ),
        ):
            with (
                patch.object(
                    diagnoses_cases.dao_encounter_diagnoses,
                    "get_by",
                    new=AsyncMock(return_value=diag_row),
                ),
                patch.object(
                    diagnoses_cases.dao_encounters,
                    "get_by",
                    new=AsyncMock(return_value=closed_enc),
                ),
            ):
                r_mut = await diagnoses_cases.apply_encounter_diagnosis_operation(
                    SimpleNamespace(),
                    owner,
                    action,
                    diag_row.id,
                    1,
                    payload,
                    uuid7(),
                )
            self.assertIsInstance(r_mut, Err)
            assert isinstance(r_mut, Err)
            assert isinstance(r_mut.error, AccountRuleError)
            self.assertEqual(r_mut.error.code, "ENCOUNTER_CLOSED")

        exam_row = SimpleNamespace(
            id=uuid7(),
            account_id=owner.account.id,
            patient_id=patient_id,
            encounter_id=closed_enc.id,
            record_status="valid",
            version=1,
        )
        with (
            patch.object(
                general_exam_cases.dao_general_physical_exams,
                "get_by",
                new=AsyncMock(return_value=Empty),
            ),
            patch.object(
                general_exam_cases,
                "lock_clinical_patient",
                new=AsyncMock(return_value=object()),
            ),
            patch.object(
                general_exam_cases,
                "valid_encounter_for_record",
                new=AsyncMock(return_value=True),
            ),
            patch.object(
                general_exam_cases,
                "is_encounter_closed",
                new=AsyncMock(return_value=True),
            ),
        ):
            r_cap = await general_exam_cases.apply_general_physical_exam_operation(
                SimpleNamespace(),
                owner,
                "CaptureGeneralPhysicalExam",
                uuid7(),
                0,
                CaptureGeneralPhysicalExamPayload(
                    patient_id=patient_id,
                    encounter_id=closed_enc.id,
                    examined_at=now - timedelta(minutes=2),
                ),
                uuid7(),
            )
        self.assertIsInstance(r_cap, Err)
        assert isinstance(r_cap, Err)
        assert isinstance(r_cap.error, AccountRuleError)
        self.assertEqual(r_cap.error.code, "ENCOUNTER_CLOSED")

        for action, payload in (
            (
                "UpdateGeneralPhysicalExam",
                UpdateGeneralPhysicalExamPayload(summary_notes="Cambio"),
            ),
            (
                "InvalidateGeneralPhysicalExam",
                InvalidateGeneralPhysicalExamPayload(correction_reason="Error"),
            ),
        ):
            with (
                patch.object(
                    general_exam_cases.dao_general_physical_exams,
                    "get_by",
                    new=AsyncMock(return_value=exam_row),
                ),
                patch.object(
                    general_exam_cases,
                    "is_encounter_closed",
                    new=AsyncMock(return_value=True),
                ),
            ):
                r_exam = await general_exam_cases.apply_general_physical_exam_operation(
                    SimpleNamespace(),
                    owner,
                    action,
                    exam_row.id,
                    1,
                    payload,
                    uuid7(),
                )
            self.assertIsInstance(r_exam, Err)
            assert isinstance(r_exam, Err)
            assert isinstance(r_exam.error, AccountRuleError)
            self.assertEqual(r_exam.error.code, "ENCOUNTER_CLOSED")

    async def test_encounter_addenda_http_routes(self) -> None:
        now = datetime(2026, 12, 28, 13, 0, tzinfo=UTC)
        account_id = uuid7()
        patient_id = uuid7()
        addendum_id = uuid7()
        sample = ClinicalEncounterAddendumResponse(
            addendum_id=addendum_id,
            patient_id=patient_id,
            encounter_id=uuid7(),
            body="Control posterior",
            author_user_id=uuid7(),
            created_at=now,
            version=1,
        )

        async def _override_db():
            yield object()

        app.dependency_overrides[get_db] = _override_db
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                base = (
                    f"/v1/accounts/{account_id}/patients/{patient_id}/encounter-addenda"
                )
                for err, expected in (
                    (InvalidCredential(), 401),
                    (AccessDenied(), 403),
                    (AccountNotFound(account_id), 404),
                ):
                    with patch(
                        "src.api.encounters.infrastructure.encounters_api.read_encounter_addenda",
                        new=AsyncMock(return_value=Err(err)),
                    ):
                        r_list = await client.get(
                            base, headers={"Authorization": "Bearer tok"}
                        )
                        r_get = await client.get(
                            f"{base}/{addendum_id}",
                            headers={"Authorization": "Bearer tok"},
                        )
                        self.assertEqual(r_list.status_code, expected)
                        self.assertEqual(r_get.status_code, expected)

                with patch(
                    "src.api.encounters.infrastructure.encounters_api.read_encounter_addenda",
                    new=AsyncMock(return_value=Ok(sample)),
                ):
                    r_ok = await client.get(
                        f"{base}/{addendum_id}",
                        headers={"Authorization": "Bearer tok"},
                    )
                    self.assertEqual(r_ok.status_code, 200)
                    self.assertEqual(r_ok.json()["addendumId"], str(addendum_id))
                    r_422 = await client.get(
                        f"{base}/{addendum_id}?extra=1",
                        headers={"Authorization": "Bearer tok"},
                    )
                    self.assertEqual(r_422.status_code, 422)
        finally:
            app.dependency_overrides.clear()

    async def test_invalidated_closed_encounter_allows_child_invalidation_only(
        self,
    ) -> None:
        now = datetime(2026, 12, 28, 13, 0, tzinfo=UTC)
        owner = _context(owner=True, modules=[])
        patient_id = uuid7()
        inv_closed_enc = _encounter_row(
            owner,
            patient_id=patient_id,
            record_status="entered-in-error",
            clinical_lock_status="closed",
            closed_at=now - timedelta(minutes=10),
            closed_by_user_id=owner.actor.user_id,
            version=3,
        )
        diag_row = SimpleNamespace(
            id=uuid7(),
            account_id=owner.account.id,
            patient_id=patient_id,
            encounter_id=inv_closed_enc.id,
            condition_id=None,
            icd10_code=None,
            icd10_display=None,
            label="HTA",
            diagnosis_role="primary",
            is_adolescent_confidential=False,
            record_status="valid",
            correction_reason=None,
            date_added=now - timedelta(minutes=20),
            date_updated=now - timedelta(minutes=20),
            updated_by_user_id=owner.actor.user_id,
            version=1,
        )
        with (
            patch.object(
                diagnoses_cases.dao_encounter_diagnoses,
                "get_by",
                new=AsyncMock(return_value=diag_row),
            ),
            patch.object(
                diagnoses_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=inv_closed_enc),
            ),
        ):
            r_upd = await diagnoses_cases.apply_encounter_diagnosis_operation(
                SimpleNamespace(),
                owner,
                "UpdateEncounterDiagnosis",
                diag_row.id,
                1,
                UpdateEncounterDiagnosisPayload(label="Cambio"),
                uuid7(),
            )
        self.assertIsInstance(r_upd, Err)
        assert isinstance(r_upd, Err)
        assert isinstance(r_upd.error, AccountRuleError)
        self.assertEqual(r_upd.error.code, "INVALID_STATE_TRANSITION")

        with (
            patch.object(
                diagnoses_cases.dao_encounter_diagnoses,
                "get_by",
                new=AsyncMock(return_value=diag_row),
            ),
            patch.object(
                diagnoses_cases.dao_encounter_diagnoses, "flush", new=AsyncMock()
            ),
            patch.object(
                diagnoses_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=inv_closed_enc),
            ),
            patch.object(
                diagnoses_cases, "clinical_server_time", new=AsyncMock(return_value=now)
            ),
            patch.object(diagnoses_cases, "record_diagnosis_history", new=AsyncMock()),
            patch.object(
                diagnoses_cases, "project_encounter_diagnosis", new=AsyncMock()
            ),
        ):
            r_inv = await diagnoses_cases.apply_encounter_diagnosis_operation(
                SimpleNamespace(),
                owner,
                "InvalidateEncounterDiagnosis",
                diag_row.id,
                1,
                InvalidateEncounterDiagnosisPayload(correction_reason="Limpieza"),
                uuid7(),
            )
        self.assertIsInstance(r_inv, Ok)
        assert isinstance(r_inv, Ok)
        assert isinstance(r_inv.value.state, EncounterDiagnosisResponse)
        self.assertEqual(r_inv.value.state.record_status, "entered-in-error")

        exam_fields = {
            f"{sys_name}_{suffix}": ("not_examined" if suffix == "status" else None)
            for sys_name in (
                "general_appearance",
                "head_ent",
                "neck_thyroid",
                "cardiopulmonary",
                "abdomen",
                "genitourinary",
                "musculoskeletal_extremities",
                "neurological_skin",
            )
            for suffix in ("status", "note")
        }
        exam_row = SimpleNamespace(
            id=uuid7(),
            account_id=owner.account.id,
            patient_id=patient_id,
            encounter_id=inv_closed_enc.id,
            examined_at=now - timedelta(minutes=20),
            captured_at_local=None,
            summary_notes=None,
            record_status="valid",
            correction_reason=None,
            date_added=now - timedelta(minutes=20),
            date_updated=now - timedelta(minutes=20),
            updated_by_user_id=owner.actor.user_id,
            version=1,
            **exam_fields,
        )
        with (
            patch.object(
                general_exam_cases.dao_general_physical_exams,
                "get_by",
                new=AsyncMock(return_value=exam_row),
            ),
            patch.object(
                general_exam_cases,
                "is_encounter_closed",
                new=AsyncMock(return_value=False),
            ),
            patch.object(
                general_exam_cases,
                "valid_encounter_for_record",
                new=AsyncMock(return_value=False),
            ),
        ):
            r_exam_upd = await general_exam_cases.apply_general_physical_exam_operation(
                SimpleNamespace(),
                owner,
                "UpdateGeneralPhysicalExam",
                exam_row.id,
                1,
                UpdateGeneralPhysicalExamPayload(summary_notes="Cambio"),
                uuid7(),
            )
        self.assertIsInstance(r_exam_upd, Err)
        assert isinstance(r_exam_upd, Err)
        assert isinstance(r_exam_upd.error, AccountRuleError)
        self.assertEqual(r_exam_upd.error.code, "INVALID_STATE_TRANSITION")

        with (
            patch.object(
                general_exam_cases.dao_general_physical_exams,
                "get_by",
                new=AsyncMock(return_value=exam_row),
            ),
            patch.object(
                general_exam_cases.dao_general_physical_exams,
                "flush",
                new=AsyncMock(),
            ),
            patch.object(
                general_exam_cases,
                "is_encounter_closed",
                new=AsyncMock(return_value=False),
            ),
            patch.object(
                general_exam_cases,
                "clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch.object(
                general_exam_cases, "record_general_exam_history", new=AsyncMock()
            ),
            patch.object(
                general_exam_cases, "project_general_physical_exam", new=AsyncMock()
            ),
        ):
            r_exam_inv = await general_exam_cases.apply_general_physical_exam_operation(
                SimpleNamespace(),
                owner,
                "InvalidateGeneralPhysicalExam",
                exam_row.id,
                1,
                InvalidateGeneralPhysicalExamPayload(correction_reason="Limpieza"),
                uuid7(),
            )
        self.assertIsInstance(r_exam_inv, Ok)
        assert isinstance(r_exam_inv, Ok)
        assert isinstance(r_exam_inv.value.state, GeneralPhysicalExamResponse)
        self.assertEqual(r_exam_inv.value.state.record_status, "entered-in-error")

    async def test_read_single_addendum_hides_invalidated_and_protects_confidential(
        self,
    ) -> None:
        now = datetime(2026, 12, 28, 13, 0, tzinfo=UTC)
        owner = _context(owner=True)
        assistant = _context(owner=False)
        patient_id = uuid7()
        inv_enc = _encounter_row(
            owner,
            patient_id=patient_id,
            record_status="entered-in-error",
            clinical_lock_status="closed",
            closed_at=now - timedelta(minutes=5),
            closed_by_user_id=owner.actor.user_id,
        )
        add_public = SimpleNamespace(
            id=uuid7(),
            patient_id=patient_id,
            encounter_id=inv_enc.id,
            body="Adenda pública",
            author_user_id=owner.actor.user_id,
            captured_at_local=None,
            is_adolescent_confidential=False,
            date_added=now,
            version=1,
        )
        add_conf = SimpleNamespace(
            **{**add_public.__dict__, "id": uuid7(), "is_adolescent_confidential": True}
        )

        @asynccontextmanager
        async def _fake_tx(_db, **_kw):
            yield

        with (
            patch.object(addenda_cases, "transaction", _fake_tx),
            patch.object(
                addenda_cases,
                "clinical_read_scope",
                new=AsyncMock(return_value=Ok(owner)),
            ),
            patch.object(
                addenda_cases,
                "clinical_patient",
                new=AsyncMock(return_value=object()),
            ),
            patch.object(
                addenda_cases.dao_encounter_addenda,
                "get_by",
                new=AsyncMock(return_value=add_public),
            ),
            patch.object(
                addenda_cases.dao_encounters,
                "get_by",
                new=AsyncMock(return_value=inv_enc),
            ),
        ):
            r_404 = await addenda_cases.read_encounter_addenda(
                SimpleNamespace(),
                "tok",
                owner.account.id,
                patient_id,
                PageQuery(),
                add_public.id,
            )
        self.assertIsInstance(r_404, Err)
        assert isinstance(r_404, Err)
        self.assertIsInstance(r_404.error, AccountObjectNotFound)

        with (
            patch.object(addenda_cases, "transaction", _fake_tx),
            patch.object(
                addenda_cases,
                "clinical_read_scope",
                new=AsyncMock(return_value=Ok(assistant)),
            ),
            patch.object(
                addenda_cases,
                "clinical_patient",
                new=AsyncMock(return_value=object()),
            ),
            patch.object(
                addenda_cases.dao_encounter_addenda,
                "get_by",
                new=AsyncMock(return_value=add_conf),
            ),
        ):
            r_403 = await addenda_cases.read_encounter_addenda(
                SimpleNamespace(),
                "tok",
                assistant.account.id,
                patient_id,
                PageQuery(),
                add_conf.id,
            )
        self.assertIsInstance(r_403, Err)
        assert isinstance(r_403, Err)
        self.assertIsInstance(r_403.error, AccessDenied)


if __name__ == "__main__":
    unittest.main()
