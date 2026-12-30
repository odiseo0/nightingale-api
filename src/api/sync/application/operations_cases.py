from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Literal
from uuid import UUID, uuid7

from pydantic import ValidationError

from src.api.accounts.application.accounts_cases import (
    account_context,
    build_account_context_from_row,
    register_own_device,
)
from src.api.accounts.application.invitations_cases import (
    apply_invitation_operation,
    hash_invitation_code,
    invitation_context,
    invitation_target,
    invitation_target_by_code,
    issue_invitation_code_row,
)
from src.api.accounts.application.management_cases import (
    apply_management_operation,
    lock_professional,
)
from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    ClinicalPermissionsPayload,
    InvitationAcceptanceResult,
    InvitationCodeIssuedResponse,
)
from src.api.accounts.domain.errors import (
    AccountNotFound,
    AccountObjectNotFound,
    AccountRuleError,
    DeviceAlreadyRegistered,
    DeviceVersionConflict,
)
from src.api.accounts.domain.policies import operation_policies
from src.api.appointments.application.appointments_cases import (
    apply_appointment_operation,
)
from src.api.appointments.application.schedule_changes import apply_schedule_change
from src.api.audit.application.audit_cases import record_control, record_operation
from src.api.audit.domain.audit import ControlAudit, OperationAudit
from src.api.authorization.application.authorization_cases import authenticate
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.billing.application.charge_cases import (
    apply_charge_operation,
    has_active_charge_for_encounter,
)
from src.api.care_plans.application.plan_cases import apply_care_plan_operation
from src.api.clinical_documents.application.offline_cases import (
    apply_clinical_document_operation,
)
from src.api.clinical_documents.domain.documents import (
    CreatePrescriptionDraftPayload,
    UpdatePrescriptionDraftPayload,
)
from src.api.clinical_records.application.access_cases import (
    clinical_result_allowed,
    clinical_result_section,
)
from src.api.clinical_records.application.allergies_cases import apply_allergy_operation
from src.api.clinical_records.application.antecedents_cases import (
    apply_antecedent_operation,
)
from src.api.clinical_records.application.clinical_cases import apply_clinical_operation
from src.api.clinical_records.application.conditions_cases import (
    apply_condition_operation,
)
from src.api.clinical_records.application.general_exam_cases import (
    apply_general_physical_exam_operation,
)
from src.api.clinical_records.application.immunizations_cases import (
    apply_immunization_operation,
)
from src.api.clinical_records.application.measurements_cases import (
    apply_measurement_operation,
)
from src.api.clinical_records.application.notes_cases import apply_note_operation
from src.api.clinical_records.application.pediatric_cases import (
    apply_pediatric_adolescent_operation,
    apply_pediatric_development_operation,
    apply_pediatric_physical_exam_operation,
    apply_pediatric_screening_operation,
)
from src.api.clinical_records.domain.allergies import (
    CreatePatientAllergyIntolerancePayload,
)
from src.api.clinical_records.domain.conditions import (
    CreatePatientConditionPayload,
    SetPatientClinicalSectionReviewPayload,
)
from src.api.clinical_records.domain.notes import CreatePatientNotePayload
from src.api.clinical_records.domain.pediatric_development import (
    ASQ3_DOMAIN_SCORE_FIELDS,
    RecordPediatricDevelopmentAssessmentPayload,
    RecordPediatricScreeningPayload,
)
from src.api.diagnostic_results.application.report_cases import (
    AttachmentStorageUnavailableError,
    apply_diagnostic_operation,
    persist_report_attachment_upload,
    preflight_report_attachment_upload,
    resolve_report_attachment_conflict,
)
from src.api.diagnostic_results.domain.results import (
    ReportAttachmentResponse,
    ReportAttachmentUploadInput,
    validate_attachment_bytes,
)
from src.api.encounters.application.addenda_cases import (
    apply_encounter_addendum_operation,
)
from src.api.encounters.application.diagnoses_cases import (
    apply_encounter_diagnosis_operation,
)
from src.api.encounters.application.encounters_cases import apply_encounter_operation
from src.api.encounters.domain.encounters import CreatePatientEncounterPayload
from src.api.inventory.application.dispatch_cases import apply_inventory_operation
from src.api.medications.application.medication_cases import (
    apply_declared_medication_operation,
)
from src.api.medications.domain.medications import DeclarePatientMedicationPayload
from src.api.patients.application.contacts_cases import (
    apply_contact_operation,
)
from src.api.patients.application.patients_cases import (
    apply_patient_operation,
)
from src.api.patients.domain.patients import RegisterPatientPayload
from src.api.schedule.application.blocks_cases import (
    block_permission,
    block_projection_accounts,
)
from src.api.services.application.offers_cases import (
    apply_offer_operation,
)
from src.api.services.application.services_cases import (
    apply_service_operation,
    service_permission,
    service_projection_accounts,
)
from src.api.services.domain.offers import ServiceOfferResponse
from src.api.specialties.application.odontogram_cases import apply_dental_operation
from src.api.specialties.application.template_cases import apply_specialty_operation
from src.api.subscriptions.application.access_cases import (
    CommerciallySuspended,
    check_commercial_state,
    ensure_commercially_available,
)
from src.api.sync.domain.errors import OperationNotFound, ResultExpired
from src.api.sync.domain.operations import (
    ALLERGY_SCHEMAS,
    ANTECEDENT_SCHEMAS,
    APPOINTMENT_SCHEMAS,
    BILLING_CHARGE_SCHEMAS,
    BLOCK_SCHEMAS,
    CARE_PLAN_SCHEMAS,
    CLINICAL_DOCUMENT_SCHEMAS,
    CONDITION_SCHEMAS,
    CONTACT_SCHEMAS,
    DENTAL_SCHEMAS,
    DIAGNOSTIC_SCHEMAS,
    ENCOUNTER_ADDENDUM_SCHEMAS,
    ENCOUNTER_DIAGNOSIS_SCHEMAS,
    ENCOUNTER_SCHEMAS,
    EXCEPTION_SCHEMAS,
    GENERAL_PHYSICAL_EXAM_SCHEMAS,
    IMMUNIZATION_SCHEMAS,
    INVENTORY_SCHEMAS,
    MEASUREMENT_SCHEMAS,
    MEDICATION_SCHEMAS,
    NOTE_SCHEMAS,
    OFFER_SCHEMAS,
    PEDIATRIC_ADOLESCENT_SCHEMAS,
    PEDIATRIC_DEVELOPMENT_SCHEMAS,
    PEDIATRIC_PHYSICAL_EXAM_SCHEMAS,
    PEDIATRIC_SCREENING_SCHEMAS,
    RULE_SCHEMAS,
    SERVICE_SCHEMAS,
    SPECIALTY_SCHEMAS,
    OperationBatch,
    OperationBatchResult,
    OperationEnvelope,
    OperationRecord,
    OperationResult,
    OperationState,
)
from src.api.sync.repository.dao import dao_changes, dao_heads, dao_receipts
from src.core import Err, Ok, Result
from src.core.constants import MAX_ATTACHMENT_BYTES
from src.core.db import DAOError, DAOIntegrityError, is_bound_session, transaction
from src.core.schema import ApiError, BaseModel
from src.core.schema.http import FieldError
from src.core.services import report_storage
from src.core.services.device_tokens import parse_token
from src.core.utils.utils import Empty

_logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.api.sync.repository.models import AccountSyncHead


async def _encounter_billing_linked_children(
    db: AsyncSession, account_id: UUID, encounter_id: UUID
) -> list[str]:
    if await has_active_charge_for_encounter(db, account_id, encounter_id):
        return ["patient_charges"]
    return []


def operation_result(
    operation_id: UUID,
    correlation_id: UUID,
    status: Literal["accepted", "conflict", "rejected", "retryable_failure"],
    code: str | None = None,
    version: int | None = None,
    state: OperationState | Mapping[str, object] | None = None,
    details: tuple[tuple[str, str], ...] = (),
) -> OperationResult:
    try:
        return OperationResult(
            operation_id=operation_id,
            status=status,
            entity_version=version,
            state=state,
            error=None
            if code is None
            else ApiError(
                code=code,
                message="No se puede completar la operación",
                correlation_id=correlation_id,
                details=[
                    FieldError(loc=[field, label], code=label)
                    for field, label in details
                ],
            ),
        )
    except ValidationError as error:
        raise DAOError("El resultado no cumple su esquema") from error


@dataclass(slots=True)
class _SyncHead:
    account_id: UUID
    last_sequence: int
    retained_from_sequence: int
    permission_epoch: int
    date_added: datetime
    date_updated: datetime


_DEFAULT_AUTHENTICATE = authenticate
_DEFAULT_ACCOUNT_CONTEXT = account_context
_DEFAULT_DAO_HEADS = dao_heads
_DEFAULT_ENSURE_COMMERCIAL = ensure_commercially_available


