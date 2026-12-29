import os
import unittest
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    "postgresql+asyncpg://test:test@localhost:5432/test",
)

from pydantic import SecretStr

from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
    AccountResponse,
    BillingPermissions,
    ClinicalDocumentPermissions,
    ClinicalPermissions,
    InventoryPermissions,
)
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.clinical_records.application.history_cases import read_clinical_history
from src.api.clinical_records.application.notes_cases import apply_note_operation
from src.api.clinical_records.application.pediatric_cases import (
    apply_pediatric_adolescent_operation,
)
from src.api.clinical_records.application.snapshot_cases import snapshot_clinical
from src.api.clinical_records.application.timeline_cases import (
    project_pediatric_adolescent_assessment,
    project_pediatric_physical_exam,
)
from src.api.clinical_records.domain.history import ClinicalHistoryQuery
from src.api.clinical_records.domain.notes import (
    CreatePatientNotePayload,
    InvalidatePatientNotePayload,
    PatientNoteResponse,
    UpdatePatientNotePayload,
)
from src.api.clinical_records.domain.pediatric_adolescent import (
    InvalidatePediatricAdolescentAssessmentPayload,
    PediatricAdolescentAssessmentResponse,
    RecordPediatricAdolescentAssessmentPayload,
    UpdatePediatricAdolescentAssessmentPayload,
)
from src.api.clinical_records.domain.pediatric_physical_exam import (
    PediatricPhysicalExamResponse,
)
from src.api.clinical_records.repository.models import (
    PatientNote,
    PediatricAdolescentAssessment,
)
from src.api.encounters.application.encounters_cases import apply_encounter_operation
from src.api.encounters.application.snapshot_cases import snapshot_encounters
from src.api.encounters.domain.encounters import (
    CreatePatientEncounterPayload,
    InvalidatePatientEncounterPayload,
    PatientEncounterResponse,
    UpdatePatientEncounterPayload,
)
from src.api.encounters.repository.models import ClinicalEncounter
from src.api.specialties.application.synergy_cases import (
    read_clinical_follow_up_suggestions,
)
from src.api.sync.application.download_cases import read_changes
from src.api.sync.application.operations_cases import accept_operation
from src.api.sync.application.snapshot_cases import (
    _snapshot_item_audience,
    create_snapshot,
)
from src.api.sync.domain.downloads import (
    SnapshotRequest,
    SyncItem,
    SyncPosition,
    SyncWindow,
)
from src.api.sync.domain.operations import OperationEnvelope
from src.core import Err, Ok
from src.core.db import DAOError
from src.core.services.sync_signatures import sign_position
from src.core.utils.utils import Empty


@asynccontextmanager
async def _fake_tx(_db, **_kwargs):
    yield


def _context(
    *,
    owner: bool,
    encounters: str = "read_write",
    notes: str = "read_write",
    modules: list[str] | None = None,
) -> AccountContext:
    now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
    account_id = uuid7()
    user_id = uuid7()
    return AccountContext(
        actor=AuthenticatedActor(user_id=user_id, device_id=uuid7(), token_id=uuid7()),
        account=AccountResponse(
            id=account_id,
            kind="independent",
            owner_user_id=user_id if owner else uuid7(),
            display_name="Pediatría Demo",
            time_zone="America/Caracas",
            location_name="Consultorio",
            location_address="Av. Principal",
            location_country="VE",
            location_state="Lara",
            location_city="Barquisimeto",
            status="active",
            no_show_grace_minutes=15,
            enabled_specialty_modules=(
                ["pediatrics", "adolescent_medicine"] if modules is None else modules
            ),
            created_at=now,
            updated_at=now,
            version=1,
        ),
        device_status="active",
        owner=owner,
        clinical_permissions=ClinicalPermissions(
            encounters=encounters,
            notes=notes,
        ),
        billing_permissions=BillingPermissions(),
        clinical_document_permissions=ClinicalDocumentPermissions(),
        inventory_permissions=InventoryPermissions(),
    )


def _sync_cursor(
    ctx: AccountContext, key: bytes, clinical_sections: list[str], now: datetime
) -> str:
    pos = SyncPosition(
        account_id=ctx.account.id,
        user_id=ctx.actor.user_id,
        device_id=ctx.actor.device_id,
        audience="owner" if ctx.owner else "members",
        clinical_sections=clinical_sections,
        permission_epoch=1,
        sequence=0,
        window=SyncWindow(
            appointments_from=date(2026, 12, 1),
            appointments_until=date(2027, 1, 1),
            time_zone="America/Caracas",
            starts_at=datetime(2026, 12, 1, 4, 0, tzinfo=UTC),
            ends_at=datetime(2027, 1, 1, 4, 0, tzinfo=UTC),
        ),
        issued_at=now,
        expires_at=now + timedelta(days=90),
    )
    return sign_position(pos.model_dump_json(by_alias=True).encode("utf-8"), key)


class ConfidentialChangeLogPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_accept_operation_persists_remove_change_with_null_projection(self):
        ctx = _context(owner=True)
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        patient_id = uuid7()
        note_id = uuid7()
        op_id = uuid7()
        note_state = PatientNoteResponse(
            note_id=note_id,
            patient_id=patient_id,
            encounter_id=None,
            body="Nota confidencial",
            captured_at_local=None,
            is_adolescent_confidential=True,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=2,
        )
        effect = AccountEffect(
            state=note_state,
            version=2,
            changes=[
                AccountChange(
                    "patient_note",
                    str(note_id),
                    None,
                    2,
                    "clinical_notes",
                    change_kind="remove",
                ),
                AccountChange(
                    "patient_note",
                    str(note_id),
                    note_state,
                    2,
                    "owner",
                ),
            ],
            permission_changed=False,
        )
        head = SimpleNamespace(
            account_id=ctx.account.id,
            last_sequence=10,
            retained_from_sequence=1,
            permission_epoch=1,
        )
        append_many = AsyncMock()
        envelope = OperationEnvelope.model_validate(
            {
                "operationId": str(op_id),
                "contractVersion": 1,
                "action": "UpdatePatientNote",
                "entityKey": str(note_id),
                "expectedVersion": 1,
                "payload": {"isAdolescentConfidential": True},
            }
        )
        with (
            patch("src.api.sync.application.operations_cases.transaction", _fake_tx),
            patch(
                "src.api.sync.application.operations_cases.authorized_context",
                AsyncMock(return_value=Ok((ctx, head))),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_heads.advance",
                AsyncMock(return_value=11),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.record",
                AsyncMock(),
            ),
            patch(
                "src.api.sync.application.operations_cases.record_operation",
                AsyncMock(),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_changes.append_many",
                append_many,
            ),
            patch(
                "src.api.sync.application.operations_cases.apply_note_operation",
                AsyncMock(return_value=Ok(effect)),
            ),
        ):
            res = await accept_operation(
                SimpleNamespace(), "tok", ctx.account.id, envelope, uuid7()
            )
        self.assertIsInstance(res, Ok)
        assert append_many.await_args is not None
        rows = append_many.await_args.args[1]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["change_kind"], "remove")
        self.assertEqual(rows[0]["audience"], "clinical_notes")
        self.assertIsNone(rows[0]["projection_json"])
        self.assertEqual(rows[1]["change_kind"], "upsert")
        self.assertEqual(rows[1]["audience"], "owner")
        self.assertIsInstance(rows[1]["projection_json"], dict)


