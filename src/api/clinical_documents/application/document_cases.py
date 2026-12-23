from __future__ import annotations

import hashlib
import secrets
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from src.api.accounts.application.accounts_cases import account_context
from src.api.accounts.application.management_cases import (
    account_professional,
    own_professional,
)
from src.api.accounts.domain.accounts import (
    AccountContext,
    has_dentistry_module,
    has_pediatrics_module,
)
from src.api.accounts.domain.errors import AccountNotFound
from src.api.appointments.application.appointments_cases import encounter_appointment
from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.application.authorization_cases import authenticate
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.clinical_documents.application.snapshot_cases import (
    build_account_header_snapshot,
    build_guardian_snapshot,
    build_patient_snapshot,
    build_professional_snapshot,
    build_vaccination_snapshot,
    derive_document_qr_token,
)
from src.api.clinical_documents.domain.diagnostic_orders import (
    DiagnosticOrderItemInput,
    DiagnosticOrderItemResponse,
)
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    ClinicalDocumentArtifactResponse,
    ClinicalDocumentHistoryResponse,
    ClinicalDocumentQuery,
    ClinicalDocumentResponse,
    CopyKind,
    CreateDiagnosticOrderDraftPayload,
    CreateInformedConsentDraftPayload,
    CreateParentGuidanceDraftPayload,
    CreatePrescriptionDraftPayload,
    CreateVaccinationCertificateDraftPayload,
    DocumentEventKind,
    DocumentStatus,
    DocumentType,
    EmitClinicalDocumentPayload,
    GuardianSnapshot,
    PatientSnapshot,
    ProfessionalSnapshot,
    UpdateDiagnosticOrderDraftPayload,
    UpdateInformedConsentDraftPayload,
    UpdateParentGuidanceDraftPayload,
    UpdatePrescriptionDraftPayload,
    UpdateVaccinationCertificateDraftPayload,
    VaccinationSnapshot,
    can_edit_draft,
    can_emit,
    format_document_number,
)
from src.api.clinical_documents.domain.errors import (
    ClinicalDocumentNotFound,
    ClinicalDocumentRuleError,
)
from src.api.clinical_documents.domain.prescriptions import (
    PrescriptionItemInput,
    PrescriptionItemResponse,
)
from src.api.clinical_documents.repository import (
    ClinicalDocument,
    ClinicalDocumentArtifact,
    ClinicalDocumentArtifactDAO,
    ClinicalDocumentDAO,
    ClinicalDocumentHistory,
    ClinicalDocumentHistoryDAO,
    ClinicalDocumentSequence,
    ClinicalDocumentSequenceDAO,
    DiagnosticOrderItem,
    DiagnosticOrderItemDAO,
    PrescriptionItem,
    PrescriptionItemDAO,
)
from src.api.clinical_records.application.immunizations_cases import (
    default_schedule_profile_for_account,
)
from src.api.clinical_records.application.timeline_cases import project_stage3_entry
from src.api.encounters.application.encounters_cases import encounter_for_record
from src.api.patients.application.patients_cases import (
    clinical_date,
    clinical_patient,
    clinical_server_time,
    lock_clinical_patient,
)
from src.api.authorization.domain.errors import AccessDenied
from src.core import Err, Ok, Result
from src.core.constants import CLINICAL_DOCUMENT_TEMPLATE_VERSION
from src.core.db import transaction
from src.core.schema import PageQuery, PaginatedResponse
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

dao_documents = ClinicalDocumentDAO(ClinicalDocument)
dao_rx_items = PrescriptionItemDAO(PrescriptionItem)
dao_order_items = DiagnosticOrderItemDAO(DiagnosticOrderItem)
dao_histories = ClinicalDocumentHistoryDAO(ClinicalDocumentHistory)
dao_sequences = ClinicalDocumentSequenceDAO(ClinicalDocumentSequence)
dao_artifacts = ClinicalDocumentArtifactDAO(ClinicalDocumentArtifact)


def _document_type(value: str) -> DocumentType:
    if value == "prescription":
        return "prescription"
    if value == "diagnostic_order":
        return "diagnostic_order"
    if value == "parent_guidance":
        return "parent_guidance"
    if value == "informed_consent":
        return "informed_consent"
    if value == "vaccination_certificate":
        return "vaccination_certificate"
    raise ValueError(f"Unsupported document_type: {value}")


def _document_status(value: str) -> DocumentStatus:
    if value == "draft":
        return "draft"
    if value == "issued":
        return "issued"
    if value == "superseded":
        return "superseded"
    if value == "voided":
        return "voided"
    raise ValueError(f"Unsupported document status: {value}")


def _can_read(context: AccountContext) -> bool:
    return context.owner or context.clinical_document_permissions.granted(
        "clinical_documents_read"
    )


def _can_draft(context: AccountContext) -> bool:
    return context.owner or context.clinical_document_permissions.granted(
        "clinical_documents_draft"
    )


def _can_emit(context: AccountContext) -> bool:
    return context.owner


async def _validate_links(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    appointment_id: UUID | None,
    encounter_id: UUID | None,
    *,
    lock_patient: bool = False,
) -> Result[None, ClinicalDocumentNotFound]:
    patient = (
        await lock_clinical_patient(db, account_id, patient_id)
        if lock_patient
        else await clinical_patient(db, account_id, patient_id)
    )
    if patient is Empty:
        return Err(ClinicalDocumentNotFound())
    if not await encounter_appointment(db, account_id, patient_id, appointment_id):
        return Err(ClinicalDocumentNotFound())
    if not await encounter_for_record(db, account_id, patient_id, encounter_id):
        return Err(ClinicalDocumentNotFound())
    return Ok(None)