async def authorized_context(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID | None,
    registration: bool = False,
    invitation_id: UUID | None = None,
    redeem_token_hash: bytes | None = None,
    authenticated_actor=None,
    allow_inactive: bool = False,
    related_device_id: UUID | None = None,
    professional: bool = False,
    catalog: bool = False,
    entity_key=None,
    own_service: bool = False,
    blocks: bool = False,
    check_commercial: bool = True,
    lock_head: bool = True,
) -> Result[
    tuple[AccountContext, AccountSyncHead],
    InvalidCredential
    | AccountNotFound
    | AccountObjectNotFound
    | AccountRuleError
    | AccessDenied
    | CommerciallySuspended,
]:
    if (
        credential
        and account_id is not None
        and not lock_head
        and not registration
        and invitation_id is None
        and redeem_token_hash is None
        and related_device_id is None
        and not professional
        and not catalog
        and not blocks
        and not own_service
        and is_bound_session(db)
        and authenticate is _DEFAULT_AUTHENTICATE
        and account_context is _DEFAULT_ACCOUNT_CONTEXT
        and dao_heads is _DEFAULT_DAO_HEADS
        and ensure_commercially_available is _DEFAULT_ENSURE_COMMERCIAL
    ):
        parsed = parse_token(credential)
        if parsed is None:
            return Err(InvalidCredential())
        token_id, fingerprint = parsed
        fused = await dao_heads.get_authorized_sync_context(
            db,
            token_id,
            account_id,
            check_commercial=check_commercial,
        )
        if fused is not Empty:
            built = build_account_context_from_row(
                fused, require_device=True, fingerprint=fingerprint
            )
            match built:
                case Ok(context):
                    pass
                case Err(error):
                    return Err(error)
            if (
                context.account.status != "active"
                and not (allow_inactive and context.owner)
            ) or context.device_status == "revoked":
                return Err(AccessDenied())
            if check_commercial:
                commercially = check_commercial_state(
                    fused["subscription_status"], fused["subscription_period_ends_at"]
                )
                if isinstance(commercially, Err):
                    return Err(commercially.error)
            head_row = _SyncHead(
                account_id=fused["head_account_id"],
                last_sequence=fused["last_sequence"],
                retained_from_sequence=fused["retained_from_sequence"],
                permission_epoch=fused["permission_epoch"],
                date_added=fused["head_created_at"],
                date_updated=fused["head_updated_at"],
            )
            return Ok((context, head_row))

    if authenticated_actor is not None:
        actor = authenticated_actor
    else:
        identity = await authenticate(
            db, credential, related_device_id=related_device_id
        )

        match identity:
            case Ok(actor):
                pass
            case Err(error):
                return Err(error)

    if invitation_id is not None and account_id is None:
        target = await invitation_target(db, actor, invitation_id)

        if isinstance(target, Err):
            return target

        account_id = target.value

    # Identity first, then account control, business rows and receipt. Refresh
    # after waiting: another writer may have changed this account's access.
    # https://www.postgresql.org/docs/18/explicit-locking.html#LOCKING-ROWS
    if professional or catalog or blocks:
        await lock_professional(db, account_id)

    if catalog:
        targets = await service_projection_accounts(db, actor, account_id, entity_key)

        for target in targets:
            await dao_heads.lock_account(db, target)

    if blocks:
        for target in await block_projection_accounts(db, actor, account_id):
            await dao_heads.lock_account(db, target)

    head = (
        await dao_heads.lock_account(db, account_id)
        if lock_head
        else await dao_heads.get_for_account(db, account_id)
    )

    if head is Empty:
        return Err(AccountNotFound(account_id))

    permission = (
        await invitation_context(
            db,
            actor,
            account_id,
            invitation_id,
            redeem_token_hash=redeem_token_hash,
        )
        if invitation_id is not None
        else await account_context(
            db, actor, account_id, require_device=not registration
        )
    )

    match permission:
        case Ok(context):
            pass
        case Err(error):
            return Err(error)

    if (
        context.account.status != "active" and not (allow_inactive and context.owner)
    ) or context.device_status == "revoked":
        return Err(AccessDenied())

    # Commercial gate after personal authorization (D24): suspension blocks new
    # operational writes without touching roles, tokens or clinical permissions.
    if check_commercial:
        commercially = await ensure_commercially_available(db, account_id)

        if isinstance(commercially, Err):
            return Err(commercially.error)

    if own_service:
        permission = await service_permission(db, context)

        if isinstance(permission, Err):
            return permission

    return Ok((context, head))


async def _assert_receipt_confidentiality_access(
    db: AsyncSession,
    context: AccountContext,
    receipt: object,
    *,
    entity_type: str | None = None,
    entity_key: object | None = None,
) -> bool:
    """Return True if the caller may read this receipt; False if LOPNNA confidential blocks them."""
    if context.owner:
        return True
    result_json = getattr(receipt, "result_json", None)
    raw_state = result_json.get("state") if isinstance(result_json, dict) else None
    if isinstance(raw_state, dict) and (
        raw_state.get("isAdolescentConfidential") is True
        or raw_state.get("isConfidential") is True
    ):
        return False
    etype = entity_type or getattr(receipt, "entity_type", None)
    ekey = (
        entity_key if entity_key is not None else getattr(receipt, "entity_key", None)
    )
    if etype not in (
        "clinical_encounter",
        "clinical_encounter_addendum",
        "encounter_diagnosis",
        "patient_note",
        "pediatric_adolescent_assessment",
    ) or not isinstance(ekey, str):
        return True
    try:
        eid = UUID(ekey)
    except ValueError:
        return True
    from src.api.clinical_records.application.notes_cases import is_note_confidential
    from src.api.clinical_records.application.pediatric_cases import (
        is_adolescent_assessment_confidential,
    )
    from src.api.encounters.application.addenda_cases import (
        is_encounter_addendum_confidential,
    )
    from src.api.encounters.application.diagnoses_cases import (
        is_encounter_diagnosis_confidential,
    )
    from src.api.encounters.application.encounters_cases import (
        is_encounter_confidential,
    )

    if etype == "clinical_encounter":
        return not await is_encounter_confidential(db, context.account.id, eid)
    if etype == "clinical_encounter_addendum":
        return not await is_encounter_addendum_confidential(db, context.account.id, eid)
    if etype == "encounter_diagnosis":
        return not await is_encounter_diagnosis_confidential(
            db, context.account.id, eid
        )
    if etype == "patient_note":
        return not await is_note_confidential(db, context.account.id, eid)
    return not await is_adolescent_assessment_confidential(db, context.account.id, eid)


