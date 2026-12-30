from __future__ import annotations

import hashlib
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from src.api.accounts.application.accounts_cases import (
    account_context,
    get_account_context,
)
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
    CreateAndEmitClinicalDocumentPayload,
    CreateDiagnosticOrderDraftPayload,
    CreateInformedConsentDraftPayload,
    CreateMedicalCertificateDraftPayload,
    CreateMedicalLeaveDraftPayload,
    CreateParentGuidanceDraftPayload,
    CreatePrescriptionDraftPayload,
    CreateSpecialistReferralDraftPayload,
    CreateVaccinationCertificateDraftPayload,
    DocumentEventKind,
    DocumentStatus,
    DocumentType,
    EmitClinicalDocumentPayload,
    GuardianSnapshot,
    MedicalCertificateDetailResponse,
    MedicalLeaveDetailResponse,
    MedicalLeaveScope,
    PatientSnapshot,
    ProfessionalSnapshot,
    ReferralPriority,
    SpecialistReferralDetailResponse,
    UpdateDiagnosticOrderDraftPayload,
    UpdateInformedConsentDraftPayload,
    UpdateMedicalCertificateDraftPayload,
    UpdateMedicalLeaveDraftPayload,
    UpdateParentGuidanceDraftPayload,
    UpdatePrescriptionDraftPayload,
    UpdateSpecialistReferralDraftPayload,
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
    MedicalCertificateDetail,
    MedicalCertificateDetailDAO,
    MedicalLeaveDetail,
    MedicalLeaveDetailDAO,
    PrescriptionItem,
    PrescriptionItemDAO,
    SpecialistReferralDetail,
    SpecialistReferralDetailDAO,
)
from src.api.clinical_records.application.immunizations_cases import (
    default_schedule_profile_for_account,
)
from src.api.clinical_records.application.timeline_cases import project_stage3_entry
from src.api.encounters.application.encounters_cases import (
    encounter_for_record,
    valid_encounter_for_record,
)
from src.api.patients.application.patients_cases import (
    clinical_date,
    clinical_patient,
    clinical_server_time,
    lock_clinical_patient,
)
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
dao_medical_leave_details = MedicalLeaveDetailDAO(MedicalLeaveDetail)
dao_medical_certificate_details = MedicalCertificateDetailDAO(MedicalCertificateDetail)
dao_specialist_referral_details = SpecialistReferralDetailDAO(SpecialistReferralDetail)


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
    if value == "medical_leave":
        return "medical_leave"
    if value == "medical_certificate":
        return "medical_certificate"
    if value == "specialist_referral":
        return "specialist_referral"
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


def _copy_kinds_for_document_type(doc_type: DocumentType) -> tuple[CopyKind, ...]:
    if doc_type == "prescription":
        return ("pharmacy", "patient")
    if doc_type == "informed_consent":
        return ("informed_consent",)
    if doc_type == "parent_guidance":
        return ("parent_guidance",)
    if doc_type == "vaccination_certificate":
        return ("vaccination_certificate",)
    if doc_type == "medical_leave":
        return ("medical_leave",)
    if doc_type == "medical_certificate":
        return ("medical_certificate",)
    if doc_type == "specialist_referral":
        return ("specialist_referral",)
    return ("diagnostic_order",)


def _is_minor_on_date(birth_date, on_date) -> bool:
    if birth_date is None:
        return False
    return (
        on_date.year
        - birth_date.year
        - ((on_date.month, on_date.day) < (birth_date.month, birth_date.day))
    ) < 18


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


def _leave_scope(value: str) -> MedicalLeaveScope:
    if value == "work":
        return "work"
    if value == "school":
        return "school"
    if value == "physical_activity":
        return "physical_activity"
    return "other"


def _referral_priority(value: str) -> ReferralPriority:
    if value == "urgent":
        return "urgent"
    if value == "priority":
        return "priority"
    return "routine"