def _build_rx_item_rows(
    account_id: UUID,
    document_id: UUID,
    items: list[PrescriptionItemInput],
) -> list[PrescriptionItem]:
    return [
        PrescriptionItem(
            id=uuid7(),
            account_id=account_id,
            document_id=document_id,
            document_type="prescription",
            position=index,
            medication_name=item.medication_name,
            strength=item.strength,
            dosage_form=item.dosage_form,
            dosage_instructions=item.dosage_instructions,
            route=item.route,
            frequency=item.frequency,
            duration=item.duration,
            quantity=item.quantity,
            item_notes=item.item_notes,
            weight_kg_basis=item.weight_kg_basis,
            mg_per_kg_basis=item.mg_per_kg_basis,
            dose_basis_mode=item.dose_basis_mode,
            schedule_kind=item.schedule_kind,
            condition_text=item.condition_text,
            bottles_count=item.bottles_count,
        )
        for index, item in enumerate(items, start=1)
    ]


def _build_order_item_rows(
    account_id: UUID,
    document_id: UUID,
    items: list[DiagnosticOrderItemInput],
) -> list[DiagnosticOrderItem]:
    return [
        DiagnosticOrderItem(
            id=uuid7(),
            account_id=account_id,
            document_id=document_id,
            document_type="diagnostic_order",
            position=index,
            exam_name=item.exam_name,
            item_notes=item.item_notes,
        )
        for index, item in enumerate(items, start=1)
    ]


def _to_response(
    doc: ClinicalDocument,
    rx_items: list[PrescriptionItem],
    order_items: list[DiagnosticOrderItem],
    artifacts: list[ClinicalDocumentArtifact],
) -> ClinicalDocumentResponse:
    header_snapshot = (
        AccountHeaderSnapshot.model_validate(doc.header_snapshot_json)
        if doc.header_snapshot_json is not None
        else None
    )
    professional_snapshot = (
        ProfessionalSnapshot.model_validate(doc.professional_snapshot_json)
        if doc.professional_snapshot_json is not None
        else None
    )
    patient_snapshot = (
        PatientSnapshot.model_validate(doc.patient_snapshot_json)
        if doc.patient_snapshot_json is not None
        else None
    )
    raw_guardian = getattr(doc, "guardian_snapshot_json", None)
    guardian_snapshot = (
        GuardianSnapshot.model_validate(raw_guardian)
        if raw_guardian is not None
        else None
    )
    raw_vaccination = getattr(doc, "vaccination_snapshot_json", None)
    vaccination_snapshot = (
        VaccinationSnapshot.model_validate(raw_vaccination)
        if raw_vaccination is not None
        else None
    )
    return ClinicalDocumentResponse(
        id=doc.id,
        account_id=doc.account_id,
        patient_id=doc.patient_id,
        document_type=_document_type(doc.document_type),
        status=_document_status(doc.status),
        appointment_id=doc.appointment_id,
        encounter_id=doc.encounter_id,
        professional_id=doc.professional_id,
        draft_author_user_id=doc.draft_author_user_id,
        issued_by_user_id=doc.issued_by_user_id,
        document_number=doc.document_number,
        issued_at=doc.issued_at,
        issued_date=doc.issued_date,
        issued_time_zone=doc.issued_time_zone,
        general_instructions=doc.general_instructions,
        safety_netting_notes=getattr(doc, "safety_netting_notes", None),
        anticipatory_guidance_notes=getattr(doc, "anticipatory_guidance_notes", None),
        clinical_reason=doc.clinical_reason,
        procedure_name=getattr(doc, "procedure_name", None),
        teeth_fdi=getattr(doc, "teeth_fdi", None),
        specific_risks=getattr(doc, "specific_risks", None),
        alternatives_discussed=getattr(doc, "alternatives_discussed", None),
        header_snapshot=header_snapshot,
        professional_snapshot=professional_snapshot,
        patient_snapshot=patient_snapshot,
        schedule_profile=getattr(doc, "schedule_profile", None),
        guardian_snapshot=guardian_snapshot,
        vaccination_snapshot=vaccination_snapshot,
        template_version=doc.template_version,
        supersedes_document_id=doc.supersedes_document_id,
        superseded_by_document_id=doc.superseded_by_document_id,
        voided_at=doc.voided_at,
        void_reason=doc.void_reason,
        prescription_items=[
            PrescriptionItemResponse.model_validate(item) for item in rx_items
        ],
        diagnostic_order_items=[
            DiagnosticOrderItemResponse.model_validate(item) for item in order_items
        ],
        artifacts=[
            ClinicalDocumentArtifactResponse.model_validate(item) for item in artifacts
        ],
        created_at=doc.created_at,
        updated_at=doc.updated_at,
        version=doc.version,
    )


async def _record_history(
    db: AsyncSession,
    doc: ClinicalDocument,
    *,
    event_kind: DocumentEventKind,
    actor_user_id: UUID,
    operation_id: UUID | None,
    state: ClinicalDocumentResponse,
    occurred_at: datetime,
    reason: str | None = None,
) -> None:
    await dao_histories.add(
        db,
        ClinicalDocumentHistory(
            id=uuid7(),
            account_id=doc.account_id,
            document_id=doc.id,
            version=doc.version,
            event_kind=event_kind,
            actor_user_id=actor_user_id,
            operation_id=operation_id,
            snapshot_json=state.model_dump(mode="json", by_alias=True),
            reason=reason,
            occurred_at=occurred_at,
        ),
    )