def _operation_fingerprint(
    operation: OperationEnvelope,
    payload: BaseModel | None,
    *,
    legacy_correction: bool = False,
    canonical_base: dict[str, object] | None = None,
) -> bytes:
    if payload is None:
        canonical = operation.model_dump(mode="json", by_alias=True)
    else:
        canonical = (
            dict(canonical_base)
            if canonical_base is not None
            else operation.model_dump(mode="json", by_alias=True, exclude={"payload"})
        )

    if payload is not None:
        # Keep pre-medication/pre-care-plan receipts and explicit/default read_write equivalent.
        exclude_fields: dict[str, object] = {}
        if (
            isinstance(payload, ClinicalPermissionsPayload)
            and payload.clinical_permissions.declared_medications == "read_write"
            and payload.clinical_permissions.care_plans == "read_write"
            and payload.clinical_permissions.diagnostic_reports == "read_write"
            and payload.clinical_permissions.specialty_templates == "read_write"
        ):
            exclude_fields["clinical_permissions"] = {
                "declared_medications",
                "care_plans",
                "diagnostic_reports",
                "specialty_templates",
            }
        # Keep pre-pediatrics-VE receipts equivalent when newly added optional fields hold legacy defaults.
        if isinstance(payload, RegisterPatientPayload) and payload.home_address is None:
            exclude_fields["home_address"] = True
        elif (
            isinstance(payload, CreatePatientAllergyIntolerancePayload)
            and payload.reaction_severity is None
        ):
            exclude_fields["reaction_severity"] = True
        elif (
            isinstance(payload, DeclarePatientMedicationPayload)
            and payload.medication_category is None
        ):
            exclude_fields["medication_category"] = True
        elif isinstance(payload, CreatePatientEncounterPayload):
            for field_name, legacy_default in (
                ("encounter_kind", "general"),
                ("informant_contact_id", None),
                ("ice_ideas", None),
                ("ice_concerns", None),
                ("ice_expectations", None),
                ("why_now_note", None),
                ("socrates_summary", None),
                ("is_adolescent_confidential", False),
            ):
                if getattr(payload, field_name) == legacy_default:
                    exclude_fields[field_name] = True
        elif (
            isinstance(payload, CreatePatientNotePayload)
            and payload.is_adolescent_confidential is False
        ):
            exclude_fields["is_adolescent_confidential"] = True
        elif isinstance(payload, CreatePatientConditionPayload):
            for field_name in ("icd10_code", "icd10_display"):
                if getattr(payload, field_name) is None:
                    exclude_fields[field_name] = True
        elif isinstance(payload, RecordPediatricDevelopmentAssessmentPayload):
            for field_name, legacy_default in (
                ("milestones_achieved_codes", []),
                ("milestones_pending_codes", []),
                ("executive_function_notes", None),
            ):
                if getattr(payload, field_name) == legacy_default:
                    exclude_fields[field_name] = True
        elif isinstance(payload, RecordPediatricScreeningPayload):
            for field_name in (
                "self_harm_ideation_positive",
                *ASQ3_DOMAIN_SCORE_FIELDS,
            ):
                if getattr(payload, field_name) is None:
                    exclude_fields[field_name] = True
        elif isinstance(
            payload, (CreatePrescriptionDraftPayload, UpdatePrescriptionDraftPayload)
        ):
            payload_items = payload.items or []
            default_items = {
                idx: {"dose_basis_mode"}
                for idx, item in enumerate(payload_items)
                if item.dose_basis_mode == "per_day"
            }
            if default_items:
                exclude_fields["items"] = default_items
        partial = (
            operation.action.startswith("Update")
            or operation.action == "CorrectPatientMeasurement"
            or operation.action == "SetPatientPerinatalProfile"
            or operation.action == "SetMemberPermissions"
        )
        canonical["payload"] = payload.model_dump(
            mode="json",
            by_alias=True,
            exclude_unset=partial and not legacy_correction,
            exclude=exclude_fields or None,
        )

    return hashlib.sha256(
        json.dumps(
            canonical,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    ).digest()


_ACTION_ENTITY_TYPES: dict[str, str] = {
    "RegisterAccountDevice": "account_device",
    "CreateInvitation": "invitation",
    "RevokeInvitation": "invitation",
    "SetMembershipStatus": "membership",
    "SetMemberClinicalPermissions": "membership",
    "SetMemberBillingPermissions": "membership",
    "SetMemberClinicalDocumentPermissions": "membership",
    "SetMemberInventoryPermissions": "membership",
    "SetMemberPermissions": "membership",
    "UpdateAccountDetails": "account",
    "UpdateAccountPolicy": "account",
    "UpdateAccountSpecialtyModules": "account",
    "SetAccountStatus": "account",
    "UpdateProfessionalProfile": "professional",
    "RevokeAccountDevice": "account_device",
    "RestoreAccountDevice": "account_device",
    "RegisterPatient": "patient_profile",
    "UpdatePatientProfile": "patient_profile",
    "SetPatientProfileStatus": "patient_profile",
    "SetPatientCompletion": "patient_profile",
    "AddPatientIdentifier": "patient_identifier",
    "SetPatientSexAtBirth": "patient_clinical_profile",
    "SetPatientPerinatalProfile": "patient_clinical_profile",
    "CreatePatientCondition": "patient_condition",
    "UpdatePatientCondition": "patient_condition",
    "InvalidatePatientCondition": "patient_condition",
    "SetPatientClinicalSectionReview": "patient_clinical_section_review",
    "CreatePatientAllergyIntolerance": "patient_allergy_intolerance",
    "UpdatePatientAllergyIntolerance": "patient_allergy_intolerance",
    "InvalidatePatientAllergyIntolerance": "patient_allergy_intolerance",
    "CreatePatientEncounter": "clinical_encounter",
    "UpdatePatientEncounter": "clinical_encounter",
    "ClosePatientEncounter": "clinical_encounter",
    "InvalidatePatientEncounter": "clinical_encounter",
    "AddPatientEncounterAddendum": "clinical_encounter_addendum",
    "AddEncounterDiagnosis": "encounter_diagnosis",
    "UpdateEncounterDiagnosis": "encounter_diagnosis",
    "InvalidateEncounterDiagnosis": "encounter_diagnosis",
    "CreatePatientNote": "patient_note",
    "UpdatePatientNote": "patient_note",
    "InvalidatePatientNote": "patient_note",
    "RecordPatientMeasurement": "patient_measurement",
    "CorrectPatientMeasurement": "patient_measurement",
    "InvalidatePatientMeasurement": "patient_measurement",
    "RecordPatientImmunization": "patient_immunization",
    "UpdatePatientImmunization": "patient_immunization",
    "InvalidatePatientImmunization": "patient_immunization",
    "CreatePatientAntecedent": "patient_antecedent",
    "UpdatePatientAntecedent": "patient_antecedent",
    "InvalidatePatientAntecedent": "patient_antecedent",
    "DeclarePatientMedication": "declared_medication",
    "CreatePatientCarePlan": "care_plan",
    "UpdatePatientCarePlan": "care_plan",
    "InvalidatePatientCarePlan": "care_plan",
    "AddCarePlanGoal": "care_plan_goal",
    "UpdateCarePlanGoal": "care_plan_goal",
    "EvaluateCarePlanGoal": "care_plan_goal",
    "InvalidateCarePlanGoal": "care_plan_goal",
    "AddCarePlanAction": "care_plan_action",
    "UpdateCarePlanAction": "care_plan_action",
    "CompleteCarePlanAction": "care_plan_action",
    "InvalidateCarePlanAction": "care_plan_action",
    "AddCarePlanReview": "care_plan_review",
    "InvalidateCarePlanReview": "care_plan_review",
    "CreateDiagnosticReport": "diagnostic_report",
    "UpdateDiagnosticReport": "diagnostic_report",
    "CorrectDiagnosticReport": "diagnostic_report",
    "AddDiagnosticReportResult": "diagnostic_report_result",
    "UpdateDiagnosticReportResult": "diagnostic_report_result",
    "InvalidateDiagnosticReportResult": "diagnostic_report_result",
    "InvalidateReportAttachment": "report_attachment",
    "CreateSpecialtyTemplate": "specialty_template",
    "UpdateSpecialtyTemplate": "specialty_template",
    "RetireSpecialtyTemplate": "specialty_template",
    "CaptureSpecialtyRecord": "specialty_record",
    "UpdateSpecialtyRecord": "specialty_record",
    "InvalidateSpecialtyRecord": "specialty_record",
    "RecordDentalFinding": "dental_finding",
    "UpdateDentalFinding": "dental_finding",
    "ResolveDentalFinding": "dental_finding",
    "InvalidateDentalFinding": "dental_finding",
    "AddDentalTreatment": "dental_treatment",
    "UpdateDentalTreatment": "dental_treatment",
    "InvalidateDentalTreatment": "dental_treatment",
    "UpdatePatientDeclaredMedication": "declared_medication",
    "ReviewPatientDeclaredMedication": "declared_medication",
    "InvalidatePatientDeclaredMedication": "declared_medication",
    "RecordPediatricDevelopmentAssessment": "pediatric_development_assessment",
    "UpdatePediatricDevelopmentAssessment": "pediatric_development_assessment",
    "InvalidatePediatricDevelopmentAssessment": "pediatric_development_assessment",
    "RecordPediatricScreening": "pediatric_screening",
    "UpdatePediatricScreening": "pediatric_screening",
    "InvalidatePediatricScreening": "pediatric_screening",
    "RecordPediatricPhysicalExam": "pediatric_physical_exam",
    "UpdatePediatricPhysicalExam": "pediatric_physical_exam",
    "InvalidatePediatricPhysicalExam": "pediatric_physical_exam",
    "CaptureGeneralPhysicalExam": "general_physical_exam",
    "UpdateGeneralPhysicalExam": "general_physical_exam",
    "InvalidateGeneralPhysicalExam": "general_physical_exam",
    "RecordPediatricAdolescentAssessment": "pediatric_adolescent_assessment",
    "UpdatePediatricAdolescentAssessment": "pediatric_adolescent_assessment",
    "InvalidatePediatricAdolescentAssessment": "pediatric_adolescent_assessment",
    "RecordDentalPeriodontalChart": "dental_periodontal_chart",
    "UpdateDentalPeriodontalChart": "dental_periodontal_chart",
    "InvalidateDentalPeriodontalChart": "dental_periodontal_chart",
    "RecordDentalSessionNote": "dental_session_note",
    "UpdateDentalSessionNote": "dental_session_note",
    "InvalidateDentalSessionNote": "dental_session_note",
    "CreateDentalLabOrder": "dental_lab_order",
    "UpdateDentalLabOrder": "dental_lab_order",
    "InvalidateDentalLabOrder": "dental_lab_order",
    "RecordPediatricDentalPreventive": "pediatric_dental_preventive_record",
    "UpdatePediatricDentalPreventive": "pediatric_dental_preventive_record",
    "InvalidatePediatricDentalPreventive": "pediatric_dental_preventive_record",
    "CreateInventoryLocation": "inventory_location",
    "UpdateInventoryLocation": "inventory_location",
    "SetInventoryLocationStatus": "inventory_location",
    "CreateInventorySupplier": "inventory_supplier",
    "UpdateInventorySupplier": "inventory_supplier",
    "SetInventorySupplierStatus": "inventory_supplier",
    "CreateInventoryItem": "inventory_item",
    "UpdateInventoryItem": "inventory_item",
    "SetInventoryItemStatus": "inventory_item",
    "ApplyInventoryTemplate": "inventory_item",
    "RecordInventoryUsage": "inventory_item",
    "RecordInventoryWaste": "inventory_item",
    "RecordInventoryRestockIn": "inventory_item",
    "SubmitInventoryCycleCount": "inventory_item",
    "UpdateInventoryInstrumentStatus": "inventory_item",
    "SetInventoryBatchQuarantine": "inventory_batch",
    "CreateInventoryRestockOrder": "inventory_restock_order",
    "UpdateInventoryRestockOrder": "inventory_restock_order",
    "MarkInventoryRestockOrderSent": "inventory_restock_order",
    "ReceiveInventoryRestockOrder": "inventory_restock_order",
    "CancelInventoryRestockOrder": "inventory_restock_order",
}


_ARRIVAL_ONLY_APPOINTMENT_ACTIONS = frozenset(
    {
        "CheckInAppointment",
        "StartAppointmentConsultation",
        "CheckOutAppointment",
    }
)


async def accept_operation(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID | None,
    operation: OperationEnvelope,
    correlation_id: UUID,
    *,
    internal_invitation: bool = False,
    redeem_lookup: bool = False,
    redeem_token_hash: bytes | None = None,
    pre_accepted_ids: set[UUID] | None = None,
) -> Result[
    OperationResult,
    InvalidCredential
    | AccountNotFound
    | AccountObjectNotFound
    | AccountRuleError
    | AccessDenied
    | CommerciallySuspended
    | ResultExpired,
]:
    canonical = operation.model_dump(mode="json", by_alias=True, exclude={"payload"})
    payload = operation.validated_payload()
    fingerprint = _operation_fingerprint(operation, payload, canonical_base=canonical)

    async with transaction(db):
        pre_authenticated_actor = None
        if redeem_lookup:
            # Authenticate before token validation so unauthenticated requests always get 401.
            identity = await authenticate(db, credential)
            match identity:
                case Ok(verified_actor):
                    pre_authenticated_actor = verified_actor
                case Err(error):
                    return Err(error)
            if redeem_token_hash is None:
                return Err(AccountObjectNotFound())
            target = await invitation_target_by_code(db, redeem_token_hash)
            if isinstance(target, Err):
                return target
            account_id, resolved_invitation_id = target.value
            operation = operation.model_copy(
                update={"entity_key": resolved_invitation_id}
            )
            canonical = operation.model_dump(
                mode="json", by_alias=True, exclude={"payload"}
            )
            fingerprint = _operation_fingerprint(
                operation, payload, canonical_base=canonical
            )

        policy = operation_policies().get(operation.action)
        object_rule = None if policy is None else policy.object_rule
        scope = await authorized_context(
            db,
            credential,
            account_id,
            registration=operation.action == "RegisterAccountDevice",
            invitation_id=operation.entity_key if internal_invitation else None,
            redeem_token_hash=redeem_token_hash if redeem_lookup else None,
            authenticated_actor=pre_authenticated_actor,
            allow_inactive=operation.action == "SetAccountStatus",
            related_device_id=operation.entity_key
            if isinstance(operation.entity_key, UUID)
            and operation.action in ("RevokeAccountDevice", "RestoreAccountDevice")
            else None,
            professional=operation.action in RULE_SCHEMAS
            or (
                operation.action in APPOINTMENT_SCHEMAS
                and operation.action not in _ARRIVAL_ONLY_APPOINTMENT_ACTIONS
            )
            or operation.action in EXCEPTION_SCHEMAS
            or object_rule == "own_offer"
            or operation.action == "UpdateAccountDetails"
            or object_rule == "own_professional",
            catalog=object_rule == "own_catalog",
            entity_key=operation.entity_key,
            own_service=object_rule in ("own_catalog", "own_offer"),
            blocks=object_rule == "block",
        )

        match scope:
            case Ok((context, head)):
                pass
            case Err(error):
                return Err(error)

        actor = context.actor
        account_id = context.account.id
        clinical_section = clinical_result_section(operation.action, payload)

        if clinical_section is not None and not clinical_result_allowed(
            context, clinical_section
        ):
            return Err(AccessDenied())

        if object_rule == "block" and isinstance(operation.entity_key, UUID):
            permission = await block_permission(db, context, operation.entity_key)

            if isinstance(permission, Err):
                return permission

        if policy is not None and policy.owner_only and not context.owner:
            return Err(AccessDenied())

        if (
            policy is not None
            and policy.billing is not None
            and not context.owner
            and not context.billing_permissions.granted(policy.billing)
        ):
            return Err(AccessDenied())

        if (
            policy is not None
            and policy.clinical_document is not None
            and not context.owner
            and not context.clinical_document_permissions.granted(
                policy.clinical_document
            )
        ):
            return Err(AccessDenied())

        if (
            policy is not None
            and policy.inventory is not None
            and not context.owner
            and not context.inventory_permissions.granted(policy.inventory)
        ):
            return Err(AccessDenied())

        if (
            operation.action == "RegisterAccountDevice"
            and context.device_status is None
            and operation.entity_key != actor.device_id
        ):
            return Err(AccessDenied())

        now = await dao_heads.get_server_time(db)
        receipt = await dao_receipts.get_by(
            db,
            where={
                "account_id": account_id,
                "actor_user_id": actor.user_id,
                "operation_id": operation.operation_id,
            },
            execution_options={"populate_existing": True},
        )

        if receipt is not Empty:
            if (
                clinical_section is not None
                and receipt.clinical_section != clinical_section
            ):
                return Err(AccessDenied())

            matches = receipt.request_hash == fingerprint
            if (
                not matches
                and operation.action == "CorrectPatientMeasurement"
                and payload is not None
            ):
                matches = receipt.request_hash == _operation_fingerprint(
                    operation, payload, legacy_correction=True
                )

            if not matches:
                return Ok(
                    operation_result(
                        operation.operation_id,
                        correlation_id,
                        "conflict",
                        "IDEMPOTENCY_CONFLICT",
                    )
                )

            if receipt.result_json is None or now >= receipt.result_expires_at:
                return Err(ResultExpired())

            if not await _assert_receipt_confidentiality_access(
                db,
                context,
                receipt,
                entity_key=str(operation.entity_key)
                if operation.entity_key is not None
                else None,
            ):
                return Err(AccessDenied())

            original = OperationRecord.model_validate(receipt.result_json)

            if clinical_section is not None:
                await record_control(
                    db,
                    ControlAudit(
                        account_id=account_id,
                        actor_user_id=actor.user_id,
                        actor_device_id=actor.device_id,
                        action="ReadOperationResult",
                        object_type="operation_result",
                        object_key=str(operation.operation_id),
                        outcome="accepted",
                        correlation_id=correlation_id,
                        occurred_at=now,
                    ),
                )

            return Ok(
                OperationResult(
                    operation_id=operation.operation_id,
                    status="duplicate",
                    entity_version=original.entity_version,
                    state=original.state,
                    error=original.error,
                    original_result=original,
                )
            )

        # A new installation can read its own past receipt only when already
        # authorized; it cannot use registration to inspect another device.
        if (
            operation.action == "RegisterAccountDevice"
            and operation.entity_key != actor.device_id
        ):
            return Err(AccessDenied())

        result = None

        if operation.depends_on:
            local_accepted = pre_accepted_ids or set()
            missing_deps = [
                dependency
                for dependency in operation.depends_on
                if dependency not in local_accepted
            ]
            accepted = (
                await dao_receipts.accepted_ids(
                    db, account_id, actor.user_id, missing_deps
                )
                if missing_deps
                else set()
            )
            if any(
                dependency not in local_accepted and dependency not in accepted
                for dependency in operation.depends_on
            ):
                result = operation_result(
                    operation.operation_id,
                    correlation_id,
                    "rejected",
                    "DEPENDENCY_FAILED",
                )

        entity_type = _ACTION_ENTITY_TYPES.get(
            operation.action, "invitation" if internal_invitation else "unknown"
        )
        changes = []
        permission_changed = policy is not None and policy.changes_scope

        if operation.action in CONTACT_SCHEMAS:
            entity_type = (
                "patient_contact"
                if "Relationship" in operation.action
                else "contact_person"
            )

        if operation.action in SERVICE_SCHEMAS:
            entity_type = "service"

        if operation.action in BILLING_CHARGE_SCHEMAS:
            entity_type = "billing_charge"

        if operation.action in CLINICAL_DOCUMENT_SCHEMAS:
            entity_type = "clinical_document"

        if operation.action in OFFER_SCHEMAS:
            entity_type = "service_offer"

        if operation.action in RULE_SCHEMAS:
            entity_type = "schedule_rule"

        if operation.action in EXCEPTION_SCHEMAS:
            entity_type = "schedule_exception"

        if operation.action in BLOCK_SCHEMAS:
            entity_type = "schedule_block"

        if operation.action in APPOINTMENT_SCHEMAS:
            entity_type = "appointment"

        if result is None:
            if (
                operation.action in RULE_SCHEMAS
                or operation.action in EXCEPTION_SCHEMAS
                or operation.action in BLOCK_SCHEMAS
                or operation.action in APPOINTMENT_SCHEMAS
                or operation.action in CONDITION_SCHEMAS
                or operation.action in ALLERGY_SCHEMAS
                or operation.action in ENCOUNTER_SCHEMAS
                or operation.action in ENCOUNTER_ADDENDUM_SCHEMAS
                or operation.action in ENCOUNTER_DIAGNOSIS_SCHEMAS
                or operation.action in NOTE_SCHEMAS
                or operation.action in MEASUREMENT_SCHEMAS
                or operation.action in IMMUNIZATION_SCHEMAS
                or operation.action in PEDIATRIC_DEVELOPMENT_SCHEMAS
                or operation.action in PEDIATRIC_SCREENING_SCHEMAS
                or operation.action in PEDIATRIC_PHYSICAL_EXAM_SCHEMAS
                or operation.action in GENERAL_PHYSICAL_EXAM_SCHEMAS
                or operation.action in PEDIATRIC_ADOLESCENT_SCHEMAS
                or operation.action in ANTECEDENT_SCHEMAS
                or operation.action in MEDICATION_SCHEMAS
                or operation.action in CARE_PLAN_SCHEMAS
                or operation.action in DIAGNOSTIC_SCHEMAS
                or operation.action in SPECIALTY_SCHEMAS
                or operation.action in DENTAL_SCHEMAS
                or operation.action in OFFER_SCHEMAS
                or operation.action in SERVICE_SCHEMAS
                or operation.action in BILLING_CHARGE_SCHEMAS
                or operation.action in CLINICAL_DOCUMENT_SCHEMAS
                or operation.action in INVENTORY_SCHEMAS
                or operation.action in CONTACT_SCHEMAS
                or operation.action
                in (
                    "CreateInvitation",
                    "RevokeInvitation",
                    "SetMembershipStatus",
                    "SetMemberClinicalPermissions",
                    "SetMemberBillingPermissions",
                    "SetMemberClinicalDocumentPermissions",
                    "SetMemberInventoryPermissions",
                    "SetMemberPermissions",
                    "UpdateAccountDetails",
                    "UpdateAccountPolicy",
                    "UpdateAccountSpecialtyModules",
                    "SetAccountStatus",
                    "RevokeAccountDevice",
                    "RestoreAccountDevice",
                    "UpdateProfessionalProfile",
                    "RegisterPatient",
                    "UpdatePatientProfile",
                    "SetPatientProfileStatus",
                    "SetPatientCompletion",
                    "AddPatientIdentifier",
                    "SetPatientSexAtBirth",
                    "SetPatientPerinatalProfile",
                )
                or internal_invitation
            ):
                if (
                    operation.action in CONDITION_SCHEMAS
                    or operation.action in ALLERGY_SCHEMAS
                    or operation.action in ENCOUNTER_SCHEMAS
                    or operation.action in ENCOUNTER_ADDENDUM_SCHEMAS
                    or operation.action in ENCOUNTER_DIAGNOSIS_SCHEMAS
                    or operation.action in NOTE_SCHEMAS
                    or operation.action in MEASUREMENT_SCHEMAS
                    or operation.action in IMMUNIZATION_SCHEMAS
                    or operation.action in PEDIATRIC_DEVELOPMENT_SCHEMAS
                    or operation.action in PEDIATRIC_SCREENING_SCHEMAS
                    or operation.action in PEDIATRIC_PHYSICAL_EXAM_SCHEMAS
                    or operation.action in GENERAL_PHYSICAL_EXAM_SCHEMAS
                    or operation.action in PEDIATRIC_ADOLESCENT_SCHEMAS
                    or operation.action in ANTECEDENT_SCHEMAS
                    or operation.action in MEDICATION_SCHEMAS
                    or operation.action in CARE_PLAN_SCHEMAS
                    or operation.action in DIAGNOSTIC_SCHEMAS
                    or operation.action in SPECIALTY_SCHEMAS
                    or operation.action in DENTAL_SCHEMAS
                    or operation.action in CLINICAL_DOCUMENT_SCHEMAS
                    or operation.action in INVENTORY_SCHEMAS
                    or operation.action
                    in (
                        "SetPatientSexAtBirth",
                        "SetPatientPerinatalProfile",
                        "SetMemberPermissions",
                        "SetMemberClinicalPermissions",
                        "SetMemberBillingPermissions",
                        "SetMemberClinicalDocumentPermissions",
                        "SetMemberInventoryPermissions",
                    )
                ) and not isinstance(operation.entity_key, UUID):
                    return Err(AccountRuleError("VALIDATION_ERROR"))

                apply_condition = (
                    apply_allergy_operation
                    if operation.action == "SetPatientClinicalSectionReview"
                    and isinstance(payload, SetPatientClinicalSectionReviewPayload)
                    and payload.section == "allergies"
                    else apply_condition_operation
                )
                handlers = (
                    (
                        APPOINTMENT_SCHEMAS,
                        lambda: apply_appointment_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                        ),
                    ),
                    (
                        set(BLOCK_SCHEMAS)
                        | set(EXCEPTION_SCHEMAS)
                        | set(RULE_SCHEMAS)
                        | {"UpdateAccountDetails"},
                        lambda: apply_schedule_change(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                        ),
                    ),
                    (
                        OFFER_SCHEMAS,
                        lambda: apply_offer_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                        ),
                    ),
                    (
                        SERVICE_SCHEMAS,
                        lambda: apply_service_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                        ),
                    ),
                    (
                        BILLING_CHARGE_SCHEMAS,
                        lambda: apply_charge_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                        ),
                    ),
                    (
                        CLINICAL_DOCUMENT_SCHEMAS,
                        lambda: apply_clinical_document_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation_id=operation.operation_id,
                        ),
                    ),
                    (
                        INVENTORY_SCHEMAS,
                        lambda: apply_inventory_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation_id=operation.operation_id,
                        ),
                    ),
                    (
                        CONTACT_SCHEMAS,
                        lambda: apply_contact_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                        ),
                    ),
                    (
                        ANTECEDENT_SCHEMAS,
                        lambda: apply_antecedent_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        IMMUNIZATION_SCHEMAS,
                        lambda: apply_immunization_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        PEDIATRIC_DEVELOPMENT_SCHEMAS,
                        lambda: apply_pediatric_development_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        PEDIATRIC_SCREENING_SCHEMAS,
                        lambda: apply_pediatric_screening_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        PEDIATRIC_PHYSICAL_EXAM_SCHEMAS,
                        lambda: apply_pediatric_physical_exam_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                            occurred_at_local=operation.occurred_at_local,
                        ),
                    ),
                    (
                        GENERAL_PHYSICAL_EXAM_SCHEMAS,
                        lambda: apply_general_physical_exam_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                            occurred_at_local=operation.occurred_at_local,
                        ),
                    ),
                    (
                        PEDIATRIC_ADOLESCENT_SCHEMAS,
                        lambda: apply_pediatric_adolescent_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                            occurred_at_local=operation.occurred_at_local,
                        ),
                    ),
                    (
                        DENTAL_SCHEMAS,
                        lambda: apply_dental_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        SPECIALTY_SCHEMAS,
                        lambda: apply_specialty_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        DIAGNOSTIC_SCHEMAS,
                        lambda: apply_diagnostic_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        CARE_PLAN_SCHEMAS,
                        lambda: apply_care_plan_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        MEDICATION_SCHEMAS,
                        lambda: apply_declared_medication_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        MEASUREMENT_SCHEMAS,
                        lambda: apply_measurement_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                            operation.occurred_at_local,
                        ),
                    ),
                    (
                        NOTE_SCHEMAS,
                        lambda: apply_note_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        ENCOUNTER_SCHEMAS,
                        lambda: apply_encounter_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                            operation.occurred_at_local,
                            extra_linked_child_checker=_encounter_billing_linked_children,
                        ),
                    ),
                    (
                        ENCOUNTER_ADDENDUM_SCHEMAS,
                        lambda: apply_encounter_addendum_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                            operation.occurred_at_local,
                        ),
                    ),
                    (
                        ENCOUNTER_DIAGNOSIS_SCHEMAS,
                        lambda: apply_encounter_diagnosis_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        ALLERGY_SCHEMAS,
                        lambda: apply_allergy_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        CONDITION_SCHEMAS,
                        lambda: apply_condition(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        {"SetPatientSexAtBirth", "SetPatientPerinatalProfile"},
                        lambda: apply_clinical_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                    (
                        {
                            "RegisterPatient",
                            "UpdatePatientProfile",
                            "SetPatientProfileStatus",
                            "SetPatientCompletion",
                            "AddPatientIdentifier",
                        },
                        lambda: apply_patient_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        ),
                    ),
                )

                for catalog, handle in handlers:
                    if operation.action in catalog:
                        effect = await handle()
                        break
                else:
                    effect = await (
                        apply_invitation_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                            operation.operation_id,
                        )
                        if operation.action
                        in (
                            "CreateInvitation",
                            "RevokeInvitation",
                            "SetMembershipStatus",
                            "SetMemberClinicalPermissions",
                            "SetMemberBillingPermissions",
                            "SetMemberClinicalDocumentPermissions",
                            "SetMemberInventoryPermissions",
                            "SetMemberPermissions",
                        )
                        or internal_invitation
                        else apply_management_operation(
                            db,
                            context,
                            operation.action,
                            operation.entity_key,
                            operation.expected_version,
                            payload,
                        )
                    )

                match effect:
                    case Ok(value):
                        result = operation_result(
                            operation.operation_id,
                            correlation_id,
                            "accepted",
                            version=value.version,
                            state=value.state,
                        )
                        changes = value.changes
                        permission_changed = value.permission_changed
                    case Err(AccountRuleError(code, version, details)):
                        if internal_invitation:
                            # F41 needs membership. A rejected initial acceptance
                            # must not create membership only to store a receipt.
                            return effect

                        result = operation_result(
                            operation.operation_id,
                            correlation_id,
                            "conflict"
                            if code
                            in (
                                "VERSION_CONFLICT",
                                "SLOT_UNAVAILABLE",
                                "INSUFFICIENT_STOCK",
                            )
                            else "rejected",
                            code,
                            version=version,
                            details=details,
                        )
                    case Err(error):
                        return Err(error)
            elif operation.action != "RegisterAccountDevice":
                result = operation_result(
                    operation.operation_id,
                    correlation_id,
                    "rejected",
                    "UNSUPPORTED_OPERATION",
                )
            elif payload is None:
                result = operation_result(
                    operation.operation_id,
                    correlation_id,
                    "rejected",
                    "VALIDATION_ERROR",
                )
            else:
                effect = await register_own_device(
                    db, context, operation.entity_key, operation.expected_version
                )

                match effect:
                    case Ok(state):
                        result = operation_result(
                            operation.operation_id,
                            correlation_id,
                            "accepted",
                            version=state.version,
                            state=state,
                        )
                        changes = [
                            AccountChange(
                                entity_type,
                                canonical["entityKey"],
                                state,
                                state.version,
                            )
                        ]
                    case Err(DeviceVersionConflict(version)):
                        result = operation_result(
                            operation.operation_id,
                            correlation_id,
                            "conflict",
                            "VERSION_CONFLICT",
                            version=version,
                        )
                    case Err(DeviceAlreadyRegistered(version)):
                        result = operation_result(
                            operation.operation_id,
                            correlation_id,
                            "rejected",
                            "NO_CHANGES",
                            version=version,
                        )
                    case Err(error):
                        return Err(error)

        await dao_receipts.record(
            db,
            {
                "account_id": account_id,
                "actor_user_id": actor.user_id,
                "operation_id": operation.operation_id,
                "source_device_id": actor.device_id,
                "contract_version": operation.contract_version,
                "action": operation.action,
                "entity_type": entity_type,
                "entity_key": canonical["entityKey"],
                "request_hash": fingerprint,
                "clinical_section": clinical_section,
                "status": result.status,
                "entity_version": result.entity_version,
                "result_json": result.model_dump(
                    mode="json", by_alias=True, exclude_unset=True
                ),
                "completed_at": now,
                "result_expires_at": now + timedelta(days=90),
                "purged_at": None,
            },
            commit=False,
            flush=False,
        )
        await record_operation(
            db,
            OperationAudit(
                account_id=account_id,
                actor_user_id=actor.user_id,
                actor_device_id=actor.device_id,
                action=operation.action,
                object_type=entity_type,
                object_key=canonical["entityKey"],
                outcome=result.status,
                operation_id=operation.operation_id,
                correlation_id=correlation_id,
                occurred_at=now,
            ),
        )

        if result.status == "accepted":
            targets = sorted({change.account_id or account_id for change in changes})
            group_id = uuid7()

            for target in targets:
                target_head = (
                    head
                    if target == account_id
                    else await dao_heads.lock_account(db, target)
                )
                sequence = await dao_heads.advance(
                    db,
                    target_head,
                    now,
                    permission_changed=permission_changed,
                    commit=False,
                )
                group = [
                    change
                    for change in changes
                    if (change.account_id or account_id) == target
                ]

                change_rows: list[dict[str, object]] = []
                for ordinal, change in enumerate(group, 1):
                    if change.change_kind == "remove":
                        if change.state is not None:
                            raise DAOError("La retirada no admite proyección")
                        projection: dict[str, object] | None = None
                    else:
                        if change.state is None:
                            raise DAOError("La proyección no cumple su esquema")
                        try:
                            projection = (
                                ServiceOfferResponse.model_validate(change.state)
                                if isinstance(change.state, Mapping)
                                else change.state
                            ).model_dump(mode="json", by_alias=True)
                        except ValidationError as error:
                            raise DAOError(
                                "La proyección no cumple su esquema"
                            ) from error

                    change_rows.append(
                        {
                            "account_id": target,
                            "sequence": sequence,
                            "ordinal": ordinal,
                            "group_id": group_id,
                            "group_size": len(group),
                            "source_account_id": account_id,
                            "actor_user_id": actor.user_id,
                            "operation_id": operation.operation_id,
                            "entity_type": change.entity_type,
                            "entity_key": change.entity_key,
                            "entity_version": change.version,
                            "change_kind": change.change_kind,
                            "audience": change.audience,
                            "projection_json": projection,
                            "previous_starts_at": change.previous_starts_at,
                            "previous_ends_at": change.previous_ends_at,
                            "accepted_at": now,
                        }
                    )

                await dao_changes.append_many(db, change_rows, commit=False)

    return Ok(result)