class ConfidentialRoutingAndTombstoneTests(unittest.IsolatedAsyncioTestCase):
    async def test_encounter_five_confidentiality_cases(self):
        ctx = _context(owner=True)
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        patient_id = uuid7()
        prof_id = uuid7()
        encounter_id = uuid7()
        stored: dict[object, ClinicalEncounter] = {}

        async def _add(_db, row):
            stored[row.id] = row

        async def _get(_db, where, **_kwargs):
            return stored.get(where["id"], Empty)

        with (
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
                side_effect=_get,
            ),
            patch(
                "src.api.encounters.application.encounters_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.encounter_appointment",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.encounter_participants",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.encounter_informant",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.add",
                side_effect=_add,
            ),
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.record_history",
                AsyncMock(),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.project_encounter",
                AsyncMock(),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.linked_non_confidential_child_types",
                AsyncMock(return_value=[]),
            ),
        ):
            # 1. Create non-confidential -> clinical_encounters upsert only
            c1 = await apply_encounter_operation(
                SimpleNamespace(),
                ctx,
                "CreatePatientEncounter",
                encounter_id,
                0,
                CreatePatientEncounterPayload(
                    patient_id=patient_id,
                    attending_professional_id=prof_id,
                    is_adolescent_confidential=False,
                ),
                uuid7(),
                None,
            )
            self.assertIsInstance(c1, Ok)
            assert isinstance(c1, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in c1.value.changes],
                [("clinical_encounters", "upsert")],
            )

            # 2. Update false -> true -> remove clinical_encounters + upsert owner
            u1 = await apply_encounter_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePatientEncounter",
                encounter_id,
                1,
                UpdatePatientEncounterPayload(is_adolescent_confidential=True),
                uuid7(),
                None,
            )
            self.assertIsInstance(u1, Ok)
            assert isinstance(u1, Ok)
            self.assertEqual(
                [
                    (c.audience, c.change_kind, c.state is None)
                    for c in u1.value.changes
                ],
                [("clinical_encounters", "remove", True), ("owner", "upsert", False)],
            )

            # 3. Update while confidential -> owner upsert only
            u2 = await apply_encounter_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePatientEncounter",
                encounter_id,
                2,
                UpdatePatientEncounterPayload(reason="Actualizada privada"),
                uuid7(),
                None,
            )
            self.assertIsInstance(u2, Ok)
            assert isinstance(u2, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in u2.value.changes],
                [("owner", "upsert")],
            )

            # 4. Update true -> false -> clinical_encounters upsert
            u3 = await apply_encounter_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePatientEncounter",
                encounter_id,
                3,
                UpdatePatientEncounterPayload(is_adolescent_confidential=False),
                uuid7(),
                None,
            )
            self.assertIsInstance(u3, Ok)
            assert isinstance(u3, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in u3.value.changes],
                [("clinical_encounters", "upsert")],
            )

            # 5. Create confidential directly -> owner upsert only (no spurious remove)
            c2 = await apply_encounter_operation(
                SimpleNamespace(),
                ctx,
                "CreatePatientEncounter",
                uuid7(),
                0,
                CreatePatientEncounterPayload(
                    patient_id=patient_id,
                    attending_professional_id=prof_id,
                    is_adolescent_confidential=True,
                ),
                uuid7(),
                None,
            )
            self.assertIsInstance(c2, Ok)
            assert isinstance(c2, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in c2.value.changes],
                [("owner", "upsert")],
            )

            # Invalidate confidential -> owner upsert only
            stored[encounter_id].is_adolescent_confidential = True
            inv = await apply_encounter_operation(
                SimpleNamespace(),
                ctx,
                "InvalidatePatientEncounter",
                encounter_id,
                4,
                InvalidatePatientEncounterPayload(correction_reason="Error"),
                uuid7(),
                None,
            )
            self.assertIsInstance(inv, Ok)
            assert isinstance(inv, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in inv.value.changes],
                [("owner", "upsert")],
            )

    async def test_note_five_confidentiality_cases(self):
        ctx = _context(owner=True)
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        patient_id = uuid7()
        note_id = uuid7()
        stored: dict[object, PatientNote] = {}

        async def _add(_db, row):
            stored[row.id] = row

        async def _get(_db, where, **_kwargs):
            return stored.get(where["id"], Empty)

        with (
            patch(
                "src.api.clinical_records.application.notes_cases.dao_notes.get_by",
                side_effect=_get,
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.encounter_for_record",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.dao_notes.add",
                side_effect=_add,
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.dao_notes.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.dao_note_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.project_note",
                AsyncMock(),
            ),
        ):
            c1 = await apply_note_operation(
                SimpleNamespace(),
                ctx,
                "CreatePatientNote",
                note_id,
                0,
                CreatePatientNotePayload(patient_id=patient_id, body="Nota general"),
                uuid7(),
            )
            assert isinstance(c1, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in c1.value.changes],
                [("clinical_notes", "upsert")],
            )

            u1 = await apply_note_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePatientNote",
                note_id,
                1,
                UpdatePatientNotePayload(is_adolescent_confidential=True),
                uuid7(),
            )
            assert isinstance(u1, Ok)
            self.assertEqual(
                [
                    (c.audience, c.change_kind, c.state is None)
                    for c in u1.value.changes
                ],
                [("clinical_notes", "remove", True), ("owner", "upsert", False)],
            )

            u2 = await apply_note_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePatientNote",
                note_id,
                2,
                UpdatePatientNotePayload(body="Editada privada"),
                uuid7(),
            )
            assert isinstance(u2, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in u2.value.changes],
                [("owner", "upsert")],
            )

            u3 = await apply_note_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePatientNote",
                note_id,
                3,
                UpdatePatientNotePayload(is_adolescent_confidential=False),
                uuid7(),
            )
            assert isinstance(u3, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in u3.value.changes],
                [("clinical_notes", "upsert")],
            )

            c2 = await apply_note_operation(
                SimpleNamespace(),
                ctx,
                "CreatePatientNote",
                uuid7(),
                0,
                CreatePatientNotePayload(
                    patient_id=patient_id,
                    body="Privada inicial",
                    is_adolescent_confidential=True,
                ),
                uuid7(),
            )
            assert isinstance(c2, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in c2.value.changes],
                [("owner", "upsert")],
            )

            stored[note_id].is_adolescent_confidential = True
            inv = await apply_note_operation(
                SimpleNamespace(),
                ctx,
                "InvalidatePatientNote",
                note_id,
                4,
                InvalidatePatientNotePayload(correction_reason="Error"),
                uuid7(),
            )
            assert isinstance(inv, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in inv.value.changes],
                [("owner", "upsert")],
            )

    async def test_adolescent_assessment_five_confidentiality_cases(self):
        ctx = _context(owner=True)
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        patient_id = uuid7()
        assessment_id = uuid7()
        stored: dict[object, PediatricAdolescentAssessment] = {}

        async def _add(_db, row):
            stored[row.id] = row

        async def _get(_db, where, **_kwargs):
            return stored.get(where["id"], Empty)

        project_mock = AsyncMock()
        with (
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.get_by",
                side_effect=_get,
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.add",
                side_effect=_add,
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.project_pediatric_adolescent_assessment",
                project_mock,
            ),
        ):
            c1 = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                ctx,
                "RecordPediatricAdolescentAssessment",
                assessment_id,
                0,
                RecordPediatricAdolescentAssessmentPayload(
                    patient_id=patient_id, assessed_at=now, is_confidential=False
                ),
                uuid7(),
            )
            assert isinstance(c1, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in c1.value.changes],
                [("clinical_encounters", "upsert")],
            )

            u1 = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePediatricAdolescentAssessment",
                assessment_id,
                1,
                UpdatePediatricAdolescentAssessmentPayload(is_confidential=True),
                uuid7(),
            )
            assert isinstance(u1, Ok)
            self.assertEqual(
                [
                    (c.audience, c.change_kind, c.state is None)
                    for c in u1.value.changes
                ],
                [("clinical_encounters", "remove", True), ("owner", "upsert", False)],
            )

            u2 = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePediatricAdolescentAssessment",
                assessment_id,
                2,
                UpdatePediatricAdolescentAssessmentPayload(summary_notes="Privado"),
                uuid7(),
            )
            assert isinstance(u2, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in u2.value.changes],
                [("owner", "upsert")],
            )

            u3 = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePediatricAdolescentAssessment",
                assessment_id,
                3,
                UpdatePediatricAdolescentAssessmentPayload(is_confidential=False),
                uuid7(),
            )
            assert isinstance(u3, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in u3.value.changes],
                [("clinical_encounters", "upsert")],
            )

            c2 = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                ctx,
                "RecordPediatricAdolescentAssessment",
                uuid7(),
                0,
                RecordPediatricAdolescentAssessmentPayload(
                    patient_id=patient_id, assessed_at=now, is_confidential=True
                ),
                uuid7(),
            )
            assert isinstance(c2, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in c2.value.changes],
                [("owner", "upsert")],
            )

            stored[assessment_id].is_confidential = True
            inv = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                ctx,
                "InvalidatePediatricAdolescentAssessment",
                assessment_id,
                4,
                InvalidatePediatricAdolescentAssessmentPayload(
                    correction_reason="Error"
                ),
                uuid7(),
            )
            assert isinstance(inv, Ok)
            self.assertEqual(
                [(c.audience, c.change_kind) for c in inv.value.changes],
                [("owner", "upsert")],
            )
        self.assertEqual(project_mock.await_count, 6)


class DownloadAndSnapshotIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_download_changes_suppresses_remove_for_owner_and_sends_only_remove_to_assistant(
        self,
    ):
        key = b"test-signing-key-for-lopnna-sync-only"
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        patient_id = uuid7()
        note_id = uuid7()
        group_id = uuid7()
        op_id = uuid7()
        note_state = PatientNoteResponse(
            note_id=note_id,
            patient_id=patient_id,
            encounter_id=None,
            body="Contenido privado LOPNNA",
            captured_at_local=None,
            is_adolescent_confidential=True,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=2,
        )
        change_rows = [
            SimpleNamespace(
                sequence=5,
                group_id=group_id,
                operation_id=op_id,
                entity_type="patient_note",
                entity_key=str(note_id),
                entity_version=2,
                change_kind="remove",
                audience="clinical_notes",
                projection_json=None,
                previous_starts_at=None,
                previous_ends_at=None,
                accepted_at=now,
            ),
            SimpleNamespace(
                sequence=5,
                group_id=group_id,
                operation_id=op_id,
                entity_type="patient_note",
                entity_key=str(note_id),
                entity_version=2,
                change_kind="upsert",
                audience="owner",
                projection_json=note_state.model_dump(mode="json", by_alias=True),
                previous_starts_at=None,
                previous_ends_at=None,
                accepted_at=now,
            ),
        ]
        head = SimpleNamespace(
            last_sequence=5, retained_from_sequence=1, permission_epoch=1
        )

        # Assistant WITH notes permission -> sees ONLY remove (state=None)
        asst_notes = _context(owner=False, encounters="none", notes="read")
        with (
            patch("src.api.sync.application.download_cases.transaction", _fake_tx),
            patch(
                "src.api.sync.application.download_cases.authorized_context",
                AsyncMock(return_value=Ok((asst_notes, head))),
            ),
            patch(
                "src.api.sync.application.download_cases.api_settings",
                SimpleNamespace(sync_signing_key=SecretStr(key.decode())),
            ),
            patch(
                "src.api.sync.application.download_cases.dao_heads.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.sync.application.download_cases.dao_changes.groups_after",
                AsyncMock(return_value=(change_rows, False)),
            ),
            patch(
                "src.api.sync.application.download_cases.record_control", AsyncMock()
            ),
        ):
            res_asst = await read_changes(
                SimpleNamespace(),
                "tok",
                asst_notes.account.id,
                _sync_cursor(asst_notes, key, ["notes"], now),
            )
        self.assertIsInstance(res_asst, Ok)
        assert isinstance(res_asst, Ok)
        self.assertEqual(len(res_asst.value.groups), 1)
        changes = res_asst.value.groups[0].changes
        self.assertEqual(
            [(c.entity_type, c.change_kind, c.state) for c in changes],
            [("patient_note", "remove", None)],
        )

        # Assistant WITHOUT notes permission -> sees nothing
        asst_none = _context(owner=False, encounters="none", notes="none")
        with (
            patch("src.api.sync.application.download_cases.transaction", _fake_tx),
            patch(
                "src.api.sync.application.download_cases.authorized_context",
                AsyncMock(return_value=Ok((asst_none, head))),
            ),
            patch(
                "src.api.sync.application.download_cases.api_settings",
                SimpleNamespace(sync_signing_key=SecretStr(key.decode())),
            ),
            patch(
                "src.api.sync.application.download_cases.dao_heads.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.sync.application.download_cases.dao_changes.groups_after",
                AsyncMock(return_value=(change_rows, False)),
            ),
            patch(
                "src.api.sync.application.download_cases.record_control", AsyncMock()
            ),
        ):
            res_none = await read_changes(
                SimpleNamespace(),
                "tok",
                asst_none.account.id,
                _sync_cursor(asst_none, key, [], now),
            )
        self.assertIsInstance(res_none, Ok)
        assert isinstance(res_none, Ok)
        self.assertEqual(res_none.value.groups, [])

        # Owner -> sees ONLY owner upsert (no spurious remove)
        owner = _context(owner=True)
        with (
            patch("src.api.sync.application.download_cases.transaction", _fake_tx),
            patch(
                "src.api.sync.application.download_cases.authorized_context",
                AsyncMock(return_value=Ok((owner, head))),
            ),
            patch(
                "src.api.sync.application.download_cases.api_settings",
                SimpleNamespace(sync_signing_key=SecretStr(key.decode())),
            ),
            patch(
                "src.api.sync.application.download_cases.dao_heads.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.sync.application.download_cases.dao_changes.groups_after",
                AsyncMock(return_value=(change_rows, False)),
            ),
            patch(
                "src.api.sync.application.download_cases.record_control", AsyncMock()
            ),
        ):
            res_owner = await read_changes(
                SimpleNamespace(),
                "tok",
                owner.account.id,
                _sync_cursor(owner, key, ["notes"], now),
            )
        self.assertIsInstance(res_owner, Ok)
        assert isinstance(res_owner, Ok)
        self.assertEqual(len(res_owner.value.groups), 1)
        owner_changes = res_owner.value.groups[0].changes
        self.assertEqual(
            [(c.entity_type, c.change_kind) for c in owner_changes],
            [("patient_note", "upsert")],
        )
        self.assertIsNotNone(owner_changes[0].state)

    async def test_snapshot_routes_explicit_audiences_and_excludes_confidential_for_assistant(
        self,
    ):
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        patient_id = uuid7()
        conf_contact_id = uuid7()
        adol_patient_id = uuid7()
        enc_state_pub = PatientEncounterResponse(
            encounter_id=uuid7(),
            patient_id=patient_id,
            appointment_id=None,
            attending_professional_id=uuid7(),
            assistant_user_id=None,
            occurred_at=now,
            ended_at=None,
            captured_at_local=None,
            reason="Control",
            reason_source_type="related_person",
            history_present_illness=None,
            findings=None,
            assessment=None,
            indications=None,
            encounter_kind="well_child",
            informant_contact_id=None,
            ice_ideas=None,
            ice_concerns=None,
            ice_expectations=None,
            why_now_note=None,
            socrates_summary=None,
            is_adolescent_confidential=False,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        enc_state_conf = enc_state_pub.model_copy(
            update={
                "encounter_id": uuid7(),
                "is_adolescent_confidential": True,
                "informant_contact_id": conf_contact_id,
            }
        )
        note_conf = PatientNoteResponse(
            note_id=uuid7(),
            patient_id=patient_id,
            encounter_id=None,
            body="Privada",
            captured_at_local=None,
            is_adolescent_confidential=True,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        adol_conf = PediatricAdolescentAssessmentResponse(
            assessment_id=uuid7(),
            patient_id=adol_patient_id,
            encounter_id=None,
            assessed_at=now,
            captured_at_local=None,
            is_confidential=True,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        self.assertEqual(
            _snapshot_item_audience(
                SyncItem(
                    entity_type="clinical_encounter",
                    entity_key=enc_state_pub.encounter_id,
                    entity_version=1,
                    state=enc_state_pub,
                )
            ),
            "clinical_encounters",
        )
        self.assertEqual(
            _snapshot_item_audience(
                SyncItem(
                    entity_type="clinical_encounter",
                    entity_key=enc_state_conf.encounter_id,
                    entity_version=1,
                    state=enc_state_conf,
                )
            ),
            "owner",
        )
        self.assertEqual(
            _snapshot_item_audience(
                SyncItem(
                    entity_type="patient_note",
                    entity_key=note_conf.note_id,
                    entity_version=1,
                    state=note_conf,
                )
            ),
            "owner",
        )
        self.assertEqual(
            _snapshot_item_audience(
                SyncItem(
                    entity_type="pediatric_adolescent_assessment",
                    entity_key=adol_conf.assessment_id,
                    entity_version=1,
                    state=adol_conf,
                )
            ),
            "owner",
        )

        # Assistant snapshot: passes include_confidential=False and never leaks conf_contact_id
        asst = _context(owner=False, encounters="read", notes="read")
        head = SimpleNamespace(
            last_sequence=1, retained_from_sequence=1, permission_epoch=1
        )
        snap_enc_mock = AsyncMock(
            return_value=[
                SyncItem(
                    entity_type="clinical_encounter",
                    entity_key=enc_state_pub.encounter_id,
                    entity_version=1,
                    state=enc_state_pub,
                )
            ]
        )
        snap_patients_mock = AsyncMock(return_value=[])
        record_many_mock = AsyncMock()
        only_patients = {
            "patients": True,
            "subscription": False,
            "appointments": False,
            "contacts": False,
            "services": False,
            "schedule": False,
            "billing": False,
            "clinical_documents": False,
            "inventory": False,
            "specialty_templates": False,
        }
        with (
            patch("src.api.sync.application.snapshot_cases.transaction", _fake_tx),
            patch(
                "src.api.sync.application.snapshot_cases.authorized_context",
                AsyncMock(return_value=Ok((asst, head))),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.api_settings",
                SimpleNamespace(sync_signing_key=SecretStr("test-key-123456")),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.dao_heads.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.dao_heads.local_date",
                AsyncMock(return_value=date(2026, 12, 21)),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.dao_heads.window_bounds",
                AsyncMock(
                    return_value=(now - timedelta(days=30), now + timedelta(days=30))
                ),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.dao_snapshots.domain_presence",
                AsyncMock(return_value=only_patients),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_accounts",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_clinical",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_encounters",
                snap_enc_mock,
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_encounter_addenda",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_encounter_diagnoses",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_declared_medications",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_care_plans",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_diagnostic_reports",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_specialty_templates",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_patients",
                snap_patients_mock,
            ),
            patch(
                "src.api.sync.application.snapshot_cases.dao_snapshots.create",
                AsyncMock(
                    side_effect=lambda _db, commit, obj_in: SimpleNamespace(**obj_in)
                ),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.dao_snapshot_items.record_many",
                record_many_mock,
            ),
            patch(
                "src.api.sync.application.snapshot_cases.record_control", AsyncMock()
            ),
        ):
            res_asst = await create_snapshot(
                SimpleNamespace(),
                "tok",
                asst.account.id,
                SnapshotRequest(include_clinical=True),
            )
        self.assertIsInstance(res_asst, Ok)
        assert snap_enc_mock.await_args is not None
        self.assertIs(snap_enc_mock.await_args.kwargs["include_confidential"], False)
        assert snap_patients_mock.await_args is not None
        self.assertNotIn(conf_contact_id, snap_patients_mock.await_args.args[3])
        assert record_many_mock.await_args is not None
        self.assertEqual(
            [r["entity_type"] for r in record_many_mock.await_args.args[1]],
            ["clinical_encounter"],
        )

        # Owner snapshot: includes confidential encounter, note, and adolescent assessment + required_patients
        owner = _context(owner=True)
        snap_enc_owner = AsyncMock(
            return_value=[
                SyncItem(
                    entity_type="clinical_encounter",
                    entity_key=enc_state_conf.encounter_id,
                    entity_version=1,
                    state=enc_state_conf,
                )
            ]
        )
        snap_clin_owner = AsyncMock(
            return_value=[
                SyncItem(
                    entity_type="patient_note",
                    entity_key=note_conf.note_id,
                    entity_version=1,
                    state=note_conf,
                ),
                SyncItem(
                    entity_type="pediatric_adolescent_assessment",
                    entity_key=adol_conf.assessment_id,
                    entity_version=1,
                    state=adol_conf,
                ),
            ]
        )
        snap_patients_owner = AsyncMock(return_value=[])
        record_many_owner = AsyncMock()
        with (
            patch("src.api.sync.application.snapshot_cases.transaction", _fake_tx),
            patch(
                "src.api.sync.application.snapshot_cases.authorized_context",
                AsyncMock(return_value=Ok((owner, head))),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.api_settings",
                SimpleNamespace(sync_signing_key=SecretStr("test-key-123456")),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.dao_heads.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.dao_heads.local_date",
                AsyncMock(return_value=date(2026, 12, 21)),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.dao_heads.window_bounds",
                AsyncMock(
                    return_value=(now - timedelta(days=30), now + timedelta(days=30))
                ),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.dao_snapshots.domain_presence",
                AsyncMock(return_value=only_patients),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_accounts",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_clinical",
                snap_clin_owner,
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_encounters",
                snap_enc_owner,
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_encounter_addenda",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_encounter_diagnoses",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_declared_medications",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_care_plans",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_diagnostic_reports",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_specialty_templates",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.snapshot_patients",
                snap_patients_owner,
            ),
            patch(
                "src.api.sync.application.snapshot_cases.dao_snapshots.create",
                AsyncMock(
                    side_effect=lambda _db, commit, obj_in: SimpleNamespace(**obj_in)
                ),
            ),
            patch(
                "src.api.sync.application.snapshot_cases.dao_snapshot_items.record_many",
                record_many_owner,
            ),
            patch(
                "src.api.sync.application.snapshot_cases.record_control", AsyncMock()
            ),
        ):
            res_owner = await create_snapshot(
                SimpleNamespace(),
                "tok",
                owner.account.id,
                SnapshotRequest(include_clinical=True),
            )
        self.assertIsInstance(res_owner, Ok)
        assert snap_enc_owner.await_args is not None
        self.assertIs(snap_enc_owner.await_args.kwargs["include_confidential"], True)
        assert snap_patients_owner.await_args is not None
        self.assertIn(adol_patient_id, snap_patients_owner.await_args.args[2])
        assert snap_patients_owner.await_args is not None
        self.assertIn(conf_contact_id, snap_patients_owner.await_args.args[3])
        assert record_many_owner.await_args is not None
        self.assertEqual(
            {r["entity_type"] for r in record_many_owner.await_args.args[1]},
            {"clinical_encounter", "patient_note", "pediatric_adolescent_assessment"},
        )

    async def test_snapshot_helpers_propagate_include_confidential(self):
        asst = _context(owner=False, encounters="read", notes="read")
        enc_dao = AsyncMock(return_value=[])
        note_dao = AsyncMock(return_value=[])
        adol_dao = AsyncMock(return_value=[])
        with patch(
            "src.api.encounters.application.snapshot_cases.dao_encounters.valid_snapshot",
            enc_dao,
        ):
            await snapshot_encounters(
                SimpleNamespace(), asst.account.id, include_confidential=False
            )
        assert enc_dao.await_args is not None
        self.assertIs(enc_dao.await_args.kwargs["include_confidential"], False)

        with (
            patch(
                "src.api.clinical_records.application.snapshot_cases.clinical_today",
                AsyncMock(return_value=date(2026, 12, 21)),
            ),
            patch(
                "src.api.clinical_records.application.snapshot_cases.dao_notes.valid_snapshot",
                note_dao,
            ),
            patch(
                "src.api.clinical_records.application.snapshot_cases.dao_pediatric_development.valid_snapshot",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.clinical_records.application.snapshot_cases.dao_pediatric_screenings.valid_snapshot",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.clinical_records.application.snapshot_cases.dao_pediatric_physical_exams.valid_snapshot",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.clinical_records.application.snapshot_cases.dao_general_physical_exams.valid_snapshot",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.clinical_records.application.snapshot_cases.dao_pediatric_adolescent.valid_snapshot",
                adol_dao,
            ),
        ):
            await snapshot_clinical(SimpleNamespace(), asst, ["notes", "encounters"])
        assert note_dao.await_args is not None
        self.assertIs(note_dao.await_args.kwargs["include_confidential"], False)
        assert adol_dao.await_args is not None
        self.assertIs(adol_dao.await_args.kwargs["include_confidential"], False)


class TimelineSynergyAndStaticIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_history_and_synergy_pass_include_confidential_and_timeline_projections_flag_it(
        self,
    ):
        patient_id = uuid7()
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)

        for owner_flag in (True, False):
            ctx = _context(owner=owner_flag)
            page_mock = AsyncMock(return_value=([], 0))
            with (
                patch(
                    "src.api.clinical_records.application.history_cases.transaction",
                    _fake_tx,
                ),
                patch(
                    "src.api.clinical_records.application.history_cases.get_account_context",
                    AsyncMock(return_value=Ok(ctx)),
                ),
                patch(
                    "src.api.clinical_records.application.history_cases.clinical_patient",
                    AsyncMock(
                        return_value=SimpleNamespace(
                            id=patient_id, birth_date=date(2012, 1, 1)
                        )
                    ),
                ),
                patch(
                    "src.api.clinical_records.application.history_cases.dao_clinical_timeline.page",
                    page_mock,
                ),
                patch(
                    "src.api.clinical_records.application.history_cases.record_clinical_read",
                    AsyncMock(),
                ),
            ):
                res = await read_clinical_history(
                    SimpleNamespace(),
                    "tok",
                    ctx.account.id,
                    patient_id,
                    ClinicalHistoryQuery(),
                )
            self.assertIsInstance(res, Ok)
            assert page_mock.await_args is not None
            self.assertIs(
                page_mock.await_args.kwargs["include_confidential"], owner_flag
            )

            latest_mock = AsyncMock(return_value=Empty)
            with (
                patch(
                    "src.api.specialties.application.synergy_cases.transaction",
                    _fake_tx,
                ),
                patch(
                    "src.api.specialties.application.synergy_cases.authenticate",
                    AsyncMock(return_value=Ok(ctx.actor)),
                ),
                patch(
                    "src.api.specialties.application.synergy_cases.account_context",
                    AsyncMock(return_value=Ok(ctx)),
                ),
                patch(
                    "src.api.specialties.application.synergy_cases.clinical_patient",
                    AsyncMock(
                        return_value=SimpleNamespace(
                            id=patient_id, birth_date=date(2012, 1, 1)
                        )
                    ),
                ),
                patch(
                    "src.api.specialties.application.synergy_cases.latest_valid_encounter_for_patient",
                    latest_mock,
                ),
                patch(
                    "src.api.specialties.application.synergy_cases.valid_immunizations_for_patient",
                    AsyncMock(return_value=[]),
                ),
                patch(
                    "src.api.specialties.application.synergy_cases.valid_provisional_care_plans_for_patient",
                    AsyncMock(return_value=[]),
                ),
                patch(
                    "src.api.specialties.application.synergy_cases.dao_dental_lab_orders.page",
                    AsyncMock(return_value=([], 0)),
                ),
                patch(
                    "src.api.specialties.application.synergy_cases.dao_pediatric_dental_preventive.page",
                    AsyncMock(return_value=([], 0)),
                ),
                patch(
                    "src.api.specialties.application.synergy_cases.clinical_server_time",
                    AsyncMock(return_value=now),
                ),
                patch(
                    "src.api.specialties.application.synergy_cases.clinical_today",
                    AsyncMock(return_value=date(2026, 12, 21)),
                ),
                patch(
                    "src.api.specialties.application.synergy_cases.record_clinical_read",
                    AsyncMock(),
                ),
            ):
                syn = await read_clinical_follow_up_suggestions(
                    SimpleNamespace(), "tok", ctx.account.id, patient_id
                )
            self.assertIsInstance(syn, Ok)
            assert latest_mock.await_args is not None
            self.assertIs(
                latest_mock.await_args.kwargs["include_confidential"], owner_flag
            )

        generic_mock = AsyncMock()
        account_id = uuid7()
        exam = PediatricPhysicalExamResponse(
            exam_id=uuid7(),
            patient_id=patient_id,
            encounter_id=None,
            examined_at=now,
            captured_at_local=None,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        adol = PediatricAdolescentAssessmentResponse(
            assessment_id=uuid7(),
            patient_id=patient_id,
            encounter_id=None,
            assessed_at=now,
            captured_at_local=None,
            is_confidential=True,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        with patch(
            "src.api.clinical_records.application.timeline_cases.dao_clinical_timeline.project_generic",
            generic_mock,
        ):
            await project_pediatric_physical_exam(SimpleNamespace(), account_id, exam)
            await project_pediatric_adolescent_assessment(
                SimpleNamespace(), account_id, adol
            )
        self.assertEqual(
            generic_mock.await_args_list[0].kwargs["entry_type"],
            "pediatric_physical_exam",
        )
        self.assertIs(generic_mock.await_args_list[0].kwargs["is_confidential"], False)
        self.assertEqual(
            generic_mock.await_args_list[1].kwargs["entry_type"],
            "pediatric_adolescent_assessment",
        )
        self.assertIs(generic_mock.await_args_list[1].kwargs["is_confidential"], True)

    def test_unrelated_modules_do_not_reference_adolescent_or_raw_encounter_note_daos(
        self,
    ):
        api_root = Path(__file__).resolve().parents[1] / "src/api"
        forbidden = (
            "pediatric_adolescent",
            "dao_pediatric_adolescent",
            "dao_encounters",
            "dao_notes",
        )
        for pkg in (
            "clinical_documents",
            "patients",
            "appointments",
            "billing",
            "vademecum",
        ):
            pkg_dir = api_root / pkg
            if not pkg_dir.exists():
                continue
            for path in pkg_dir.rglob("*.py"):
                text = path.read_text(encoding="utf-8")
                for token in forbidden:
                    self.assertNotIn(token, text, f"{token} leaked into {path}")

    def test_migration_20261221_08_uses_sql_updated_at_columns(self):
        m8 = (
            Path(__file__).resolve().parents[1]
            / "migrations/versions/20261221_08_clinical_timeline_confidentiality.py"
        ).read_text(encoding="utf-8")
        for token in (
            "is_confidential",
            "pediatric_physical_exam",
            "pediatric_adolescent_assessment",
            "updated_at",
        ):
            self.assertIn(token, m8)
        for bad in ("date_updated", "date_added"):
            self.assertNotIn(bad, m8)


class Phase4AuditHardeningTests(unittest.IsolatedAsyncioTestCase):
    async def test_history_readers_filter_out_confidential_versions_for_assistants(
        self,
    ):
        from src.api.clinical_records.application.notes_cases import read_note_history
        from src.api.clinical_records.application.pediatric_cases import (
            read_pediatric_adolescent_history,
        )
        from src.api.clinical_records.domain.clinical import (
            ClinicalHistoryQuery as VersionHistoryQuery,
        )
        from src.api.encounters.application.encounters_cases import (
            read_encounter_history,
        )

        patient_id = uuid7()
        record_id = uuid7()
        declassified_enc = SimpleNamespace(
            id=record_id, patient_id=patient_id, is_adolescent_confidential=False
        )
        declassified_adol = SimpleNamespace(
            id=record_id, patient_id=patient_id, is_confidential=False
        )

        for owner_flag in (False, True):
            ctx = _context(owner=owner_flag)
            enc_hist = AsyncMock(return_value=([], 0))
            with (
                patch(
                    "src.api.encounters.application.encounters_cases.transaction",
                    _fake_tx,
                ),
                patch(
                    "src.api.encounters.application.encounters_cases.clinical_read_scope",
                    AsyncMock(return_value=Ok(ctx)),
                ),
                patch(
                    "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
                    AsyncMock(return_value=declassified_enc),
                ),
                patch(
                    "src.api.encounters.application.encounters_cases.dao_encounter_histories.get_multi",
                    enc_hist,
                ),
                patch(
                    "src.api.encounters.application.encounters_cases.record_clinical_read",
                    AsyncMock(),
                ),
            ):
                res = await read_encounter_history(
                    SimpleNamespace(),
                    "tok",
                    ctx.account.id,
                    patient_id,
                    record_id,
                    VersionHistoryQuery(),
                )
            self.assertIsInstance(res, Ok)
            if owner_flag:
                assert enc_hist.await_args is not None
                self.assertNotIn(
                    "is_adolescent_confidential", enc_hist.await_args.kwargs["where"]
                )
            else:
                assert enc_hist.await_args is not None
                self.assertIs(
                    enc_hist.await_args.kwargs["where"]["is_adolescent_confidential"],
                    False,
                )

            note_hist = AsyncMock(return_value=([], 0))
            with (
                patch(
                    "src.api.clinical_records.application.notes_cases.transaction",
                    _fake_tx,
                ),
                patch(
                    "src.api.clinical_records.application.notes_cases.clinical_read_scope",
                    AsyncMock(return_value=Ok(ctx)),
                ),
                patch(
                    "src.api.clinical_records.application.notes_cases.dao_notes.get_by",
                    AsyncMock(return_value=declassified_enc),
                ),
                patch(
                    "src.api.clinical_records.application.notes_cases.dao_note_histories.get_multi",
                    note_hist,
                ),
                patch(
                    "src.api.clinical_records.application.notes_cases.record_clinical_read",
                    AsyncMock(),
                ),
            ):
                res_note = await read_note_history(
                    SimpleNamespace(),
                    "tok",
                    ctx.account.id,
                    patient_id,
                    record_id,
                    VersionHistoryQuery(),
                )
            self.assertIsInstance(res_note, Ok)
            if owner_flag:
                assert note_hist.await_args is not None
                self.assertNotIn(
                    "is_adolescent_confidential", note_hist.await_args.kwargs["where"]
                )
            else:
                assert note_hist.await_args is not None
                self.assertIs(
                    note_hist.await_args.kwargs["where"]["is_adolescent_confidential"],
                    False,
                )

            adol_hist = AsyncMock(return_value=([], 0))
            with (
                patch(
                    "src.api.clinical_records.application.pediatric_cases.transaction",
                    _fake_tx,
                ),
                patch(
                    "src.api.clinical_records.application.pediatric_cases.clinical_read_scope",
                    AsyncMock(return_value=Ok(ctx)),
                ),
                patch(
                    "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.get_by",
                    AsyncMock(return_value=declassified_adol),
                ),
                patch(
                    "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent_histories.get_multi",
                    adol_hist,
                ),
                patch(
                    "src.api.clinical_records.application.pediatric_cases.record_clinical_read",
                    AsyncMock(),
                ),
            ):
                res_adol = await read_pediatric_adolescent_history(
                    SimpleNamespace(),
                    "tok",
                    ctx.account.id,
                    patient_id,
                    record_id,
                    VersionHistoryQuery(),
                )
            self.assertIsInstance(res_adol, Ok)
            if owner_flag:
                assert adol_hist.await_args is not None
                self.assertNotIn(
                    "is_confidential", adol_hist.await_args.kwargs["where"]
                )
            else:
                assert adol_hist.await_args is not None
                self.assertIs(
                    adol_hist.await_args.kwargs["where"]["is_confidential"], False
                )

    async def test_non_clinical_owner_cursor_never_receives_confidential_clinical_changes(
        self,
    ):
        key = b"test-signing-key-for-owner-scope-only"
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        patient_id = uuid7()
        note_id = uuid7()
        owner = _context(owner=True)
        note_state = PatientNoteResponse(
            note_id=note_id,
            patient_id=patient_id,
            encounter_id=None,
            body="Privada",
            captured_at_local=None,
            is_adolescent_confidential=True,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        rows = [
            SimpleNamespace(
                sequence=7,
                group_id=uuid7(),
                operation_id=uuid7(),
                entity_type="patient_note",
                entity_key=str(note_id),
                entity_version=1,
                change_kind="upsert",
                audience="owner",
                projection_json=note_state.model_dump(mode="json", by_alias=True),
                previous_starts_at=None,
                previous_ends_at=None,
                accepted_at=now,
            )
        ]
        head = SimpleNamespace(
            last_sequence=7, retained_from_sequence=1, permission_epoch=1
        )

        with (
            patch("src.api.sync.application.download_cases.transaction", _fake_tx),
            patch(
                "src.api.sync.application.download_cases.authorized_context",
                AsyncMock(return_value=Ok((owner, head))),
            ),
            patch(
                "src.api.sync.application.download_cases.api_settings",
                SimpleNamespace(sync_signing_key=SecretStr(key.decode())),
            ),
            patch(
                "src.api.sync.application.download_cases.dao_heads.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.sync.application.download_cases.dao_changes.groups_after",
                AsyncMock(return_value=(rows, False)),
            ),
            patch(
                "src.api.sync.application.download_cases.record_control", AsyncMock()
            ),
        ):
            non_clinical = await read_changes(
                SimpleNamespace(),
                "tok",
                owner.account.id,
                _sync_cursor(owner, key, [], now),
            )
            clinical = await read_changes(
                SimpleNamespace(),
                "tok",
                owner.account.id,
                _sync_cursor(owner, key, ["notes"], now),
            )
        assert isinstance(non_clinical, Ok)
        self.assertEqual(non_clinical.value.groups, [])
        assert isinstance(clinical, Ok)
        self.assertEqual(len(clinical.value.groups), 1)

    async def test_encounter_validators_block_confidential_by_default(self):
        from src.api.encounters.application.encounters_cases import (
            encounter_for_record,
            valid_encounter_for_record,
        )

        patient_id = uuid7()
        enc_id = uuid7()
        conf_enc = SimpleNamespace(
            id=enc_id,
            patient_id=patient_id,
            record_status="valid",
            is_adolescent_confidential=True,
        )
        with patch(
            "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
            AsyncMock(return_value=conf_enc),
        ):
            self.assertFalse(
                await encounter_for_record(
                    SimpleNamespace(), uuid7(), patient_id, enc_id
                )
            )
            self.assertTrue(
                await encounter_for_record(
                    SimpleNamespace(),
                    uuid7(),
                    patient_id,
                    enc_id,
                    include_confidential=True,
                )
            )
            self.assertFalse(
                await valid_encounter_for_record(
                    SimpleNamespace(), uuid7(), patient_id, enc_id
                )
            )
            self.assertTrue(
                await valid_encounter_for_record(
                    SimpleNamespace(),
                    uuid7(),
                    patient_id,
                    enc_id,
                    include_confidential=True,
                )
            )

    async def test_no_version_oracle_auth_before_module_and_disabled_module_edits(self):
        from src.api.accounts.domain.errors import AccountRuleError
        from src.api.authorization.domain.errors import AccessDenied

        patient_id = uuid7()
        enc_id = uuid7()
        note_id = uuid7()
        adol_id = uuid7()
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)

        asst_no_mod = _context(owner=False, modules=["pediatrics"])
        owner_no_mod = _context(owner=True, modules=["pediatrics"])

        # Assistant with stale expected_version=0 gets AccessDenied, NOT VERSION_CONFLICT
        conf_enc = SimpleNamespace(
            id=enc_id,
            patient_id=patient_id,
            version=5,
            record_status="entered-in-error",
            is_adolescent_confidential=True,
        )
        conf_note = SimpleNamespace(
            id=note_id,
            patient_id=patient_id,
            version=4,
            record_status="entered-in-error",
            is_adolescent_confidential=True,
        )
        with patch(
            "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
            AsyncMock(return_value=conf_enc),
        ):
            res_enc = await apply_encounter_operation(
                SimpleNamespace(),
                asst_no_mod,
                "UpdatePatientEncounter",
                enc_id,
                0,
                UpdatePatientEncounterPayload(reason="probe"),
                uuid7(),
                None,
            )
            res_enc_inv = await apply_encounter_operation(
                SimpleNamespace(),
                asst_no_mod,
                "InvalidatePatientEncounter",
                enc_id,
                5,
                InvalidatePatientEncounterPayload(correction_reason="probe"),
                uuid7(),
                None,
            )
        assert isinstance(res_enc, Err)
        self.assertIsInstance(res_enc.error, AccessDenied)
        assert isinstance(res_enc.error, AccessDenied)
        assert isinstance(res_enc_inv, Err)
        self.assertIsInstance(res_enc_inv.error, AccessDenied)

        with patch(
            "src.api.clinical_records.application.notes_cases.dao_notes.get_by",
            AsyncMock(return_value=conf_note),
        ):
            res_note = await apply_note_operation(
                SimpleNamespace(),
                asst_no_mod,
                "UpdatePatientNote",
                note_id,
                0,
                UpdatePatientNotePayload(body="probe"),
                uuid7(),
            )
            res_note_inv = await apply_note_operation(
                SimpleNamespace(),
                asst_no_mod,
                "InvalidatePatientNote",
                note_id,
                4,
                InvalidatePatientNotePayload(correction_reason="probe"),
                uuid7(),
            )
        assert isinstance(res_note, Err)
        self.assertIsInstance(res_note.error, AccessDenied)
        assert isinstance(res_note.error, AccessDenied)
        assert isinstance(res_note_inv, Err)
        self.assertIsInstance(res_note_inv.error, AccessDenied)

        # Auth runs BEFORE module check on create
        with patch(
            "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
            AsyncMock(return_value=Empty),
        ):
            r1 = await apply_encounter_operation(
                SimpleNamespace(),
                asst_no_mod,
                "CreatePatientEncounter",
                uuid7(),
                0,
                CreatePatientEncounterPayload(
                    patient_id=patient_id,
                    attending_professional_id=uuid7(),
                    is_adolescent_confidential=True,
                ),
                uuid7(),
                None,
            )
        assert isinstance(r1, Err)
        self.assertIsInstance(r1.error, AccessDenied)

        with patch(
            "src.api.clinical_records.application.notes_cases.dao_notes.get_by",
            AsyncMock(return_value=Empty),
        ):
            r2 = await apply_note_operation(
                SimpleNamespace(),
                asst_no_mod,
                "CreatePatientNote",
                uuid7(),
                0,
                CreatePatientNotePayload(
                    patient_id=patient_id, body="x", is_adolescent_confidential=True
                ),
                uuid7(),
            )
        assert isinstance(r2, Err)
        self.assertIsInstance(r2.error, AccessDenied)

        r3 = await apply_pediatric_adolescent_operation(
            SimpleNamespace(),
            asst_no_mod,
            "RecordPediatricAdolescentAssessment",
            uuid7(),
            0,
            RecordPediatricAdolescentAssessmentPayload(
                patient_id=patient_id, assessed_at=now, is_confidential=True
            ),
            uuid7(),
        )
        assert isinstance(r3, Err)
        self.assertIsInstance(r3.error, AccessDenied)

        # Owner can update/declassify/invalidate existing adolescent assessment even with module disabled
        existing_adol = SimpleNamespace(
            id=adol_id,
            account_id=owner_no_mod.account.id,
            patient_id=patient_id,
            encounter_id=None,
            assessed_at=now,
            captured_at_local=None,
            is_confidential=True,
            tanner_breast_genital=None,
            tanner_pubic_hair=None,
            tanner_testicular_volume_ml=None,
            thelarche_age_years=None,
            pubarche_age_years=None,
            menarche_age_years=None,
            last_menstrual_period_date=None,
            menstrual_cycle_notes=None,
            headsss_home=None,
            headsss_education=None,
            headsss_activities=None,
            headsss_drugs=None,
            headsss_sexuality=None,
            headsss_suicide_mood=None,
            headsss_safety=None,
            summary_notes=None,
            record_status="valid",
            correction_reason=None,
            updated_by_user_id=owner_no_mod.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        with (
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.get_by",
                AsyncMock(return_value=existing_adol),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.project_pediatric_adolescent_assessment",
                AsyncMock(),
            ),
        ):
            upd_ok = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                owner_no_mod,
                "UpdatePediatricAdolescentAssessment",
                adol_id,
                1,
                UpdatePediatricAdolescentAssessmentPayload(summary_notes="Corregida"),
                uuid7(),
            )
            self.assertIsInstance(upd_ok, Ok)
            esc_err = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                owner_no_mod,
                "UpdatePediatricAdolescentAssessment",
                adol_id,
                2,
                UpdatePediatricAdolescentAssessmentPayload(is_confidential=False),
                uuid7(),
            )
            self.assertIsInstance(esc_err, Ok)
            # Now false -> true with module disabled MUST fail SPECIALTY_MODULE_DISABLED
            re_esc = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                owner_no_mod,
                "UpdatePediatricAdolescentAssessment",
                adol_id,
                3,
                UpdatePediatricAdolescentAssessmentPayload(is_confidential=True),
                uuid7(),
            )
            assert isinstance(re_esc, Err)
            self.assertIsInstance(re_esc.error, AccountRuleError)
            assert isinstance(re_esc.error, AccountRuleError)
            self.assertEqual(re_esc.error.code, "SPECIALTY_MODULE_DISABLED")

    async def test_remove_change_with_non_null_state_raises_dao_error(self):
        ctx = _context(owner=True)
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        note_id = uuid7()
        bad_state = PatientNoteResponse(
            note_id=note_id,
            patient_id=uuid7(),
            encounter_id=None,
            body="x",
            captured_at_local=None,
            is_adolescent_confidential=True,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=2,
        )
        effect = AccountEffect(
            state=bad_state,
            version=2,
            changes=[
                AccountChange(
                    "patient_note",
                    str(note_id),
                    bad_state,
                    2,
                    "clinical_notes",
                    change_kind="remove",
                )
            ],
            permission_changed=False,
        )
        head = SimpleNamespace(
            account_id=ctx.account.id,
            last_sequence=1,
            retained_from_sequence=1,
            permission_epoch=1,
        )
        env = OperationEnvelope.model_validate(
            {
                "operationId": str(uuid7()),
                "contractVersion": 1,
                "action": "UpdatePatientNote",
                "entityKey": str(note_id),
                "expectedVersion": 1,
                "payload": {"isAdolescentConfidential": True},
            }
        )
        with (
            patch("src.api.sync.application.operations_cases.transaction", _fake_tx),
            patch(
                "src.api.sync.application.operations_cases.authorized_context",
                AsyncMock(return_value=Ok((ctx, head))),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_heads.advance",
                AsyncMock(return_value=2),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.record",
                AsyncMock(),
            ),
            patch(
                "src.api.sync.application.operations_cases.record_operation",
                AsyncMock(),
            ),
            patch(
                "src.api.sync.application.operations_cases.apply_note_operation",
                AsyncMock(return_value=Ok(effect)),
            ),
            self.assertRaises(DAOError),
        ):
            await accept_operation(
                SimpleNamespace(), "tok", ctx.account.id, env, uuid7()
            )

    async def test_dao_compiled_sql_filters_confidential_rows(self):
        from sqlalchemy.dialects import postgresql

        from src.api.clinical_records.domain.notes import NoteQuery
        from src.api.clinical_records.domain.pediatric_development import PediatricQuery
        from src.api.clinical_records.repository.dao import (
            dao_clinical_timeline,
            dao_notes,
        )
        from src.api.clinical_records.repository.pediatric_dao import (
            dao_pediatric_adolescent,
        )
        from src.api.encounters.domain.encounters import EncounterQuery
        from src.api.encounters.repository.dao import dao_encounters

        captured: list[str] = []

        class _CaptureDB:
            async def scalar(self, stmt):
                captured.append(str(stmt.compile(dialect=postgresql.dialect())))
                return 0

            async def execute(self, stmt):
                captured.append(str(stmt.compile(dialect=postgresql.dialect())))
                return SimpleNamespace(scalar_one=lambda: 0)

            async def scalars(self, stmt):
                captured.append(str(stmt.compile(dialect=postgresql.dialect())))
                return []

        db = _CaptureDB()
        aid, pid = uuid7(), uuid7()
        await dao_encounters.valid_snapshot(db, aid, include_confidential=False)
        await dao_encounters.page(
            db, aid, pid, EncounterQuery(), include_confidential=False
        )
        await dao_encounters.latest_valid(db, aid, pid, include_confidential=False)
        await dao_notes.valid_snapshot(db, aid, include_confidential=False)
        await dao_notes.page(db, aid, pid, NoteQuery(), include_confidential=False)
        await dao_clinical_timeline.page(
            db,
            aid,
            pid,
            ["encounters", "notes"],
            ClinicalHistoryQuery(),
            include_confidential=False,
        )
        self.assertTrue(captured)
        for sql in captured:
            self.assertTrue(
                "is_adolescent_confidential IS false" in sql
                or "is_confidential IS false" in sql,
                f"Missing confidentiality filter in SQL: {sql}",
            )

        # PediatricAdolescentDAO passes is_confidential=False in where
        get_multi_mock = AsyncMock(return_value=([], 0))
        with patch.object(dao_pediatric_adolescent, "get_multi", get_multi_mock):
            await dao_pediatric_adolescent.valid_snapshot(
                db, aid, include_confidential=False
            )
            assert get_multi_mock.await_args is not None
            self.assertIs(
                get_multi_mock.await_args.kwargs["where"]["is_confidential"], False
            )
            await dao_pediatric_adolescent.page(
                db, aid, pid, PediatricQuery(), include_confidential=False
            )
            assert get_multi_mock.await_args is not None
            self.assertIs(
                get_multi_mock.await_args.kwargs["where"]["is_confidential"], False
            )

    def test_instant_sort_key_matches_sql_utc_microseconds(self):
        from datetime import timedelta, timezone

        from src.api.clinical_records.repository.dao import PatientClinicalTimelineDAO

        caracas = timezone(timedelta(hours=-4))
        dt = datetime(2026, 12, 21, 8, 0, 0, 0, tzinfo=caracas)
        self.assertEqual(
            PatientClinicalTimelineDAO._instant_sort_key(dt),
            "2026-12-21T12:00:00.000000+00:00",
        )

    def test_exported_openapi_pediatric_nullable_schemas(self):
        import json

        openapi_path = (
            Path(__file__).resolve().parents[1] / "contracts/api-v1/openapi.json"
        )
        schemas = json.loads(openapi_path.read_text(encoding="utf-8"))["components"][
            "schemas"
        ]

        def _allows_null(prop: dict) -> bool:
            return any(opt.get("type") == "null" for opt in prop.get("anyOf", []))

        for name in (
            "PediatricAdolescentAssessmentResponse",
            "PediatricAdolescentAssessmentHistoryResponse",
        ):
            props = schemas[name]["properties"]
            for field in (
                "capturedAtLocal",
                "thelarcheAgeYears",
                "pubarcheAgeYears",
                "menarcheAgeYears",
            ):
                self.assertTrue(
                    _allows_null(props[field]),
                    f"{name}.{field} must allow null: {props[field]}",
                )
        for name in (
            "PediatricPhysicalExamResponse",
            "PediatricPhysicalExamHistoryResponse",
        ):
            props = schemas[name]["properties"]
            self.assertTrue(
                _allows_null(props["capturedAtLocal"]),
                f"{name}.capturedAtLocal must allow null",
            )

    async def test_final_edge_cases_uuid_collision_auth_first_and_declassify_link_guard(
        self,
    ):
        from src.api.accounts.domain.errors import AccountRuleError
        from src.api.authorization.domain.errors import AccessDenied

        patient_id = uuid7()
        enc_id = uuid7()
        note_id = uuid7()
        adol_id = uuid7()
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        asst = _context(owner=False)
        owner = _context(owner=True)

        # 1. Create/Record UUID collision against confidential record -> AccessDenied (no version oracle)
        conf_enc = SimpleNamespace(
            id=enc_id,
            patient_id=patient_id,
            version=7,
            record_status="valid",
            is_adolescent_confidential=True,
        )
        conf_note = SimpleNamespace(
            id=note_id,
            patient_id=patient_id,
            version=5,
            record_status="valid",
            is_adolescent_confidential=True,
        )
        conf_adol = SimpleNamespace(
            id=adol_id,
            patient_id=patient_id,
            version=3,
            record_status="valid",
            is_confidential=True,
        )
        with patch(
            "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
            AsyncMock(return_value=conf_enc),
        ):
            c_enc = await apply_encounter_operation(
                SimpleNamespace(),
                asst,
                "CreatePatientEncounter",
                enc_id,
                0,
                CreatePatientEncounterPayload(
                    patient_id=patient_id,
                    attending_professional_id=uuid7(),
                    is_adolescent_confidential=False,
                ),
                uuid7(),
                None,
            )
        with patch(
            "src.api.clinical_records.application.notes_cases.dao_notes.get_by",
            AsyncMock(return_value=conf_note),
        ):
            c_note = await apply_note_operation(
                SimpleNamespace(),
                asst,
                "CreatePatientNote",
                note_id,
                0,
                CreatePatientNotePayload(
                    patient_id=patient_id,
                    body="probe",
                    is_adolescent_confidential=False,
                ),
                uuid7(),
            )
        with patch(
            "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.get_by",
            AsyncMock(return_value=conf_adol),
        ):
            c_adol = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                asst,
                "RecordPediatricAdolescentAssessment",
                adol_id,
                0,
                RecordPediatricAdolescentAssessmentPayload(
                    patient_id=patient_id, assessed_at=now, is_confidential=False
                ),
                uuid7(),
            )
        assert isinstance(c_enc, Err)
        self.assertIsInstance(c_enc.error, AccessDenied)
        assert isinstance(c_note, Err)
        self.assertIsInstance(c_note.error, AccessDenied)
        assert isinstance(c_adol, Err)
        self.assertIsInstance(c_adol.error, AccessDenied)

        # 2. Auth-first on Create*(expected_version=1) and Update*(is_confidential=True, expected_version=0) on non-confidential row
        pub_enc = SimpleNamespace(
            id=enc_id,
            patient_id=patient_id,
            version=2,
            record_status="entered-in-error",
            is_adolescent_confidential=False,
        )
        pub_note = SimpleNamespace(
            id=note_id,
            patient_id=patient_id,
            version=2,
            record_status="entered-in-error",
            is_adolescent_confidential=False,
        )
        pub_adol = SimpleNamespace(
            id=adol_id,
            patient_id=patient_id,
            version=2,
            record_status="entered-in-error",
            is_confidential=False,
        )
        with patch(
            "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
            AsyncMock(return_value=pub_enc),
        ):
            ce = await apply_encounter_operation(
                SimpleNamespace(),
                asst,
                "CreatePatientEncounter",
                uuid7(),
                1,
                CreatePatientEncounterPayload(
                    patient_id=patient_id,
                    attending_professional_id=uuid7(),
                    is_adolescent_confidential=True,
                ),
                uuid7(),
                None,
            )
            ue = await apply_encounter_operation(
                SimpleNamespace(),
                asst,
                "UpdatePatientEncounter",
                enc_id,
                0,
                UpdatePatientEncounterPayload(is_adolescent_confidential=True),
                uuid7(),
                None,
            )
        with patch(
            "src.api.clinical_records.application.notes_cases.dao_notes.get_by",
            AsyncMock(return_value=pub_note),
        ):
            cn = await apply_note_operation(
                SimpleNamespace(),
                asst,
                "CreatePatientNote",
                uuid7(),
                1,
                CreatePatientNotePayload(
                    patient_id=patient_id, body="x", is_adolescent_confidential=True
                ),
                uuid7(),
            )
            un = await apply_note_operation(
                SimpleNamespace(),
                asst,
                "UpdatePatientNote",
                note_id,
                0,
                UpdatePatientNotePayload(is_adolescent_confidential=True),
                uuid7(),
            )
        with patch(
            "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.get_by",
            AsyncMock(return_value=pub_adol),
        ):
            ua = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                asst,
                "UpdatePediatricAdolescentAssessment",
                adol_id,
                0,
                UpdatePediatricAdolescentAssessmentPayload(is_confidential=True),
                uuid7(),
            )
        for res in (ce, ue, cn, un, ua):
            assert isinstance(res, Err)
            self.assertIsInstance(res.error, AccessDenied)

        # 3. Declassifying note or adolescent assessment linked to a still-confidential encounter is blocked
        linked_note = SimpleNamespace(
            id=note_id,
            account_id=owner.account.id,
            patient_id=patient_id,
            encounter_id=enc_id,
            body="Privada",
            captured_at_local=None,
            is_adolescent_confidential=True,
            record_status="valid",
            correction_reason=None,
            updated_by_user_id=owner.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        linked_adol = SimpleNamespace(
            id=adol_id,
            account_id=owner.account.id,
            patient_id=patient_id,
            encounter_id=enc_id,
            assessed_at=now,
            captured_at_local=None,
            is_confidential=True,
            tanner_breast_genital=None,
            tanner_pubic_hair=None,
            tanner_testicular_volume_ml=None,
            thelarche_age_years=None,
            pubarche_age_years=None,
            menarche_age_years=None,
            last_menstrual_period_date=None,
            menstrual_cycle_notes=None,
            headsss_home=None,
            headsss_education=None,
            headsss_activities=None,
            headsss_drugs=None,
            headsss_sexuality=None,
            headsss_suicide_mood=None,
            headsss_safety=None,
            summary_notes=None,
            record_status="valid",
            correction_reason=None,
            updated_by_user_id=owner.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        with (
            patch(
                "src.api.clinical_records.application.notes_cases.dao_notes.get_by",
                AsyncMock(return_value=linked_note),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.encounter_for_record",
                AsyncMock(return_value=False),
            ),
        ):
            d_note = await apply_note_operation(
                SimpleNamespace(),
                owner,
                "UpdatePatientNote",
                note_id,
                1,
                UpdatePatientNotePayload(is_adolescent_confidential=False),
                uuid7(),
            )
        with (
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.get_by",
                AsyncMock(return_value=linked_adol),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.encounter_for_record",
                AsyncMock(return_value=False),
            ),
        ):
            d_adol = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                owner,
                "UpdatePediatricAdolescentAssessment",
                adol_id,
                1,
                UpdatePediatricAdolescentAssessmentPayload(is_confidential=False),
                uuid7(),
            )
        assert isinstance(d_note, Err)
        self.assertIsInstance(d_note.error, AccountRuleError)
        assert isinstance(d_note.error, AccountRuleError)
        self.assertEqual(d_note.error.code, "INVALID_STATE_TRANSITION")
        assert isinstance(d_adol, Err)
        self.assertIsInstance(d_adol.error, AccountRuleError)
        assert isinstance(d_adol.error, AccountRuleError)
        self.assertEqual(d_adol.error.code, "INVALID_STATE_TRANSITION")

        # Same declassification succeeds once the linked encounter is non-confidential
        with (
            patch(
                "src.api.clinical_records.application.notes_cases.dao_notes.get_by",
                AsyncMock(return_value=linked_note),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.encounter_for_record",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.dao_notes.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.dao_note_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.project_note",
                AsyncMock(),
            ),
        ):
            d_note_ok = await apply_note_operation(
                SimpleNamespace(),
                owner,
                "UpdatePatientNote",
                note_id,
                1,
                UpdatePatientNotePayload(is_adolescent_confidential=False),
                uuid7(),
            )
        self.assertIsInstance(d_note_ok, Ok)

    async def test_t14_escalation_o5_profile_bookable_assistant_guard_and_receipt(self):
        from src.api.accounts.domain.errors import AccountRuleError
        from src.api.authorization.domain.errors import AccessDenied
        from src.api.patients.application.patients_cases import profile_bookable
        from src.api.sync.application.operations_cases import get_operation
        from src.api.sync.domain.operations import OperationResult

        now = datetime(2025, 6, 15, 12, 0, tzinfo=UTC)
        patient_id = uuid7()
        enc_id = uuid7()
        adol_id = uuid7()
        op_id = uuid7()
        owner = _context(owner=True)
        asst_no_adol = _context(owner=False, modules=["pediatrics"])

        # 1. D58 / O5: escalating encounter false -> true with linked non-confidential children -> 409 INVALID_STATE_TRANSITION
        pub_enc = SimpleNamespace(
            id=enc_id,
            account_id=owner.account.id,
            patient_id=patient_id,
            appointment_id=None,
            attending_professional_id=uuid7(),
            assistant_user_id=None,
            occurred_at=now,
            ended_at=None,
            captured_at_local=None,
            reason="Control",
            reason_source_type="professional",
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
            is_adolescent_confidential=False,
            record_status="valid",
            correction_reason=None,
            created_by_user_id=owner.actor.user_id,
            updated_by_user_id=owner.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        with (
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
                AsyncMock(return_value=pub_enc),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.linked_non_confidential_child_types",
                AsyncMock(
                    return_value=[
                        "patient_notes",
                        "patient_immunizations",
                        "clinical_documents",
                    ]
                ),
            ),
        ):
            esc_blocked = await apply_encounter_operation(
                SimpleNamespace(),
                owner,
                "UpdatePatientEncounter",
                enc_id,
                1,
                UpdatePatientEncounterPayload(is_adolescent_confidential=True),
                uuid7(),
                None,
                extra_linked_child_checker=AsyncMock(return_value=["patient_charges"]),
            )
        assert isinstance(esc_blocked, Err)
        self.assertIsInstance(esc_blocked.error, AccountRuleError)
        assert isinstance(esc_blocked.error, AccountRuleError)
        self.assertEqual(esc_blocked.error.code, "INVALID_STATE_TRANSITION")
        self.assertEqual(esc_blocked.error.version, 1)
        self.assertEqual(
            esc_blocked.error.details,
            (
                ("linkedChildren", "patient_notes"),
                ("linkedChildren", "patient_immunizations"),
                ("linkedChildren", "clinical_documents"),
                ("linkedChildren", "patient_charges"),
            ),
        )
        # Verify operation_result forwards details into ApiError.details
        from src.api.sync.application.operations_cases import operation_result

        res_err = operation_result(
            uuid7(),
            uuid7(),
            "rejected",
            esc_blocked.error.code,
            version=esc_blocked.error.version,
            details=esc_blocked.error.details,
        )
        assert res_err.error is not None
        assert res_err.error.details is not None
        self.assertEqual(
            [d.code for d in res_err.error.details],
            [
                "patient_notes",
                "patient_immunizations",
                "clinical_documents",
                "patient_charges",
            ],
        )

        # Succeeds when zero linked non-confidential children remain
        with (
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
                AsyncMock(return_value=pub_enc),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.linked_non_confidential_child_types",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.record_history",
                AsyncMock(),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.project_encounter",
                AsyncMock(),
            ),
        ):
            esc_ok = await apply_encounter_operation(
                SimpleNamespace(),
                owner,
                "UpdatePatientEncounter",
                enc_id,
                1,
                UpdatePatientEncounterPayload(is_adolescent_confidential=True),
                uuid7(),
                None,
            )
        self.assertIsInstance(esc_ok, Ok)

        # 2. AUD-31: minor (<18) with own_document and NO responsible guardian is NOT bookable
        minor_profile = SimpleNamespace(
            full_name="Adolescente Demo",
            birth_date=date(2010, 1, 1),
            identification_basis="own_document",
            phone="4121234567",
            phone_code="+58",
            is_minor_on=lambda today: (today - date(2010, 1, 1)).days < 18 * 365,
        )
        with (
            patch(
                "src.api.patients.application.patients_cases._has_valid_responsible",
                AsyncMock(return_value=False),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_patients.local_date",
                AsyncMock(return_value=date(2025, 6, 15)),
            ),
        ):
            bookable = await profile_bookable(
                SimpleNamespace(), owner, minor_profile, now
            )
        self.assertFalse(bookable)

        # 3. AUD-33: assistant blocked from updating/invalidating non-confidential adolescent assessment when module disabled
        pub_adol = SimpleNamespace(
            id=adol_id,
            account_id=asst_no_adol.account.id,
            patient_id=patient_id,
            encounter_id=None,
            is_confidential=False,
            version=1,
            record_status="valid",
        )
        with patch(
            "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.get_by",
            AsyncMock(return_value=pub_adol),
        ):
            asst_blocked = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                asst_no_adol,
                "UpdatePediatricAdolescentAssessment",
                adol_id,
                1,
                UpdatePediatricAdolescentAssessmentPayload(summary_notes="edit"),
                uuid7(),
            )
            asst_inv_blocked = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                asst_no_adol,
                "InvalidatePediatricAdolescentAssessment",
                adol_id,
                1,
                InvalidatePediatricAdolescentAssessmentPayload(correction_reason="err"),
                uuid7(),
            )
        assert isinstance(asst_blocked, Err)
        self.assertIsInstance(asst_blocked.error, AccountRuleError)
        assert isinstance(asst_blocked.error, AccountRuleError)
        self.assertEqual(asst_blocked.error.code, "SPECIALTY_MODULE_DISABLED")
        assert isinstance(asst_inv_blocked, Err)
        self.assertIsInstance(asst_inv_blocked.error, AccountRuleError)
        assert isinstance(asst_inv_blocked.error, AccountRuleError)
        self.assertEqual(asst_inv_blocked.error.code, "SPECIALTY_MODULE_DISABLED")

        # 4. AUD-63: get_operation denies non-owner access to a confidential receipt
        conf_state = PatientEncounterResponse(
            encounter_id=enc_id,
            patient_id=patient_id,
            appointment_id=None,
            attending_professional_id=pub_enc.attending_professional_id,
            assistant_user_id=None,
            occurred_at=now,
            ended_at=None,
            captured_at_local=None,
            reason="Control confidencial",
            reason_source_type="professional",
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
            is_adolescent_confidential=True,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        conf_receipt = SimpleNamespace(
            entity_key=str(enc_id),
            result_expires_at=now + timedelta(days=30),
            result_json=OperationResult(
                operation_id=op_id,
                status="accepted",
                entity_version=1,
                state=conf_state,
                error=None,
            ).model_dump(mode="json", by_alias=True),
        )
        with (
            patch("src.api.sync.application.operations_cases.transaction", _fake_tx),
            patch(
                "src.api.sync.application.operations_cases.authorized_context",
                AsyncMock(return_value=Ok((asst_no_adol, SimpleNamespace()))),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.get_scope",
                AsyncMock(return_value=("CreatePatientEncounter", "encounters")),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.get_by",
                AsyncMock(return_value=conf_receipt),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                AsyncMock(return_value=now),
            ),
        ):
            rec_res = await get_operation(
                SimpleNamespace(), "tok", asst_no_adol.account.id, op_id
            )
        assert isinstance(rec_res, Err)
        self.assertIsInstance(rec_res.error, AccessDenied)


if __name__ == "__main__":
    unittest.main()