def _to_response(
    doc: ClinicalDocument,
    rx_items: list[PrescriptionItem],
    order_items: list[DiagnosticOrderItem],
    artifacts: list[ClinicalDocumentArtifact],
    *,
    medical_leave: MedicalLeaveDetail | None = None,
    medical_certificate: MedicalCertificateDetail | None = None,
    specialist_referral: SpecialistReferralDetail | None = None,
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
        medical_leave=(
            MedicalLeaveDetailResponse(
                scope=_leave_scope(medical_leave.scope),
                start_date=medical_leave.start_date,
                end_date=medical_leave.end_date,
                rest_days=medical_leave.rest_days,
                include_diagnosis=medical_leave.include_diagnosis,
                diagnosis_text=medical_leave.diagnosis_text,
                recommendations=medical_leave.recommendations,
            )
            if medical_leave is not None
            else None
        ),
        medical_certificate=(
            MedicalCertificateDetailResponse(
                purpose=medical_certificate.purpose,
                certificate_body=medical_certificate.certificate_body,
                recipient=medical_certificate.recipient,
            )
            if medical_certificate is not None
            else None
        ),
        specialist_referral=(
            SpecialistReferralDetailResponse(
                target_specialty=specialist_referral.target_specialty,
                priority=_referral_priority(specialist_referral.priority),
                referral_reason=specialist_referral.referral_reason,
                clinical_summary=specialist_referral.clinical_summary,
                studies_summary=specialist_referral.studies_summary,
                target_professional_name=specialist_referral.target_professional_name,
            )
            if specialist_referral is not None
            else None
        ),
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
        existing = await dao_documents.get_for_account(
            db, context.account.id, document_id
        )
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
    doc = await dao_documents.get_for_account_update(
        db, context.account.id, document_id
    )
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
    existing_items = await dao_rx_items.list_for_document(
        db, context.account.id, doc.id
    )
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
        existing = await dao_documents.get_for_account(
            db, context.account.id, document_id
        )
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
    doc = await dao_documents.get_for_account_update(
        db, context.account.id, document_id
    )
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
        existing = await dao_documents.get_for_account(
            db, context.account.id, document_id
        )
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
    doc = await dao_documents.get_for_account_update(
        db, context.account.id, document_id
    )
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
        payload.teeth_fdi if "teeth_fdi" in fields else getattr(doc, "teeth_fdi", None)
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
        existing = await dao_documents.get_for_account(
            db, context.account.id, document_id
        )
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
    doc = await dao_documents.get_for_account_update(
        db, context.account.id, document_id
    )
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
        return Err(
            ClinicalDocumentRuleError("PARENT_GUIDANCE_FIELDS_REQUIRED", doc.version)
        )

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
        existing = await dao_documents.get_for_account(
            db, context.account.id, document_id
        )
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
    doc = await dao_documents.get_for_account_update(
        db, context.account.id, document_id
    )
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


async def create_medical_leave_draft(
    db: AsyncSession,
    context: AccountContext,
    payload: CreateMedicalLeaveDraftPayload,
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
        existing = await dao_documents.get_for_account(
            db, context.account.id, document_id
        )
        if existing is not None:
            return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", existing.version))

    now = await clinical_server_time(db)
    doc_id = document_id or uuid7()
    doc = ClinicalDocument(
        id=doc_id,
        account_id=context.account.id,
        patient_id=payload.patient_id,
        document_type="medical_leave",
        status="draft",
        appointment_id=payload.appointment_id,
        encounter_id=payload.encounter_id,
        draft_author_user_id=context.actor.user_id,
        template_version=CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        created_at=now,
        updated_at=now,
        version=1,
    )
    await dao_documents.add(db, doc)
    detail = MedicalLeaveDetail(
        account_id=context.account.id,
        document_id=doc.id,
        document_type="medical_leave",
        scope=payload.scope,
        start_date=payload.start_date,
        end_date=payload.end_date,
        rest_days=(payload.end_date - payload.start_date).days + 1,
        include_diagnosis=payload.include_diagnosis,
        diagnosis_text=payload.diagnosis_text if payload.include_diagnosis else None,
        recommendations=payload.recommendations,
    )
    await dao_medical_leave_details.upsert_for_document(db, detail)
    state = _to_response(doc, [], [], [], medical_leave=detail)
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


async def update_medical_leave_draft(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
    expected_version: int,
    payload: UpdateMedicalLeaveDraftPayload,
    *,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_draft(context):
        return Err(AccessDenied())
    doc = await dao_documents.get_for_account_update(
        db, context.account.id, document_id
    )
    if doc is None or doc.document_type != "medical_leave":
        return Err(ClinicalDocumentNotFound())
    if not can_edit_draft(_document_status(doc.status)):
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_EDITABLE", doc.version))
    if doc.version != expected_version:
        return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", doc.version))
    detail = await dao_medical_leave_details.get_for_document(
        db, context.account.id, doc.id
    )
    if detail is None:
        return Err(
            ClinicalDocumentRuleError("MEDICAL_LEAVE_FIELDS_REQUIRED", doc.version)
        )

    fields = payload.model_fields_set
    new_appointment_id = (
        payload.appointment_id if "appointment_id" in fields else doc.appointment_id
    )
    new_encounter_id = (
        payload.encounter_id if "encounter_id" in fields else doc.encounter_id
    )
    new_scope = (
        payload.scope
        if "scope" in fields and payload.scope is not None
        else detail.scope
    )
    new_start = (
        payload.start_date
        if "start_date" in fields and payload.start_date is not None
        else detail.start_date
    )
    new_end = (
        payload.end_date
        if "end_date" in fields and payload.end_date is not None
        else detail.end_date
    )
    if new_end < new_start or (new_end - new_start).days + 1 > 365:
        return Err(ClinicalDocumentRuleError("VALIDATION_ERROR", doc.version))
    new_rest_days = (new_end - new_start).days + 1
    new_include = (
        payload.include_diagnosis
        if "include_diagnosis" in fields and payload.include_diagnosis is not None
        else detail.include_diagnosis
    )
    if (
        not new_include
        and "diagnosis_text" in fields
        and payload.diagnosis_text is not None
    ):
        return Err(ClinicalDocumentRuleError("VALIDATION_ERROR", doc.version))
    new_diag = (
        (
            payload.diagnosis_text
            if "diagnosis_text" in fields
            else detail.diagnosis_text
        )
        if new_include
        else None
    )
    if new_include and not (new_diag or "").strip():
        return Err(ClinicalDocumentRuleError("VALIDATION_ERROR", doc.version))
    new_rec = (
        payload.recommendations
        if "recommendations" in fields
        else detail.recommendations
    )

    if (
        new_appointment_id == doc.appointment_id
        and new_encounter_id == doc.encounter_id
        and new_scope == detail.scope
        and new_start == detail.start_date
        and new_end == detail.end_date
        and new_include == detail.include_diagnosis
        and new_diag == detail.diagnosis_text
        and new_rec == detail.recommendations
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
    doc.updated_at = now
    doc.version += 1
    await dao_documents.flush(db)

    detail.scope = new_scope
    detail.start_date = new_start
    detail.end_date = new_end
    detail.rest_days = new_rest_days
    detail.include_diagnosis = new_include
    detail.diagnosis_text = new_diag
    detail.recommendations = new_rec
    await dao_medical_leave_details.upsert_for_document(db, detail)

    state = _to_response(doc, [], [], [], medical_leave=detail)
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


async def create_medical_certificate_draft(
    db: AsyncSession,
    context: AccountContext,
    payload: CreateMedicalCertificateDraftPayload,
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
        existing = await dao_documents.get_for_account(
            db, context.account.id, document_id
        )
        if existing is not None:
            return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", existing.version))

    now = await clinical_server_time(db)
    doc_id = document_id or uuid7()
    doc = ClinicalDocument(
        id=doc_id,
        account_id=context.account.id,
        patient_id=payload.patient_id,
        document_type="medical_certificate",
        status="draft",
        appointment_id=payload.appointment_id,
        encounter_id=payload.encounter_id,
        draft_author_user_id=context.actor.user_id,
        template_version=CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        created_at=now,
        updated_at=now,
        version=1,
    )
    await dao_documents.add(db, doc)
    detail = MedicalCertificateDetail(
        account_id=context.account.id,
        document_id=doc.id,
        document_type="medical_certificate",
        purpose=payload.purpose,
        certificate_body=payload.certificate_body,
        recipient=payload.recipient,
    )
    await dao_medical_certificate_details.upsert_for_document(db, detail)
    state = _to_response(doc, [], [], [], medical_certificate=detail)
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


async def update_medical_certificate_draft(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
    expected_version: int,
    payload: UpdateMedicalCertificateDraftPayload,
    *,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_draft(context):
        return Err(AccessDenied())
    doc = await dao_documents.get_for_account_update(
        db, context.account.id, document_id
    )
    if doc is None or doc.document_type != "medical_certificate":
        return Err(ClinicalDocumentNotFound())
    if not can_edit_draft(_document_status(doc.status)):
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_EDITABLE", doc.version))
    if doc.version != expected_version:
        return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", doc.version))
    detail = await dao_medical_certificate_details.get_for_document(
        db, context.account.id, doc.id
    )
    if detail is None:
        return Err(
            ClinicalDocumentRuleError(
                "MEDICAL_CERTIFICATE_FIELDS_REQUIRED", doc.version
            )
        )

    fields = payload.model_fields_set
    new_appointment_id = (
        payload.appointment_id if "appointment_id" in fields else doc.appointment_id
    )
    new_encounter_id = (
        payload.encounter_id if "encounter_id" in fields else doc.encounter_id
    )
    new_purpose = (
        payload.purpose
        if "purpose" in fields and payload.purpose is not None
        else detail.purpose
    )
    new_body = (
        payload.certificate_body
        if "certificate_body" in fields and payload.certificate_body is not None
        else detail.certificate_body
    )
    new_recipient = payload.recipient if "recipient" in fields else detail.recipient

    if (
        new_appointment_id == doc.appointment_id
        and new_encounter_id == doc.encounter_id
        and new_purpose == detail.purpose
        and new_body == detail.certificate_body
        and new_recipient == detail.recipient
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
    doc.updated_at = now
    doc.version += 1
    await dao_documents.flush(db)

    detail.purpose = new_purpose
    detail.certificate_body = new_body
    detail.recipient = new_recipient
    await dao_medical_certificate_details.upsert_for_document(db, detail)

    state = _to_response(doc, [], [], [], medical_certificate=detail)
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


async def create_specialist_referral_draft(
    db: AsyncSession,
    context: AccountContext,
    payload: CreateSpecialistReferralDraftPayload,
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
        existing = await dao_documents.get_for_account(
            db, context.account.id, document_id
        )
        if existing is not None:
            return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", existing.version))

    now = await clinical_server_time(db)
    doc_id = document_id or uuid7()
    doc = ClinicalDocument(
        id=doc_id,
        account_id=context.account.id,
        patient_id=payload.patient_id,
        document_type="specialist_referral",
        status="draft",
        appointment_id=payload.appointment_id,
        encounter_id=payload.encounter_id,
        draft_author_user_id=context.actor.user_id,
        template_version=CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        created_at=now,
        updated_at=now,
        version=1,
    )
    await dao_documents.add(db, doc)
    detail = SpecialistReferralDetail(
        account_id=context.account.id,
        document_id=doc.id,
        document_type="specialist_referral",
        target_specialty=payload.target_specialty,
        priority=payload.priority,
        referral_reason=payload.referral_reason,
        clinical_summary=payload.clinical_summary,
        studies_summary=payload.studies_summary,
        target_professional_name=payload.target_professional_name,
    )
    await dao_specialist_referral_details.upsert_for_document(db, detail)
    state = _to_response(doc, [], [], [], specialist_referral=detail)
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


async def update_specialist_referral_draft(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
    expected_version: int,
    payload: UpdateSpecialistReferralDraftPayload,
    *,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_draft(context):
        return Err(AccessDenied())
    doc = await dao_documents.get_for_account_update(
        db, context.account.id, document_id
    )
    if doc is None or doc.document_type != "specialist_referral":
        return Err(ClinicalDocumentNotFound())
    if not can_edit_draft(_document_status(doc.status)):
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_EDITABLE", doc.version))
    if doc.version != expected_version:
        return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", doc.version))
    detail = await dao_specialist_referral_details.get_for_document(
        db, context.account.id, doc.id
    )
    if detail is None:
        return Err(
            ClinicalDocumentRuleError(
                "SPECIALIST_REFERRAL_FIELDS_REQUIRED", doc.version
            )
        )

    fields = payload.model_fields_set
    new_appointment_id = (
        payload.appointment_id if "appointment_id" in fields else doc.appointment_id
    )
    new_encounter_id = (
        payload.encounter_id if "encounter_id" in fields else doc.encounter_id
    )
    new_specialty = (
        payload.target_specialty
        if "target_specialty" in fields and payload.target_specialty is not None
        else detail.target_specialty
    )
    new_priority = (
        payload.priority
        if "priority" in fields and payload.priority is not None
        else detail.priority
    )
    new_reason = (
        payload.referral_reason
        if "referral_reason" in fields and payload.referral_reason is not None
        else detail.referral_reason
    )
    new_summary = (
        payload.clinical_summary
        if "clinical_summary" in fields
        else detail.clinical_summary
    )
    new_studies = (
        payload.studies_summary
        if "studies_summary" in fields
        else detail.studies_summary
    )
    new_target_prof = (
        payload.target_professional_name
        if "target_professional_name" in fields
        else detail.target_professional_name
    )

    if (
        new_appointment_id == doc.appointment_id
        and new_encounter_id == doc.encounter_id
        and new_specialty == detail.target_specialty
        and new_priority == detail.priority
        and new_reason == detail.referral_reason
        and new_summary == detail.clinical_summary
        and new_studies == detail.studies_summary
        and new_target_prof == detail.target_professional_name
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
    doc.updated_at = now
    doc.version += 1
    await dao_documents.flush(db)

    detail.target_specialty = new_specialty
    detail.priority = new_priority
    detail.referral_reason = new_reason
    detail.clinical_summary = new_summary
    detail.studies_summary = new_studies
    detail.target_professional_name = new_target_prof
    await dao_specialist_referral_details.upsert_for_document(db, detail)

    state = _to_response(doc, [], [], [], specialist_referral=detail)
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
    doc = await dao_documents.get_for_account_update(
        db, context.account.id, document_id
    )
    if doc is None:
        return Err(ClinicalDocumentNotFound())
    if not can_emit(_document_status(doc.status)):
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_EMITTABLE", doc.version))
    if doc.version != expected_version:
        return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", doc.version))
    # AUD-05 / D58: re-verify linked encounter has not escalated to confidential since draft creation.
    if doc.encounter_id is not None and not await encounter_for_record(
        db,
        context.account.id,
        doc.patient_id,
        doc.encounter_id,
        include_confidential=False,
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
    medical_leave_detail: MedicalLeaveDetail | None = None
    medical_certificate_detail: MedicalCertificateDetail | None = None
    specialist_referral_detail: SpecialistReferralDetail | None = None
    if doc.document_type == "prescription":
        rx_items = await dao_rx_items.list_for_document(db, context.account.id, doc.id)
        if not rx_items:
            return Err(
                ClinicalDocumentRuleError("PRESCRIPTION_ITEMS_REQUIRED", doc.version)
            )
    elif doc.document_type == "informed_consent":
        if not has_dentistry_module(context):
            return Err(AccessDenied())
        if (
            not (getattr(doc, "procedure_name", None) or "").strip()
            or not (getattr(doc, "specific_risks", None) or "").strip()
        ):
            return Err(
                ClinicalDocumentRuleError(
                    "INFORMED_CONSENT_FIELDS_REQUIRED", doc.version
                )
            )
    elif doc.document_type == "parent_guidance":
        if not has_pediatrics_module(context):
            return Err(AccessDenied())
        if (
            not (getattr(doc, "safety_netting_notes", None) or "").strip()
            and not (getattr(doc, "anticipatory_guidance_notes", None) or "").strip()
        ):
            return Err(
                ClinicalDocumentRuleError(
                    "PARENT_GUIDANCE_FIELDS_REQUIRED", doc.version
                )
            )
    elif doc.document_type == "vaccination_certificate":
        if not has_pediatrics_module(context):
            return Err(AccessDenied())
    elif doc.document_type == "medical_leave":
        medical_leave_detail = await dao_medical_leave_details.get_for_document(
            db, context.account.id, doc.id
        )
        if medical_leave_detail is None:
            return Err(
                ClinicalDocumentRuleError("MEDICAL_LEAVE_FIELDS_REQUIRED", doc.version)
            )
    elif doc.document_type == "medical_certificate":
        medical_certificate_detail = (
            await dao_medical_certificate_details.get_for_document(
                db, context.account.id, doc.id
            )
        )
        if medical_certificate_detail is None:
            return Err(
                ClinicalDocumentRuleError(
                    "MEDICAL_CERTIFICATE_FIELDS_REQUIRED", doc.version
                )
            )
    elif doc.document_type == "specialist_referral":
        specialist_referral_detail = (
            await dao_specialist_referral_details.get_for_document(
                db, context.account.id, doc.id
            )
        )
        if (
            specialist_referral_detail is None
            or not specialist_referral_detail.target_specialty.strip()
            or not specialist_referral_detail.referral_reason.strip()
        ):
            return Err(
                ClinicalDocumentRuleError(
                    "SPECIALIST_REFERRAL_FIELDS_REQUIRED", doc.version
                )
            )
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
                ClinicalDocumentRuleError(
                    "DIAGNOSTIC_ORDER_ITEMS_REQUIRED", doc.version
                )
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
                    < (
                        patient_snapshot.birth_date.month,
                        patient_snapshot.birth_date.day,
                    )
                )
            )
            < 18
        )
        guardian_snapshot = (
            await build_guardian_snapshot(db, context.account.id, doc.patient_id, now)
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

    copy_kinds = _copy_kinds_for_document_type(doc_type)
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

    state = _to_response(
        doc,
        rx_items,
        order_items,
        artifacts,
        medical_leave=medical_leave_detail,
        medical_certificate=medical_certificate_detail,
        specialist_referral=specialist_referral_detail,
    )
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


async def create_and_emit_clinical_document(
    db: AsyncSession,
    context: AccountContext,
    payload: CreateAndEmitClinicalDocumentPayload,
    *,
    document_id: UUID | None = None,
    operation_id: UUID | None = None,
    qr_token: str | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    """Create and emit any of the 8 clinical document types atomically in 1 transaction (D65).

    Validates permissions, specialty module gates, professional profile, links (D58/D62),
    patient snapshot and QR signing key before consuming a document sequence number or
    inserting any row. Artifacts are created in `pending` state; PDF rendering and
    storage happen on demand outside `transaction(db)` (D03).
    """
    if not _can_emit(context):
        return Err(AccessDenied())

    doc_type = payload.document_type
    draft = payload.draft

    if doc_type == "informed_consent" and not has_dentistry_module(context):
        return Err(AccessDenied())
    if doc_type in ("parent_guidance", "vaccination_certificate") and not (
        has_pediatrics_module(context)
    ):
        return Err(AccessDenied())

    professional_result = await own_professional(db, context.actor.user_id)
    if isinstance(professional_result, Err):
        return Err(ClinicalDocumentRuleError("PROFESSIONAL_PROFILE_REQUIRED"))
    linked_professional = await account_professional(
        db, context, professional_result.value.id, own=True
    )
    if isinstance(linked_professional, Err):
        return Err(ClinicalDocumentRuleError("PROFESSIONAL_PROFILE_REQUIRED"))
    professional = linked_professional.value

    if document_id is not None:
        existing = await dao_documents.get(
            db, document_id, execution_options={"populate_existing": True}
        )
        if existing is not Empty:
            if existing.account_id != context.account.id:
                return Err(ClinicalDocumentNotFound())
            return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", existing.version))

    patient = await lock_clinical_patient(db, context.account.id, draft.patient_id)
    if patient is Empty:
        return Err(ClinicalDocumentNotFound())
    if not await encounter_appointment(
        db, context.account.id, draft.patient_id, draft.appointment_id
    ):
        return Err(ClinicalDocumentNotFound())
    # D58 + D62: linked encounter must be valid (open or closed, never entered-in-error)
    # and non-confidential.
    if draft.encounter_id is not None and not await valid_encounter_for_record(
        db,
        context.account.id,
        draft.patient_id,
        draft.encounter_id,
        include_confidential=False,
    ):
        return Err(ClinicalDocumentRuleError("INVALID_ENCOUNTER_LINK"))

    patient_snapshot_result = await build_patient_snapshot(
        db,
        context.account.id,
        draft.patient_id,
        selected_patient_identifier_id=payload.selected_patient_identifier_id,
        document_version=None,
    )
    if isinstance(patient_snapshot_result, Err):
        return patient_snapshot_result

    now = await clinical_server_time(db)
    issued_date = await clinical_date(db, context.account.time_zone, now)
    doc_id = document_id or uuid7()

    # Validate QR signing key before consuming a document sequence number.
    if doc_type == "informed_consent":
        qr_token_hash = None
    else:
        raw_qr_token = (
            qr_token
            if qr_token is not None
            else derive_document_qr_token(context.account.id, doc_id, now)
        )
        if raw_qr_token is None:
            return Err(ClinicalDocumentRuleError("QR_SIGNING_KEY_NOT_CONFIGURED"))
        qr_token_hash = hashlib.sha256(raw_qr_token.encode("ascii")).hexdigest()

    header_snapshot = build_account_header_snapshot(context.account)
    professional_snapshot = build_professional_snapshot(professional)
    patient_snapshot = patient_snapshot_result.value

    resolved_schedule_profile: str | None = None
    guardian_snapshot_json: dict[str, object] | None = None
    vaccination_snapshot_json: dict[str, object] | None = None
    if isinstance(draft, CreateVaccinationCertificateDraftPayload):
        resolved_schedule_profile = (
            draft.schedule_profile
            or default_schedule_profile_for_account(context.account)
        )
        guardian_snapshot = (
            await build_guardian_snapshot(db, context.account.id, draft.patient_id, now)
            if _is_minor_on_date(patient_snapshot.birth_date, issued_date)
            else None
        )
        vaccination_snapshot = await build_vaccination_snapshot(
            db,
            context.account.id,
            draft.patient_id,
            patient_snapshot.birth_date,
            issued_date,
            resolved_schedule_profile,
        )
        guardian_snapshot_json = (
            guardian_snapshot.model_dump(mode="json", by_alias=True)
            if guardian_snapshot is not None
            else None
        )
        vaccination_snapshot_json = vaccination_snapshot.model_dump(
            mode="json", by_alias=True
        )

    sequence_value = await dao_sequences.next_value(
        db, context.account.id, doc_type, issued_date.year, now
    )
    document_number = format_document_number(doc_type, issued_date.year, sequence_value)

    doc = ClinicalDocument(
        id=doc_id,
        account_id=context.account.id,
        patient_id=draft.patient_id,
        document_type=doc_type,
        status="issued",
        appointment_id=draft.appointment_id,
        encounter_id=draft.encounter_id,
        professional_id=professional.id,
        draft_author_user_id=context.actor.user_id,
        issued_by_user_id=context.actor.user_id,
        document_number=document_number,
        issued_at=now,
        issued_date=issued_date,
        issued_time_zone=context.account.time_zone,
        general_instructions=(
            draft.general_instructions
            if isinstance(
                draft,
                (
                    CreatePrescriptionDraftPayload,
                    CreateDiagnosticOrderDraftPayload,
                    CreateInformedConsentDraftPayload,
                    CreateParentGuidanceDraftPayload,
                    CreateVaccinationCertificateDraftPayload,
                ),
            )
            else None
        ),
        safety_netting_notes=(
            draft.safety_netting_notes
            if isinstance(
                draft, (CreatePrescriptionDraftPayload, CreateParentGuidanceDraftPayload)
            )
            else None
        ),
        anticipatory_guidance_notes=(
            draft.anticipatory_guidance_notes
            if isinstance(
                draft, (CreatePrescriptionDraftPayload, CreateParentGuidanceDraftPayload)
            )
            else None
        ),
        clinical_reason=(
            draft.clinical_reason
            if isinstance(draft, CreateDiagnosticOrderDraftPayload)
            else None
        ),
        procedure_name=(
            draft.procedure_name
            if isinstance(draft, CreateInformedConsentDraftPayload)
            else None
        ),
        teeth_fdi=(
            draft.teeth_fdi
            if isinstance(draft, CreateInformedConsentDraftPayload)
            else None
        ),
        specific_risks=(
            draft.specific_risks
            if isinstance(draft, CreateInformedConsentDraftPayload)
            else None
        ),
        alternatives_discussed=(
            draft.alternatives_discussed
            if isinstance(draft, CreateInformedConsentDraftPayload)
            else None
        ),
        header_snapshot_json=header_snapshot.model_dump(mode="json", by_alias=True),
        professional_snapshot_json=professional_snapshot.model_dump(
            mode="json", by_alias=True
        ),
        patient_snapshot_json=patient_snapshot.model_dump(mode="json", by_alias=True),
        schedule_profile=resolved_schedule_profile,
        guardian_snapshot_json=guardian_snapshot_json,
        vaccination_snapshot_json=vaccination_snapshot_json,
        template_version=CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        qr_token_hash=qr_token_hash,
        created_at=now,
        updated_at=now,
        version=1,
    )
    await dao_documents.add(db, doc)

    rx_items: list[PrescriptionItem] = []
    order_items: list[DiagnosticOrderItem] = []
    medical_leave_detail: MedicalLeaveDetail | None = None
    medical_certificate_detail: MedicalCertificateDetail | None = None
    specialist_referral_detail: SpecialistReferralDetail | None = None

    if isinstance(draft, CreatePrescriptionDraftPayload):
        rx_items = _build_rx_item_rows(context.account.id, doc.id, draft.items)
        await dao_rx_items.replace_for_document(db, context.account.id, doc.id, rx_items)
    elif isinstance(draft, CreateDiagnosticOrderDraftPayload):
        order_items = _build_order_item_rows(context.account.id, doc.id, draft.items)
        await dao_order_items.replace_for_document(
            db, context.account.id, doc.id, order_items
        )
    elif isinstance(draft, CreateMedicalLeaveDraftPayload):
        medical_leave_detail = MedicalLeaveDetail(
            account_id=context.account.id,
            document_id=doc.id,
            document_type="medical_leave",
            scope=draft.scope,
            start_date=draft.start_date,
            end_date=draft.end_date,
            rest_days=(draft.end_date - draft.start_date).days + 1,
            include_diagnosis=draft.include_diagnosis,
            diagnosis_text=draft.diagnosis_text if draft.include_diagnosis else None,
            recommendations=draft.recommendations,
        )
        await dao_medical_leave_details.upsert_for_document(db, medical_leave_detail)
    elif isinstance(draft, CreateMedicalCertificateDraftPayload):
        medical_certificate_detail = MedicalCertificateDetail(
            account_id=context.account.id,
            document_id=doc.id,
            document_type="medical_certificate",
            purpose=draft.purpose,
            certificate_body=draft.certificate_body,
            recipient=draft.recipient,
        )
        await dao_medical_certificate_details.upsert_for_document(
            db, medical_certificate_detail
        )
    elif isinstance(draft, CreateSpecialistReferralDraftPayload):
        specialist_referral_detail = SpecialistReferralDetail(
            account_id=context.account.id,
            document_id=doc.id,
            document_type="specialist_referral",
            target_specialty=draft.target_specialty,
            priority=draft.priority,
            referral_reason=draft.referral_reason,
            clinical_summary=draft.clinical_summary,
            studies_summary=draft.studies_summary,
            target_professional_name=draft.target_professional_name,
        )
        await dao_specialist_referral_details.upsert_for_document(
            db, specialist_referral_detail
        )

    copy_kinds = _copy_kinds_for_document_type(doc_type)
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

    state = _to_response(
        doc,
        rx_items,
        order_items,
        artifacts,
        medical_leave=medical_leave_detail,
        medical_certificate=medical_certificate_detail,
        specialist_referral=specialist_referral_detail,
    )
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
    medical_leave = (
        await dao_medical_leave_details.get_for_document(db, context.account.id, doc.id)
        if doc.document_type == "medical_leave"
        else None
    )
    medical_certificate = (
        await dao_medical_certificate_details.get_for_document(
            db, context.account.id, doc.id
        )
        if doc.document_type == "medical_certificate"
        else None
    )
    specialist_referral = (
        await dao_specialist_referral_details.get_for_document(
            db, context.account.id, doc.id
        )
        if doc.document_type == "specialist_referral"
        else None
    )
    artifacts = await dao_artifacts.list_for_document(db, context.account.id, doc.id)
    return Ok(
        _to_response(
            doc,
            rx_items,
            order_items,
            artifacts,
            medical_leave=medical_leave,
            medical_certificate=medical_certificate,
            specialist_referral=specialist_referral,
        )
    )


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
    order_map = await dao_order_items.list_for_documents(
        db, context.account.id, doc_ids
    )
    leave_ids = [row.id for row in rows if row.document_type == "medical_leave"]
    cert_ids = [row.id for row in rows if row.document_type == "medical_certificate"]
    ref_ids = [row.id for row in rows if row.document_type == "specialist_referral"]
    leave_map = (
        await dao_medical_leave_details.list_for_documents(
            db, context.account.id, leave_ids
        )
        if leave_ids
        else {}
    )
    cert_map = (
        await dao_medical_certificate_details.list_for_documents(
            db, context.account.id, cert_ids
        )
        if cert_ids
        else {}
    )
    ref_map = (
        await dao_specialist_referral_details.list_for_documents(
            db, context.account.id, ref_ids
        )
        if ref_ids
        else {}
    )
    artifact_map = await dao_artifacts.list_for_documents(
        db, context.account.id, doc_ids
    )
    items = [
        _to_response(
            row,
            rx_map.get(row.id, []),
            order_map.get(row.id, []),
            artifact_map.get(row.id, []),
            medical_leave=leave_map.get(row.id),
            medical_certificate=cert_map.get(row.id),
            specialist_referral=ref_map.get(row.id),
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
    return Ok([ClinicalDocumentHistoryResponse.model_validate(item) for item in rows])


_DEFAULT_AUTHENTICATE = authenticate
_DEFAULT_ACCOUNT_CONTEXT = account_context


async def clinical_document_scope(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
) -> Result[AccountContext, InvalidCredential | AccessDenied | AccountNotFound]:
    if (
        authenticate is not _DEFAULT_AUTHENTICATE
        or account_context is not _DEFAULT_ACCOUNT_CONTEXT
    ):
        identity = await authenticate(db, credential)
        if isinstance(identity, Err):
            return identity
        scope = await account_context(
            db, identity.value, account_id, require_device=True
        )
    else:
        scope = await get_account_context(
            db, credential, account_id, require_device=True
        )
    if isinstance(scope, Err):
        return scope
    if scope.value.account.status != "active":
        return Err(AccessDenied())
    return scope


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
                    ClinicalDocumentHistoryResponse.model_validate(item)
                    for item in rows
                ],
                total=total,
            )
        )