def _unwrap_invitation_acceptance(
    result: Result[
        OperationResult,
        InvalidCredential
        | AccountNotFound
        | AccountObjectNotFound
        | AccountRuleError
        | AccessDenied
        | CommerciallySuspended
        | ResultExpired,
    ],
) -> Result[
    InvitationAcceptanceResult,
    InvalidCredential
    | AccountNotFound
    | AccountObjectNotFound
    | AccountRuleError
    | AccessDenied
    | CommerciallySuspended
    | ResultExpired,
]:
    if isinstance(result, Err):
        return result

    response = result.value
    original = response.original_result if response.status == "duplicate" else response

    if original is None:
        raise DAOError("El resultado duplicado no conserva su resultado original")

    if original.status != "accepted":
        if original.error is None:
            raise DAOError("El resultado fallido no conserva su error")

        return Err(AccountRuleError(original.error.code, original.entity_version))

    if original.error is not None or not isinstance(
        original.state, InvitationAcceptanceResult
    ):
        raise DAOError("El resultado no conserva la aceptación de invitación")

    return Ok(original.state.model_copy(update={"status": response.status}))


async def accept_invitation(
    db: AsyncSession,
    credential: str | None,
    invitation_id: UUID,
    operation_id: UUID,
    correlation_id: UUID,
) -> Result[
    InvitationAcceptanceResult,
    InvalidCredential
    | AccountNotFound
    | AccountObjectNotFound
    | AccountRuleError
    | AccessDenied
    | CommerciallySuspended
    | ResultExpired,
]:
    envelope = OperationEnvelope(
        operation_id=operation_id,
        contract_version=1,
        action="AcceptInvitation",
        entity_key=invitation_id,
        expected_version=0,
        payload={},
    )

    result = await accept_operation(
        db, credential, None, envelope, correlation_id, internal_invitation=True
    )
    return _unwrap_invitation_acceptance(result)