async def create_prescription_draft(
    db: AsyncSession,
    context: AccountContext,
    payload: CreatePrescriptionDraftPayload,
    *,
    document_id: UUID | None = None,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_draft(context):
        return Err(AccessDenied())
    links = await _validate_links(
        db,
        context.account.id,
        payload.patient_id,
        payload.appointment_id,
        payload.encounter_id,
        lock_patient=True,
    )
    if isinstance(links, Err):
        return links
    if document_id is not None:
        existing = await dao_documents.get_for_account(db, context.account.id, document_id)
        if existing is not None:
            return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", existing.version))

    now = await clinical_server_time(db)
    doc_id = document_id or uuid7()
    doc = ClinicalDocument(
        id=doc_id,
        account_id=context.account.id,
        patient_id=payload.patient_id,
        document_type="prescription",
        status="draft",
        appointment_id=payload.appointment_id,
        encounter_id=payload.encounter_id,
        draft_author_user_id=context.actor.user_id,
        general_instructions=payload.general_instructions,
        safety_netting_notes=payload.safety_netting_notes,
        anticipatory_guidance_notes=payload.anticipatory_guidance_notes,
        template_version=CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        created_at=now,
        updated_at=now,
        version=1,
    )
    await dao_documents.add(db, doc)
    items = _build_rx_item_rows(context.account.id, doc_id, payload.items)
    await dao_rx_items.replace_for_document(db, context.account.id, doc_id, items)
    state = _to_response(doc, items, [], [])
    await _record_history(
        db,
        doc,
        event_kind="created",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=state,
        occurred_at=now,
    )
    return Ok(state)


async def update_prescription_draft(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
    expected_version: int,
    payload: UpdatePrescriptionDraftPayload,
    *,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_draft(context):
        return Err(AccessDenied())
    doc = await dao_documents.get_for_account_update(db, context.account.id, document_id)
    if doc is None or doc.document_type != "prescription":
        return Err(ClinicalDocumentNotFound())
    if not can_edit_draft(_document_status(doc.status)):
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_EDITABLE", doc.version))
    if doc.version != expected_version:
        return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", doc.version))
    fields = payload.model_fields_set
    new_appointment_id = (
        payload.appointment_id if "appointment_id" in fields else doc.appointment_id
    )
    new_encounter_id = (
        payload.encounter_id if "encounter_id" in fields else doc.encounter_id
    )
    new_instructions = (
        payload.general_instructions
        if "general_instructions" in fields
        else doc.general_instructions
    )
    new_safety_netting = (
        payload.safety_netting_notes
        if "safety_netting_notes" in fields
        else getattr(doc, "safety_netting_notes", None)
    )
    new_anticipatory = (
        payload.anticipatory_guidance_notes
        if "anticipatory_guidance_notes" in fields
        else getattr(doc, "anticipatory_guidance_notes", None)
    )
    existing_items = await dao_rx_items.list_for_document(db, context.account.id, doc.id)
    items_unchanged = payload.items is None or [
        (
            item.medication_name,
            item.strength,
            item.dosage_form,
            item.dosage_instructions,
            item.route,
            item.frequency,
            item.duration,
            item.quantity,
            item.item_notes,
            getattr(item, "weight_kg_basis", None),
            getattr(item, "mg_per_kg_basis", None),
            getattr(item, "dose_basis_mode", "per_day"),
            getattr(item, "schedule_kind", "fixed"),
            getattr(item, "condition_text", None),
            getattr(item, "bottles_count", None),
        )
        for item in existing_items
    ] == [
        (
            item.medication_name,
            item.strength,
            item.dosage_form,
            item.dosage_instructions,
            item.route,
            item.frequency,
            item.duration,
            item.quantity,
            item.item_notes,
            item.weight_kg_basis,
            item.mg_per_kg_basis,
            item.dose_basis_mode,
            item.schedule_kind,
            item.condition_text,
            item.bottles_count,
        )
        for item in payload.items
    ]
    if (
        new_appointment_id == doc.appointment_id
        and new_encounter_id == doc.encounter_id
        and new_instructions == doc.general_instructions
        and new_safety_netting == getattr(doc, "safety_netting_notes", None)
        and new_anticipatory == getattr(doc, "anticipatory_guidance_notes", None)
        and items_unchanged
    ):
        return Err(ClinicalDocumentRuleError("NO_CHANGES", doc.version))

    links = await _validate_links(
        db, context.account.id, doc.patient_id, new_appointment_id, new_encounter_id
    )
    if isinstance(links, Err):
        return links

    now = await clinical_server_time(db)
    doc.appointment_id = new_appointment_id
    doc.encounter_id = new_encounter_id
    doc.general_instructions = new_instructions
    doc.safety_netting_notes = new_safety_netting
    doc.anticipatory_guidance_notes = new_anticipatory
    doc.updated_at = now
    doc.version += 1
    await dao_documents.flush(db)

    if payload.items is not None:
        items = _build_rx_item_rows(context.account.id, doc.id, payload.items)
        await dao_rx_items.replace_for_document(db, context.account.id, doc.id, items)
    else:
        items = existing_items

    state = _to_response(doc, items, [], [])
    await _record_history(
        db,
        doc,
        event_kind="updated",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=state,
        occurred_at=now,
    )
    return Ok(state)


async def create_diagnostic_order_draft(
    db: AsyncSession,
    context: AccountContext,
    payload: CreateDiagnosticOrderDraftPayload,
    *,
    document_id: UUID | None = None,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_draft(context):
        return Err(AccessDenied())
    links = await _validate_links(
        db,
        context.account.id,
        payload.patient_id,
        payload.appointment_id,
        payload.encounter_id,
        lock_patient=True,
    )
    if isinstance(links, Err):
        return links
    if document_id is not None:
        existing = await dao_documents.get_for_account(db, context.account.id, document_id)
        if existing is not None:
            return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", existing.version))

    now = await clinical_server_time(db)
    doc_id = document_id or uuid7()
    doc = ClinicalDocument(
        id=doc_id,
        account_id=context.account.id,
        patient_id=payload.patient_id,
        document_type="diagnostic_order",
        status="draft",
        appointment_id=payload.appointment_id,
        encounter_id=payload.encounter_id,
        draft_author_user_id=context.actor.user_id,
        clinical_reason=payload.clinical_reason,
        general_instructions=payload.general_instructions,
        template_version=CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        created_at=now,
        updated_at=now,
        version=1,
    )
    await dao_documents.add(db, doc)
    items = _build_order_item_rows(context.account.id, doc_id, payload.items)
    await dao_order_items.replace_for_document(db, context.account.id, doc_id, items)
    state = _to_response(doc, [], items, [])
    await _record_history(
        db,
        doc,
        event_kind="created",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=state,
        occurred_at=now,
    )
    return Ok(state)


async def update_diagnostic_order_draft(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
    expected_version: int,
    payload: UpdateDiagnosticOrderDraftPayload,
    *,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_draft(context):
        return Err(AccessDenied())
    doc = await dao_documents.get_for_account_update(db, context.account.id, document_id)
    if doc is None or doc.document_type != "diagnostic_order":
        return Err(ClinicalDocumentNotFound())
    if not can_edit_draft(_document_status(doc.status)):
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_EDITABLE", doc.version))
    if doc.version != expected_version:
        return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", doc.version))
    fields = payload.model_fields_set
    new_appointment_id = (
        payload.appointment_id if "appointment_id" in fields else doc.appointment_id
    )
    new_encounter_id = (
        payload.encounter_id if "encounter_id" in fields else doc.encounter_id
    )
    new_reason = (
        payload.clinical_reason
        if payload.clinical_reason is not None
        else doc.clinical_reason
    )
    new_instructions = (
        payload.general_instructions
        if "general_instructions" in fields
        else doc.general_instructions
    )
    existing_items = await dao_order_items.list_for_document(
        db, context.account.id, doc.id
    )
    items_unchanged = payload.items is None or [
        (item.exam_name, item.item_notes) for item in existing_items
    ] == [(item.exam_name, item.item_notes) for item in payload.items]
    if (
        new_appointment_id == doc.appointment_id
        and new_encounter_id == doc.encounter_id
        and new_reason == doc.clinical_reason
        and new_instructions == doc.general_instructions
        and items_unchanged
    ):
        return Err(ClinicalDocumentRuleError("NO_CHANGES", doc.version))

    links = await _validate_links(
        db, context.account.id, doc.patient_id, new_appointment_id, new_encounter_id
    )
    if isinstance(links, Err):
        return links

    now = await clinical_server_time(db)
    doc.appointment_id = new_appointment_id
    doc.encounter_id = new_encounter_id
    doc.clinical_reason = new_reason
    doc.general_instructions = new_instructions
    doc.updated_at = now
    doc.version += 1
    await dao_documents.flush(db)

    if payload.items is not None:
        items = _build_order_item_rows(context.account.id, doc.id, payload.items)
        await dao_order_items.replace_for_document(
            db, context.account.id, doc.id, items
        )
    else:
        items = existing_items

    state = _to_response(doc, [], items, [])
    await _record_history(
        db,
        doc,
        event_kind="updated",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=state,
        occurred_at=now,
    )
    return Ok(state)


async def create_informed_consent_draft(
    db: AsyncSession,
    context: AccountContext,
    payload: CreateInformedConsentDraftPayload,
    *,
    document_id: UUID | None = None,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_draft(context) or not has_dentistry_module(context):
        return Err(AccessDenied())
    links = await _validate_links(
        db,
        context.account.id,
        payload.patient_id,
        payload.appointment_id,
        payload.encounter_id,
        lock_patient=True,
    )
    if isinstance(links, Err):
        return links
    if document_id is not None:
        existing = await dao_documents.get_for_account(db, context.account.id, document_id)
        if existing is not None:
            return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", existing.version))

    now = await clinical_server_time(db)
    doc_id = document_id or uuid7()
    doc = ClinicalDocument(
        id=doc_id,
        account_id=context.account.id,
        patient_id=payload.patient_id,
        document_type="informed_consent",
        status="draft",
        appointment_id=payload.appointment_id,
        encounter_id=payload.encounter_id,
        draft_author_user_id=context.actor.user_id,
        procedure_name=payload.procedure_name,
        teeth_fdi=payload.teeth_fdi,
        specific_risks=payload.specific_risks,
        alternatives_discussed=payload.alternatives_discussed,
        general_instructions=payload.general_instructions,
        template_version=CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        created_at=now,
        updated_at=now,
        version=1,
    )
    await dao_documents.add(db, doc)
    state = _to_response(doc, [], [], [])
    await _record_history(
        db,
        doc,
        event_kind="created",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=state,
        occurred_at=now,
    )
    return Ok(state)


async def update_informed_consent_draft(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
    expected_version: int,
    payload: UpdateInformedConsentDraftPayload,
    *,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_draft(context) or not has_dentistry_module(context):
        return Err(AccessDenied())
    doc = await dao_documents.get_for_account_update(db, context.account.id, document_id)
    if doc is None or doc.document_type != "informed_consent":
        return Err(ClinicalDocumentNotFound())
    if not can_edit_draft(_document_status(doc.status)):
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_EDITABLE", doc.version))
    if doc.version != expected_version:
        return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", doc.version))
    fields = payload.model_fields_set
    new_appointment_id = (
        payload.appointment_id if "appointment_id" in fields else doc.appointment_id
    )
    new_encounter_id = (
        payload.encounter_id if "encounter_id" in fields else doc.encounter_id
    )
    new_procedure = (
        payload.procedure_name
        if "procedure_name" in fields and payload.procedure_name is not None
        else getattr(doc, "procedure_name", None)
    )
    new_teeth = (
        payload.teeth_fdi
        if "teeth_fdi" in fields
        else getattr(doc, "teeth_fdi", None)
    )
    new_risks = (
        payload.specific_risks
        if "specific_risks" in fields and payload.specific_risks is not None
        else getattr(doc, "specific_risks", None)
    )
    new_alternatives = (
        payload.alternatives_discussed
        if "alternatives_discussed" in fields
        else getattr(doc, "alternatives_discussed", None)
    )
    new_instructions = (
        payload.general_instructions
        if "general_instructions" in fields
        else doc.general_instructions
    )
    if (
        new_appointment_id == doc.appointment_id
        and new_encounter_id == doc.encounter_id
        and new_procedure == getattr(doc, "procedure_name", None)
        and new_teeth == getattr(doc, "teeth_fdi", None)
        and new_risks == getattr(doc, "specific_risks", None)
        and new_alternatives == getattr(doc, "alternatives_discussed", None)
        and new_instructions == doc.general_instructions
    ):
        return Err(ClinicalDocumentRuleError("NO_CHANGES", doc.version))

    links = await _validate_links(
        db, context.account.id, doc.patient_id, new_appointment_id, new_encounter_id
    )
    if isinstance(links, Err):
        return links

    now = await clinical_server_time(db)
    doc.appointment_id = new_appointment_id
    doc.encounter_id = new_encounter_id
    doc.procedure_name = new_procedure
    doc.teeth_fdi = new_teeth
    doc.specific_risks = new_risks
    doc.alternatives_discussed = new_alternatives
    doc.general_instructions = new_instructions
    doc.updated_at = now
    doc.version += 1
    await dao_documents.flush(db)

    state = _to_response(doc, [], [], [])
    await _record_history(
        db,
        doc,
        event_kind="updated",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=state,
        occurred_at=now,
    )
    return Ok(state)


async def create_parent_guidance_draft(
    db: AsyncSession,
    context: AccountContext,
    payload: CreateParentGuidanceDraftPayload,
    *,
    document_id: UUID | None = None,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_draft(context) or not has_pediatrics_module(context):
        return Err(AccessDenied())
    links = await _validate_links(
        db,
        context.account.id,
        payload.patient_id,
        payload.appointment_id,
        payload.encounter_id,
        lock_patient=True,
    )
    if isinstance(links, Err):
        return links
    if document_id is not None:
        existing = await dao_documents.get_for_account(db, context.account.id, document_id)
        if existing is not None:
            return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", existing.version))

    now = await clinical_server_time(db)
    doc_id = document_id or uuid7()
    doc = ClinicalDocument(
        id=doc_id,
        account_id=context.account.id,
        patient_id=payload.patient_id,
        document_type="parent_guidance",
        status="draft",
        appointment_id=payload.appointment_id,
        encounter_id=payload.encounter_id,
        draft_author_user_id=context.actor.user_id,
        safety_netting_notes=payload.safety_netting_notes,
        anticipatory_guidance_notes=payload.anticipatory_guidance_notes,
        general_instructions=payload.general_instructions,
        template_version=CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        created_at=now,
        updated_at=now,
        version=1,
    )
    await dao_documents.add(db, doc)
    state = _to_response(doc, [], [], [])
    await _record_history(
        db,
        doc,
        event_kind="created",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=state,
        occurred_at=now,
    )
    return Ok(state)


async def update_parent_guidance_draft(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
    expected_version: int,
    payload: UpdateParentGuidanceDraftPayload,
    *,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_draft(context) or not has_pediatrics_module(context):
        return Err(AccessDenied())
    doc = await dao_documents.get_for_account_update(db, context.account.id, document_id)
    if doc is None or doc.document_type != "parent_guidance":
        return Err(ClinicalDocumentNotFound())
    if not can_edit_draft(_document_status(doc.status)):
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_EDITABLE", doc.version))
    if doc.version != expected_version:
        return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", doc.version))
    fields = payload.model_fields_set
    new_appointment_id = (
        payload.appointment_id if "appointment_id" in fields else doc.appointment_id
    )
    new_encounter_id = (
        payload.encounter_id if "encounter_id" in fields else doc.encounter_id
    )
    new_safety_netting = (
        payload.safety_netting_notes
        if "safety_netting_notes" in fields
        else getattr(doc, "safety_netting_notes", None)
    )
    new_anticipatory = (
        payload.anticipatory_guidance_notes
        if "anticipatory_guidance_notes" in fields
        else getattr(doc, "anticipatory_guidance_notes", None)
    )
    new_instructions = (
        payload.general_instructions
        if "general_instructions" in fields
        else doc.general_instructions
    )
    if (
        new_appointment_id == doc.appointment_id
        and new_encounter_id == doc.encounter_id
        and new_safety_netting == getattr(doc, "safety_netting_notes", None)
        and new_anticipatory == getattr(doc, "anticipatory_guidance_notes", None)
        and new_instructions == doc.general_instructions
    ):
        return Err(ClinicalDocumentRuleError("NO_CHANGES", doc.version))

    if not (new_safety_netting or "").strip() and not (new_anticipatory or "").strip():
        return Err(ClinicalDocumentRuleError("PARENT_GUIDANCE_FIELDS_REQUIRED", doc.version))

    links = await _validate_links(
        db, context.account.id, doc.patient_id, new_appointment_id, new_encounter_id
    )
    if isinstance(links, Err):
        return links

    now = await clinical_server_time(db)
    doc.appointment_id = new_appointment_id
    doc.encounter_id = new_encounter_id
    doc.safety_netting_notes = new_safety_netting
    doc.anticipatory_guidance_notes = new_anticipatory
    doc.general_instructions = new_instructions
    doc.updated_at = now
    doc.version += 1
    await dao_documents.flush(db)

    state = _to_response(doc, [], [], [])
    await _record_history(
        db,
        doc,
        event_kind="updated",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=state,
        occurred_at=now,
    )
    return Ok(state)


async def create_vaccination_certificate_draft(
    db: AsyncSession,
    context: AccountContext,
    payload: CreateVaccinationCertificateDraftPayload,
    *,
    document_id: UUID | None = None,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_draft(context) or not has_pediatrics_module(context):
        return Err(AccessDenied())
    links = await _validate_links(
        db,
        context.account.id,
        payload.patient_id,
        payload.appointment_id,
        payload.encounter_id,
        lock_patient=True,
    )
    if isinstance(links, Err):
        return links
    if document_id is not None:
        existing = await dao_documents.get_for_account(db, context.account.id, document_id)
        if existing is not None:
            return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", existing.version))

    now = await clinical_server_time(db)
    doc_id = document_id or uuid7()
    doc = ClinicalDocument(
        id=doc_id,
        account_id=context.account.id,
        patient_id=payload.patient_id,
        document_type="vaccination_certificate",
        status="draft",
        appointment_id=payload.appointment_id,
        encounter_id=payload.encounter_id,
        draft_author_user_id=context.actor.user_id,
        schedule_profile=payload.schedule_profile
        or default_schedule_profile_for_account(context.account),
        general_instructions=payload.general_instructions,
        template_version=CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        created_at=now,
        updated_at=now,
        version=1,
    )
    await dao_documents.add(db, doc)
    state = _to_response(doc, [], [], [])
    await _record_history(
        db,
        doc,
        event_kind="created",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=state,
        occurred_at=now,
    )
    return Ok(state)


async def update_vaccination_certificate_draft(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
    expected_version: int,
    payload: UpdateVaccinationCertificateDraftPayload,
    *,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_draft(context) or not has_pediatrics_module(context):
        return Err(AccessDenied())
    doc = await dao_documents.get_for_account_update(db, context.account.id, document_id)
    if doc is None or doc.document_type != "vaccination_certificate":
        return Err(ClinicalDocumentNotFound())
    if not can_edit_draft(_document_status(doc.status)):
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_EDITABLE", doc.version))
    if doc.version != expected_version:
        return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", doc.version))
    fields = payload.model_fields_set
    new_appointment_id = (
        payload.appointment_id if "appointment_id" in fields else doc.appointment_id
    )
    new_encounter_id = (
        payload.encounter_id if "encounter_id" in fields else doc.encounter_id
    )
    new_profile = (
        payload.schedule_profile
        if "schedule_profile" in fields and payload.schedule_profile is not None
        else getattr(doc, "schedule_profile", None)
    )
    new_instructions = (
        payload.general_instructions
        if "general_instructions" in fields
        else doc.general_instructions
    )
    if (
        new_appointment_id == doc.appointment_id
        and new_encounter_id == doc.encounter_id
        and new_profile == getattr(doc, "schedule_profile", None)
        and new_instructions == doc.general_instructions
    ):
        return Err(ClinicalDocumentRuleError("NO_CHANGES", doc.version))

    links = await _validate_links(
        db, context.account.id, doc.patient_id, new_appointment_id, new_encounter_id
    )
    if isinstance(links, Err):
        return links

    now = await clinical_server_time(db)
    doc.appointment_id = new_appointment_id
    doc.encounter_id = new_encounter_id
    doc.schedule_profile = new_profile
    doc.general_instructions = new_instructions
    doc.updated_at = now
    doc.version += 1
    await dao_documents.flush(db)

    state = _to_response(doc, [], [], [])
    await _record_history(
        db,
        doc,
        event_kind="updated",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=state,
        occurred_at=now,
    )
    return Ok(state)


async def emit_clinical_document(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
    expected_version: int,
    payload: EmitClinicalDocumentPayload,
    *,
    operation_id: UUID | None = None,
    qr_token: str | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_emit(context):
        return Err(AccessDenied())
    doc = await dao_documents.get_for_account_update(db, context.account.id, document_id)
    if doc is None:
        return Err(ClinicalDocumentNotFound())
    if not can_emit(_document_status(doc.status)):
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_EMITTABLE", doc.version))
    if doc.version != expected_version:
        return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", doc.version))
    # AUD-05 / D58: re-verify linked encounter has not escalated to confidential since draft creation.
    if doc.encounter_id is not None and not await encounter_for_record(
        db, context.account.id, doc.patient_id, doc.encounter_id, include_confidential=False
    ):
        return Err(ClinicalDocumentRuleError("INVALID_ENCOUNTER_LINK", doc.version))

    professional_result = await own_professional(db, context.actor.user_id)
    if isinstance(professional_result, Err):
        return Err(
            ClinicalDocumentRuleError("PROFESSIONAL_PROFILE_REQUIRED", doc.version)
        )
    linked_professional = await account_professional(
        db, context, professional_result.value.id, own=True
    )
    if isinstance(linked_professional, Err):
        return Err(
            ClinicalDocumentRuleError("PROFESSIONAL_PROFILE_REQUIRED", doc.version)
        )
    professional = linked_professional.value

    rx_items: list[PrescriptionItem] = []
    order_items: list[DiagnosticOrderItem] = []
    if doc.document_type == "prescription":
        rx_items = await dao_rx_items.list_for_document(db, context.account.id, doc.id)
        if not rx_items:
            return Err(
                ClinicalDocumentRuleError("PRESCRIPTION_ITEMS_REQUIRED", doc.version)
            )
    elif doc.document_type == "informed_consent":
        if not has_dentistry_module(context):
            return Err(AccessDenied())
        if not (getattr(doc, "procedure_name", None) or "").strip() or not (
            getattr(doc, "specific_risks", None) or ""
        ).strip():
            return Err(
                ClinicalDocumentRuleError("INFORMED_CONSENT_FIELDS_REQUIRED", doc.version)
            )
    elif doc.document_type == "parent_guidance":
        if not has_pediatrics_module(context):
            return Err(AccessDenied())
        if not (getattr(doc, "safety_netting_notes", None) or "").strip() and not (
            getattr(doc, "anticipatory_guidance_notes", None) or ""
        ).strip():
            return Err(
                ClinicalDocumentRuleError("PARENT_GUIDANCE_FIELDS_REQUIRED", doc.version)
            )
    elif doc.document_type == "vaccination_certificate":
        if not has_pediatrics_module(context):
            return Err(AccessDenied())
    elif doc.document_type == "diagnostic_order":
        if not (doc.clinical_reason or "").strip():
            return Err(
                ClinicalDocumentRuleError("CLINICAL_REASON_REQUIRED", doc.version)
            )
        order_items = await dao_order_items.list_for_document(
            db, context.account.id, doc.id
        )
        if not order_items:
            return Err(
                ClinicalDocumentRuleError("DIAGNOSTIC_ORDER_ITEMS_REQUIRED", doc.version)
            )

    patient_snapshot_result = await build_patient_snapshot(
        db,
        context.account.id,
        doc.patient_id,
        selected_patient_identifier_id=payload.selected_patient_identifier_id,
        document_version=doc.version,
    )
    if isinstance(patient_snapshot_result, Err):
        return patient_snapshot_result

    header_snapshot = build_account_header_snapshot(context.account)
    professional_snapshot = build_professional_snapshot(professional)
    patient_snapshot = patient_snapshot_result.value

    now = await clinical_server_time(db)
    issued_date = await clinical_date(db, context.account.time_zone, now)
    sequence_value = await dao_sequences.next_value(
        db, context.account.id, doc.document_type, issued_date.year, now
    )
    doc_type = _document_type(doc.document_type)
    document_number = format_document_number(doc_type, issued_date.year, sequence_value)

    if doc_type == "informed_consent":
        qr_token_hash = None
    else:
        raw_qr_token = (
            qr_token
            if qr_token is not None
            else derive_document_qr_token(context.account.id, doc.id, now)
        )
        if raw_qr_token is None:
            return Err(
                ClinicalDocumentRuleError("QR_SIGNING_KEY_NOT_CONFIGURED", doc.version)
            )
        qr_token_hash = hashlib.sha256(raw_qr_token.encode("ascii")).hexdigest()

    doc.status = "issued"
    doc.professional_id = professional.id
    doc.issued_by_user_id = context.actor.user_id
    doc.document_number = document_number
    doc.issued_at = now
    doc.issued_date = issued_date
    doc.issued_time_zone = context.account.time_zone
    doc.header_snapshot_json = header_snapshot.model_dump(mode="json", by_alias=True)
    doc.professional_snapshot_json = professional_snapshot.model_dump(
        mode="json", by_alias=True
    )
    doc.patient_snapshot_json = patient_snapshot.model_dump(mode="json", by_alias=True)
    if doc_type == "vaccination_certificate":
        resolved_profile = getattr(doc, "schedule_profile", None) or (
            default_schedule_profile_for_account(context.account)
        )
        is_minor = (
            patient_snapshot.birth_date is not None
            and (
                issued_date.year
                - patient_snapshot.birth_date.year
                - (
                    (issued_date.month, issued_date.day)
                    < (patient_snapshot.birth_date.month, patient_snapshot.birth_date.day)
                )
            )
            < 18
        )
        guardian_snapshot = (
            await build_guardian_snapshot(
                db, context.account.id, doc.patient_id, now
            )
            if is_minor
            else None
        )
        vaccination_snapshot = await build_vaccination_snapshot(
            db,
            context.account.id,
            doc.patient_id,
            patient_snapshot.birth_date,
            issued_date,
            resolved_profile,
        )
        doc.schedule_profile = resolved_profile
        doc.guardian_snapshot_json = (
            guardian_snapshot.model_dump(mode="json", by_alias=True)
            if guardian_snapshot is not None
            else None
        )
        doc.vaccination_snapshot_json = vaccination_snapshot.model_dump(
            mode="json", by_alias=True
        )
    doc.qr_token_hash = qr_token_hash
    doc.updated_at = now
    doc.version += 1
    await dao_documents.flush(db)

    copy_kinds: tuple[CopyKind, ...] = (
        ("pharmacy", "patient")
        if doc_type == "prescription"
        else ("informed_consent",)
        if doc_type == "informed_consent"
        else ("parent_guidance",)
        if doc_type == "parent_guidance"
        else ("vaccination_certificate",)
        if doc_type == "vaccination_certificate"
        else ("diagnostic_order",)
    )
    artifacts = [
        ClinicalDocumentArtifact(
            id=uuid7(),
            account_id=context.account.id,
            document_id=doc.id,
            copy_kind=copy_kind,
            template_version=doc.template_version,
            status="pending",
            attempt_count=0,
            created_at=now,
            updated_at=now,
        )
        for copy_kind in copy_kinds
    ]
    await dao_artifacts.add_many(db, artifacts)

    state = _to_response(doc, rx_items, order_items, artifacts)
    await _record_history(
        db,
        doc,
        event_kind="issued",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=state,
        occurred_at=now,
    )
    await project_stage3_entry(
        db,
        context.account.id,
        patient_id=doc.patient_id,
        entry_type="clinical_document",
        entry_id=doc.id,
        source_section="clinical_documents",
        occurrence_date=issued_date.isoformat(),
        occurred_at=now,
        date_precision="day",
        accepted_at=now,
        entity_version=doc.version,
        record_status="valid",
    )
    return Ok(state)


async def get_document(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
) -> Result[ClinicalDocumentResponse, AccessDenied | ClinicalDocumentNotFound]:
    if not _can_read(context):
        return Err(AccessDenied())
    doc = await dao_documents.get_for_account(db, context.account.id, document_id)
    if doc is None:
        return Err(ClinicalDocumentNotFound())
    rx_items = (
        await dao_rx_items.list_for_document(db, context.account.id, doc.id)
        if doc.document_type == "prescription"
        else []
    )
    order_items = (
        await dao_order_items.list_for_document(db, context.account.id, doc.id)
        if doc.document_type == "diagnostic_order"
        else []
    )
    artifacts = await dao_artifacts.list_for_document(db, context.account.id, doc.id)
    return Ok(_to_response(doc, rx_items, order_items, artifacts))


async def list_documents(
    db: AsyncSession,
    context: AccountContext,
    query: ClinicalDocumentQuery,
    *,
    appointment_id: UUID | None = None,
    encounter_id: UUID | None = None,
) -> Result[PaginatedResponse[ClinicalDocumentResponse], AccessDenied]:
    if not _can_read(context):
        return Err(AccessDenied())
    rows, total = await dao_documents.list_for_account(
        db,
        context.account.id,
        patient_id=query.patient_id,
        document_type=query.document_type,
        status=query.status,
        appointment_id=appointment_id,
        encounter_id=encounter_id,
        page=query.page,
        shows=query.shows,
    )
    doc_ids = [row.id for row in rows]
    rx_map = await dao_rx_items.list_for_documents(db, context.account.id, doc_ids)
    order_map = await dao_order_items.list_for_documents(db, context.account.id, doc_ids)
    artifact_map = await dao_artifacts.list_for_documents(db, context.account.id, doc_ids)
    items = [
        _to_response(
            row,
            rx_map.get(row.id, []),
            order_map.get(row.id, []),
            artifact_map.get(row.id, []),
        )
        for row in rows
    ]
    return Ok(PaginatedResponse[ClinicalDocumentResponse](items=items, total=total))


async def get_document_history(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
) -> Result[
    list[ClinicalDocumentHistoryResponse], AccessDenied | ClinicalDocumentNotFound
]:
    if not _can_read(context):
        return Err(AccessDenied())
    doc = await dao_documents.get_for_account(db, context.account.id, document_id)
    if doc is None:
        return Err(ClinicalDocumentNotFound())
    rows = await dao_histories.list_for_document(db, context.account.id, doc.id)
    return Ok(
        [ClinicalDocumentHistoryResponse.model_validate(item) for item in rows]
    )


async def clinical_document_scope(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
) -> Result[AccountContext, InvalidCredential | AccessDenied | AccountNotFound]:
    identity = await authenticate(db, credential)
    if isinstance(identity, Err):
        return identity
    return await account_context(db, identity.value, account_id, require_device=True)


async def read_documents_http(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    query: ClinicalDocumentQuery,
) -> Result[
    PaginatedResponse[ClinicalDocumentResponse],
    InvalidCredential | AccessDenied | AccountNotFound,
]:
    async with transaction(db):
        scope = await clinical_document_scope(db, credential, account_id)
        if isinstance(scope, Err):
            return scope
        result = await list_documents(db, scope.value, query)
        if isinstance(result, Ok):
            await record_control(
                db,
                ControlAudit(
                    account_id=account_id,
                    actor_user_id=scope.value.actor.user_id,
                    actor_device_id=scope.value.actor.device_id,
                    action="ListClinicalDocuments",
                    object_type="clinical_document",
                    object_key=str(query.patient_id or account_id),
                    outcome="accepted",
                    correlation_id=uuid7(),
                    occurred_at=await clinical_server_time(db),
                ),
            )
        return result


async def read_document_http(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    document_id: UUID,
) -> Result[
    ClinicalDocumentResponse,
    InvalidCredential | AccessDenied | AccountNotFound | ClinicalDocumentNotFound,
]:
    async with transaction(db):
        scope = await clinical_document_scope(db, credential, account_id)
        if isinstance(scope, Err):
            return scope
        result = await get_document(db, scope.value, document_id)
        if isinstance(result, Ok):
            await record_control(
                db,
                ControlAudit(
                    account_id=account_id,
                    actor_user_id=scope.value.actor.user_id,
                    actor_device_id=scope.value.actor.device_id,
                    action="ReadClinicalDocument",
                    object_type="clinical_document",
                    object_key=str(document_id),
                    outcome="accepted",
                    correlation_id=uuid7(),
                    occurred_at=await clinical_server_time(db),
                ),
            )
        return result


async def read_document_history_http(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    document_id: UUID,
    query: PageQuery,
) -> Result[
    PaginatedResponse[ClinicalDocumentHistoryResponse],
    InvalidCredential | AccessDenied | AccountNotFound | ClinicalDocumentNotFound,
]:
    async with transaction(db):
        scope = await clinical_document_scope(db, credential, account_id)
        if isinstance(scope, Err):
            return scope
        if not _can_read(scope.value):
            return Err(AccessDenied())
        doc = await dao_documents.get_for_account(db, account_id, document_id)
        if doc is None:
            return Err(ClinicalDocumentNotFound())
        rows, total = await dao_histories.page_for_document(
            db, account_id, doc.id, page=query.page, shows=query.shows
        )
        await record_control(
            db,
            ControlAudit(
                account_id=account_id,
                actor_user_id=scope.value.actor.user_id,
                actor_device_id=scope.value.actor.device_id,
                action="ReadClinicalDocumentHistory",
                object_type="clinical_document",
                object_key=str(document_id),
                outcome="accepted",
                correlation_id=uuid7(),
                occurred_at=await clinical_server_time(db),
            ),
        )
        return Ok(
            PaginatedResponse[ClinicalDocumentHistoryResponse](
                items=[
                    ClinicalDocumentHistoryResponse.model_validate(item) for item in rows
                ],
                total=total,
            )
        )