async def create_invitation_code(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    invitation_id: UUID,
    correlation_id: UUID,
) -> Result[
    InvitationCodeIssuedResponse,
    InvalidCredential
    | AccountNotFound
    | AccountObjectNotFound
    | AccountRuleError
    | AccessDenied
    | CommerciallySuspended,
]:
    async with transaction(db):
        scope = await authorized_context(
            db, credential, account_id, check_commercial=False
        )

        match scope:
            case Ok((context, head)):
                pass
            case Err(error):
                return Err(error)

        if not context.owner or context.account.status != "active":
            return Err(AccessDenied())

        commercially = await ensure_commercially_available(db, account_id)

        if isinstance(commercially, Err):
            return Err(commercially.error)

        now = await dao_heads.get_server_time(db)
        created = await issue_invitation_code_row(db, context, invitation_id, now=now)

        match created:
            case Ok((response, change)):
                pass
            case Err(error):
                return Err(error)

        if change is not None:
            receipt_op_id = uuid7()
            op_result = operation_result(
                receipt_op_id,
                correlation_id,
                "accepted",
                version=change.version,
                state=change.state,
            )
            request_hash = hashlib.sha256(
                f"CreateInvitationCode:{account_id}:{invitation_id}".encode("utf-8")
            ).digest()
            await dao_receipts.record(
                db,
                {
                    "account_id": account_id,
                    "actor_user_id": context.actor.user_id,
                    "operation_id": receipt_op_id,
                    "source_device_id": context.actor.device_id,
                    "contract_version": 1,
                    "action": "CreateInvitationCode",
                    "entity_type": change.entity_type,
                    "entity_key": change.entity_key,
                    "request_hash": request_hash,
                    "clinical_section": None,
                    "status": "accepted",
                    "entity_version": change.version,
                    "result_json": op_result.model_dump(
                        mode="json", by_alias=True, exclude_unset=True
                    ),
                    "completed_at": now,
                    "result_expires_at": now + timedelta(days=90),
                    "purged_at": None,
                },
                commit=False,
                flush=False,
            )
            sequence = await dao_heads.advance(
                db, head, now, permission_changed=False, commit=False
            )
            await dao_changes.append_many(
                db,
                [
                    {
                        "account_id": account_id,
                        "sequence": sequence,
                        "ordinal": 1,
                        "group_id": uuid7(),
                        "group_size": 1,
                        "source_account_id": account_id,
                        "actor_user_id": context.actor.user_id,
                        "operation_id": receipt_op_id,
                        "entity_type": change.entity_type,
                        "entity_key": change.entity_key,
                        "entity_version": change.version,
                        "change_kind": change.change_kind,
                        "audience": change.audience,
                        "projection_json": change.state.model_dump(
                            mode="json", by_alias=True
                        )
                        if isinstance(change.state, BaseModel)
                        else dict(change.state),
                        "previous_starts_at": None,
                        "previous_ends_at": None,
                        "accepted_at": now,
                    }
                ],
                commit=False,
            )
            await record_operation(
                db,
                OperationAudit(
                    account_id=account_id,
                    actor_user_id=context.actor.user_id,
                    actor_device_id=context.actor.device_id,
                    action="CreateInvitationCode",
                    object_type=change.entity_type,
                    object_key=change.entity_key,
                    outcome="accepted",
                    operation_id=receipt_op_id,
                    correlation_id=correlation_id,
                    occurred_at=now,
                ),
            )
        else:
            await record_control(
                db,
                ControlAudit(
                    account_id=account_id,
                    actor_user_id=context.actor.user_id,
                    actor_device_id=context.actor.device_id,
                    action="CreateInvitationCode",
                    object_type="invitation",
                    object_key=str(invitation_id),
                    outcome="accepted",
                    correlation_id=correlation_id,
                    occurred_at=now,
                ),
            )

    return Ok(response)


async def redeem_invitation(
    db: AsyncSession,
    credential: str | None,
    code: str,
    operation_id: UUID,
    correlation_id: UUID,
) -> Result[
    InvitationAcceptanceResult,
    InvalidCredential
    | AccountNotFound
    | AccountObjectNotFound
    | AccountRuleError
    | AccessDenied
    | CommerciallySuspended
    | ResultExpired,
]:
    token_hash = hash_invitation_code(code)
    envelope = OperationEnvelope(
        operation_id=operation_id,
        contract_version=1,
        action="AcceptInvitation",
        # Placeholder replaced inside accept_operation once token lookup resolves the row.
        entity_key=operation_id,
        expected_version=0,
        payload={},
    )

    result = await accept_operation(
        db,
        credential,
        None,
        envelope,
        correlation_id,
        internal_invitation=True,
        redeem_lookup=True,
        redeem_token_hash=token_hash,
    )
    return _unwrap_invitation_acceptance(result)


type _AttachmentUploadError = (
    InvalidCredential
    | AccountNotFound
    | AccountObjectNotFound
    | AccountRuleError
    | AccessDenied
    | CommerciallySuspended
    | AttachmentStorageUnavailableError
)


class _AbortAttachmentCommit(Exception):
    def __init__(self, outcome: Err[_AttachmentUploadError]) -> None:
        super().__init__()
        self.outcome = outcome


async def _compensate_storage_delete(
    storage_key: str, account_id: UUID, attachment_id: UUID
) -> None:
    try:
        await report_storage.delete(storage_key)
    except report_storage.StorageError:
        _logger.warning(
            "Failed to compensate uploaded report attachment storage object "
            "(account_id=%s, attachment_id=%s)",
            account_id,
            attachment_id,
        )


def _attachment_upload_request_hash(
    account_id: UUID,
    patient_id: UUID,
    upload: ReportAttachmentUploadInput,
) -> bytes:
    return hashlib.sha256(
        (
            f"UploadReportAttachment:{account_id}:{patient_id}:"
            f"{upload.attachment_id}:{upload.report_id or ''}:"
            f"{upload.sha256}:{upload.content_type}:{upload.file_name}"
        ).encode("utf-8")
    ).digest()


async def _record_attachment_replay_audit(
    db: AsyncSession,
    context: AccountContext,
    account_id: UUID,
    attachment_id: UUID,
    receipt_operation_id: UUID | None,
    correlation_id: UUID,
    now: datetime,
) -> None:
    await record_control(
        db,
        ControlAudit(
            account_id=account_id,
            actor_user_id=context.actor.user_id,
            actor_device_id=context.actor.device_id,
            action="ReadOperationResult"
            if receipt_operation_id is not None
            else "ReadReportAttachment",
            object_type="operation_result"
            if receipt_operation_id is not None
            else "report_attachment",
            object_key=str(receipt_operation_id or attachment_id),
            outcome="accepted",
            correlation_id=correlation_id,
            occurred_at=now,
        ),
    )


async def upload_report_attachment_multipart(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    upload: ReportAttachmentUploadInput,
    read_content: Callable[[], Awaitable[bytes]],
    correlation_id: UUID,
) -> Result[
    ReportAttachmentResponse,
    InvalidCredential
    | AccountNotFound
    | AccountObjectNotFound
    | AccountRuleError
    | AccessDenied
    | CommerciallySuspended
    | AttachmentStorageUnavailableError,
]:
    """Upload a diagnostic report attachment via multipart outside transaction(db) (D03/D66).

    Phase 1: short read-only auth + preflight idempotency check (no locks across I/O;
    runs before loading file bytes into RAM).
    Phase 1.5: off-transaction byte read + size/SHA-256/magic validation.
    Phase 2: report_storage.save() strictly outside transaction(db).
    Phase 3: single atomic transaction(db) persisting metadata, optional report link,
    operation receipt, audit and change_log; rolls back and compensates with
    asyncio.shield(report_storage.delete()) outside transaction(db) on any failure,
    cancellation, integrity collision or lost concurrent race.
    """
    request_hash = _attachment_upload_request_hash(account_id, patient_id, upload)

    # Phase 1: short read-only auth, permission and preflight check BEFORE reading bytes.
    async with transaction(db):
        scope = await authorized_context(
            db,
            credential,
            account_id,
            lock_head=False,
            check_commercial=True,
        )
        match scope:
            case Ok((context, _)):
                pass
            case Err(error):
                return Err(error)

        existing_receipt = await dao_receipts.get_attachment_upload_receipt(
            db, account_id, upload.attachment_id
        )
        receipt_hash_matches = (
            None
            if existing_receipt is Empty
            else hmac.compare_digest(bytes(existing_receipt.request_hash), request_hash)
        )
        preflight = await preflight_report_attachment_upload(
            db,
            context,
            patient_id,
            upload,
            receipt_request_hash_matches=receipt_hash_matches,
        )
        if isinstance(preflight, Err):
            return preflight
        existing_replay = preflight.value
        replay_context = context
        replay_receipt_op_id = (
            None if existing_receipt is Empty else existing_receipt.operation_id
        )

    # Phase 1.5: read bytes and validate size, SHA-256 and content signature outside any DB tx.
    content = await read_content()
    validation_code = await asyncio.to_thread(
        validate_attachment_bytes,
        content,
        upload.content_type,
        upload.sha256,
        MAX_ATTACHMENT_BYTES,
    )
    if validation_code is not None:
        return Err(AccountRuleError(validation_code))

    if existing_replay is not None:
        async with transaction(db):
            now = await dao_heads.get_server_time(db)
            await _record_attachment_replay_audit(
                db,
                replay_context,
                account_id,
                upload.attachment_id,
                replay_receipt_op_id,
                correlation_id,
                now,
            )
        return Ok(existing_replay)

    # Phase 2: binary object upload strictly outside transaction(db) (D03).
    storage_object_id = uuid7()
    try:
        storage_key = await report_storage.save(account_id, storage_object_id, content)
    except report_storage.StorageError:
        return Err(AttachmentStorageUnavailableError())

    # Phase 3: single atomic DB commit with rollback + storage compensation on any error.
    committed = False
    needs_compensation = False
    outcome: Result[
        ReportAttachmentResponse,
        InvalidCredential
        | AccountNotFound
        | AccountObjectNotFound
        | AccountRuleError
        | AccessDenied
        | CommerciallySuspended
        | AttachmentStorageUnavailableError,
    ]
    try:
        async with transaction(db):
            scope = await authorized_context(
                db,
                credential,
                account_id,
                lock_head=True,
                check_commercial=True,
            )
            match scope:
                case Ok((context, head)):
                    pass
                case Err(error):
                    raise _AbortAttachmentCommit(Err(error))

            now = await dao_heads.get_server_time(db)
            existing_receipt = await dao_receipts.get_attachment_upload_receipt(
                db, account_id, upload.attachment_id
            )
            receipt_hash_matches = (
                None
                if existing_receipt is Empty
                else hmac.compare_digest(
                    bytes(existing_receipt.request_hash), request_hash
                )
            )
            receipt_op_id = uuid7()
            persisted = await persist_report_attachment_upload(
                db,
                context,
                patient_id,
                upload,
                byte_size=len(content),
                storage_key=storage_key,
                operation_id=receipt_op_id,
                now=now,
                receipt_request_hash_matches=receipt_hash_matches,
            )
            match persisted:
                case Err(error):
                    raise _AbortAttachmentCommit(Err(error))
                case Ok((state, changes, created_new)):
                    if not created_new:
                        # Concurrent idempotent request won; log replay audit & delete unused blob.
                        await _record_attachment_replay_audit(
                            db,
                            context,
                            account_id,
                            upload.attachment_id,
                            None
                            if existing_receipt is Empty
                            else existing_receipt.operation_id,
                            correlation_id,
                            now,
                        )
                        needs_compensation = True
                        outcome = Ok(state)
                    else:
                        op_result = operation_result(
                            receipt_op_id,
                            correlation_id,
                            "accepted",
                            version=state.version,
                            state=state,
                        )
                        await dao_receipts.record(
                            db,
                            {
                                "account_id": account_id,
                                "actor_user_id": context.actor.user_id,
                                "operation_id": receipt_op_id,
                                "source_device_id": context.actor.device_id,
                                "contract_version": 1,
                                "action": "UploadReportAttachment",
                                "entity_type": "report_attachment",
                                "entity_key": str(upload.attachment_id),
                                "request_hash": request_hash,
                                "clinical_section": "diagnostic_reports",
                                "status": "accepted",
                                "entity_version": state.version,
                                "result_json": op_result.model_dump(
                                    mode="json",
                                    by_alias=True,
                                    exclude_unset=True,
                                ),
                                "completed_at": now,
                                "result_expires_at": now + timedelta(days=90),
                                "purged_at": None,
                            },
                            commit=False,
                            flush=False,
                        )
                        sequence = await dao_heads.advance(
                            db, head, now, permission_changed=False, commit=False
                        )
                        group_id = uuid7()
                        change_rows: list[dict[str, object]] = []
                        for ordinal, change in enumerate(changes, 1):
                            if change.state is None:
                                raise DAOError("La proyección no cumple su esquema")
                            projection = (
                                change.state.model_dump(mode="json", by_alias=True)
                                if isinstance(change.state, BaseModel)
                                else dict(change.state)
                            )
                            change_rows.append(
                                {
                                    "account_id": account_id,
                                    "sequence": sequence,
                                    "ordinal": ordinal,
                                    "group_id": group_id,
                                    "group_size": len(changes),
                                    "source_account_id": account_id,
                                    "actor_user_id": context.actor.user_id,
                                    "operation_id": receipt_op_id,
                                    "entity_type": change.entity_type,
                                    "entity_key": change.entity_key,
                                    "entity_version": change.version,
                                    "change_kind": change.change_kind,
                                    "audience": change.audience,
                                    "projection_json": projection,
                                    "previous_starts_at": None,
                                    "previous_ends_at": None,
                                    "accepted_at": now,
                                }
                            )
                        await dao_changes.append_many(db, change_rows, commit=False)
                        await record_operation(
                            db,
                            OperationAudit(
                                account_id=account_id,
                                actor_user_id=context.actor.user_id,
                                actor_device_id=context.actor.device_id,
                                action="UploadReportAttachment",
                                object_type="report_attachment",
                                object_key=str(upload.attachment_id),
                                outcome="accepted",
                                operation_id=receipt_op_id,
                                correlation_id=correlation_id,
                                occurred_at=now,
                            ),
                        )
                        outcome = Ok(state)
        committed = True
    except _AbortAttachmentCommit as aborted:
        await asyncio.shield(
            _compensate_storage_delete(storage_key, account_id, upload.attachment_id)
        )
        return aborted.outcome
    except DAOIntegrityError:
        await asyncio.shield(
            _compensate_storage_delete(storage_key, account_id, upload.attachment_id)
        )
        async with transaction(db):
            scope = await authorized_context(
                db,
                credential,
                account_id,
                lock_head=False,
                check_commercial=True,
            )
            match scope:
                case Ok((context, _)):
                    pass
                case Err(error):
                    return Err(error)
            existing_receipt = await dao_receipts.get_attachment_upload_receipt(
                db, account_id, upload.attachment_id
            )
            receipt_hash_matches = (
                None
                if existing_receipt is Empty
                else hmac.compare_digest(
                    bytes(existing_receipt.request_hash), request_hash
                )
            )
            resolved = await resolve_report_attachment_conflict(
                db,
                context,
                patient_id,
                upload,
                receipt_request_hash_matches=receipt_hash_matches,
            )
            match resolved:
                case Err(error):
                    return Err(error)
                case Ok(replay_state) if replay_state is not None:
                    now = await dao_heads.get_server_time(db)
                    await _record_attachment_replay_audit(
                        db,
                        context,
                        account_id,
                        upload.attachment_id,
                        None
                        if existing_receipt is Empty
                        else existing_receipt.operation_id,
                        correlation_id,
                        now,
                    )
                    return Ok(replay_state)
        raise
    except BaseException:
        if not committed:
            await asyncio.shield(
                _compensate_storage_delete(
                    storage_key, account_id, upload.attachment_id
                )
            )
        raise

    if needs_compensation:
        await asyncio.shield(
            _compensate_storage_delete(storage_key, account_id, upload.attachment_id)
        )

    return outcome


async def submit_batch(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    batch: OperationBatch,
    correlation_id: UUID,
) -> Result[
    OperationBatchResult,
    InvalidCredential
    | AccountNotFound
    | AccountObjectNotFound
    | AccessDenied
    | CommerciallySuspended
    | ResultExpired,
]:
    results: list[OperationResult] = []
    temporary: set[UUID] = set()
    accepted_in_batch: set[UUID] = set()
    per_op_codes: dict[type[object], str] = {
        AccessDenied: "PERMISSION_DENIED",
        AccountObjectNotFound: "NOT_FOUND",
        ResultExpired: "RESULT_EXPIRED",
    }
    batch_codes: dict[type[object], str] = {
        InvalidCredential: "AUTHENTICATION_REQUIRED",
        AccountNotFound: "NOT_FOUND",
        CommerciallySuspended: "SUBSCRIPTION_SUSPENDED",
    }

    for operation in batch.operations:
        try:
            if temporary.intersection(operation.depends_on):
                # Still authenticate this request; a prior temporal failure does
                # not turn into a permanent dependency rejection.
                async with transaction(db):
                    scope = await authorized_context(
                        db,
                        credential,
                        account_id,
                        operation.action == "RegisterAccountDevice",
                        lock_head=False,
                    )

                    if isinstance(scope, Err):
                        if not results:
                            return scope
                        code = batch_codes.get(
                            type(scope.error),
                            per_op_codes.get(type(scope.error), "PERMISSION_DENIED"),
                        )
                        results.append(
                            operation_result(
                                operation.operation_id,
                                correlation_id,
                                "rejected",
                                code,
                            )
                        )
                        continue

                result = Ok(
                    operation_result(
                        operation.operation_id,
                        correlation_id,
                        "retryable_failure",
                        "TEMPORARY_FAILURE",
                    )
                )
            else:
                result = await accept_operation(
                    db,
                    credential,
                    account_id,
                    operation,
                    correlation_id,
                    pre_accepted_ids=accepted_in_batch,
                )
        except DAOError, OSError, TimeoutError:
            result = Ok(
                operation_result(
                    operation.operation_id,
                    correlation_id,
                    "retryable_failure",
                    "TEMPORARY_FAILURE",
                )
            )

        match result:
            case Ok(response):
                results.append(response)

                if response.status == "accepted":
                    accepted_in_batch.add(operation.operation_id)
                elif response.status == "retryable_failure":
                    temporary.add(operation.operation_id)
            case Err(AccountRuleError(code, version, details)):
                results.append(
                    operation_result(
                        operation.operation_id,
                        correlation_id,
                        "conflict"
                        if code in ("VERSION_CONFLICT", "SLOT_UNAVAILABLE")
                        else "rejected",
                        code,
                        version=version,
                        details=details,
                    )
                )
            case Err(AccessDenied() | AccountObjectNotFound() | ResultExpired()) as err:
                if len(batch.operations) == 1:
                    return err
                results.append(
                    operation_result(
                        operation.operation_id,
                        correlation_id,
                        "rejected",
                        per_op_codes[type(err.error)],
                    )
                )
            case Err(
                InvalidCredential() | AccountNotFound() | CommerciallySuspended()
            ) as err:
                if not results:
                    return err
                results.append(
                    operation_result(
                        operation.operation_id,
                        correlation_id,
                        "rejected",
                        batch_codes[type(err.error)],
                    )
                )

    return Ok(OperationBatchResult(results=results, correlation_id=correlation_id))


async def get_operation(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    operation_id: UUID,
) -> Result[
    OperationResult,
    InvalidCredential
    | AccountNotFound
    | AccountObjectNotFound
    | AccessDenied
    | CommerciallySuspended
    | OperationNotFound
    | ResultExpired,
]:
    async with transaction(db):
        scope = await authorized_context(
            db,
            credential,
            account_id,
            allow_inactive=True,
            check_commercial=False,
            lock_head=False,
        )

        match scope:
            case Ok((context, _)):
                pass
            case Err(error):
                return Err(error)
        result_scope = await dao_receipts.get_scope(
            db, account_id, context.actor.user_id, operation_id
        )

        if result_scope is Empty:
            return Err(OperationNotFound())

        action, clinical_section = result_scope
        policy = operation_policies().get(action)

        if policy is not None and policy.owner_only and not context.owner:
            return Err(AccessDenied())

        if (
            policy is not None
            and policy.billing is not None
            and not context.owner
            and not context.billing_permissions.granted(policy.billing)
        ):
            return Err(AccessDenied())

        if (
            policy is not None
            and policy.clinical_document is not None
            and not context.owner
            and not context.clinical_document_permissions.granted(
                policy.clinical_document
            )
        ):
            return Err(AccessDenied())

        if (
            policy is not None
            and policy.inventory is not None
            and not context.owner
            and not context.inventory_permissions.granted(policy.inventory)
        ):
            return Err(AccessDenied())

        if context.account.status != "active" and action != "SetAccountStatus":
            return Err(AccessDenied())

        # Old clinical receipts need explicit scope before result lookup.
        if policy is not None and policy.sections and clinical_section is None:
            return Err(AccessDenied())

        if clinical_section is not None and not clinical_result_allowed(
            context, clinical_section
        ):
            return Err(AccessDenied())

        receipt = await dao_receipts.get_by(
            db,
            where={
                "account_id": account_id,
                "actor_user_id": context.actor.user_id,
                "operation_id": operation_id,
            },
            execution_options={"populate_existing": True},
        )

        if receipt is Empty:
            return Err(OperationNotFound())

        object_rule = None if policy is None else policy.object_rule
        if object_rule in ("own_catalog", "own_offer"):
            permission = await service_permission(db, context)

            if isinstance(permission, Err):
                return permission

        if object_rule == "block" and isinstance(receipt.entity_key, str):
            permission = await block_permission(db, context, UUID(receipt.entity_key))

            if isinstance(permission, Err):
                return Err(AccessDenied())

        now = await dao_heads.get_server_time(db)

        if receipt.result_json is None or now >= receipt.result_expires_at:
            return Err(ResultExpired())

        response = OperationResult.model_validate(receipt.result_json)
        # AUD-63: re-verify owner access on stored flags AND live DB entity confidentiality.
        if not await _assert_receipt_confidentiality_access(db, context, receipt):
            return Err(AccessDenied())

        if clinical_section is not None:
            await record_control(
                db,
                ControlAudit(
                    account_id=account_id,
                    actor_user_id=context.actor.user_id,
                    actor_device_id=context.actor.device_id,
                    action="ReadOperationResult",
                    object_type="operation_result",
                    object_key=str(operation_id),
                    outcome="accepted",
                    correlation_id=uuid7(),
                    occurred_at=now,
                ),
            )

    return Ok(response)
