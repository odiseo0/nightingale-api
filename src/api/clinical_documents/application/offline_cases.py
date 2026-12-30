from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_documents.application.document_cases import (
    create_and_emit_clinical_document,
    create_diagnostic_order_draft,
    create_informed_consent_draft,
    create_medical_certificate_draft,
    create_medical_leave_draft,
    create_parent_guidance_draft,
    create_prescription_draft,
    create_specialist_referral_draft,
    create_vaccination_certificate_draft,
    emit_clinical_document,
    get_document,
    update_diagnostic_order_draft,
    update_informed_consent_draft,
    update_medical_certificate_draft,
    update_medical_leave_draft,
    update_parent_guidance_draft,
    update_prescription_draft,
    update_specialist_referral_draft,
    update_vaccination_certificate_draft,
)
from src.api.clinical_documents.application.history_cases import (
    supersede_clinical_document,
    void_clinical_document,
)
from src.api.clinical_documents.domain.documents import (
    ClinicalDocumentResponse,
    CreateAndEmitClinicalDocumentPayload,
    CreateDiagnosticOrderDraftPayload,
    CreateInformedConsentDraftPayload,
    CreateMedicalCertificateDraftPayload,
    CreateMedicalLeaveDraftPayload,
    CreateParentGuidanceDraftPayload,
    CreatePrescriptionDraftPayload,
    CreateSpecialistReferralDraftPayload,
    CreateVaccinationCertificateDraftPayload,
    EmitClinicalDocumentPayload,
    SupersedeClinicalDocumentPayload,
    UpdateDiagnosticOrderDraftPayload,
    UpdateInformedConsentDraftPayload,
    UpdateMedicalCertificateDraftPayload,
    UpdateMedicalLeaveDraftPayload,
    UpdateParentGuidanceDraftPayload,
    UpdatePrescriptionDraftPayload,
    UpdateSpecialistReferralDraftPayload,
    UpdateVaccinationCertificateDraftPayload,
    VoidClinicalDocumentPayload,
)
from src.api.clinical_documents.domain.errors import (
    ClinicalDocumentNotFound,
    ClinicalDocumentRuleError,
)
from src.core import Err, Ok, Result
from src.core.constants import (
    OFFLINE_ALLOWED_DOCUMENT_ACTIONS,
    ONLINE_ONLY_DOCUMENT_ACTIONS,
)
from src.core.schema import BaseModel

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def validate_offline_submission(
    action: str, *, offline_queued: bool
) -> Result[None, ClinicalDocumentRuleError]:
    """Enforce D29 / CD-O07: only draft actions may be prepared offline."""

    if offline_queued and action in ONLINE_ONLY_DOCUMENT_ACTIONS:
        return Err(ClinicalDocumentRuleError("ONLINE_ONLY_ACTION"))
    if (
        action not in OFFLINE_ALLOWED_DOCUMENT_ACTIONS
        and action not in ONLINE_ONLY_DOCUMENT_ACTIONS
    ):
        return Err(ClinicalDocumentRuleError("UNKNOWN_DOCUMENT_ACTION"))
    return Ok(None)


def _map_document_error(
    error: AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
) -> AccessDenied | AccountObjectNotFound | AccountRuleError:
    if isinstance(error, AccessDenied):
        return error
    if isinstance(error, ClinicalDocumentNotFound):
        return AccountObjectNotFound()
    return AccountRuleError(error.code, error.current_version)


async def apply_clinical_document_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel,
    *,
    operation_id: UUID | None = None,
    offline_queued: bool = False,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    """Apply a clinical document batch operation with remote revalidation (T24)."""

    checked = validate_offline_submission(action, offline_queued=offline_queued)
    if isinstance(checked, Err):
        return Err(AccountRuleError(checked.error.code, checked.error.current_version))

    outcome: Result[
        ClinicalDocumentResponse,
        AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
    ]
    if action == "CreatePrescriptionDraft":
        if expected_version != 0 or not isinstance(
            payload, CreatePrescriptionDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await create_prescription_draft(
            db, context, payload, document_id=entity_key, operation_id=operation_id
        )
    elif action == "UpdatePrescriptionDraft":
        if expected_version < 1 or not isinstance(
            payload, UpdatePrescriptionDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await update_prescription_draft(
            db,
            context,
            entity_key,
            expected_version,
            payload,
            operation_id=operation_id,
        )
    elif action == "CreateDiagnosticOrderDraft":
        if expected_version != 0 or not isinstance(
            payload, CreateDiagnosticOrderDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await create_diagnostic_order_draft(
            db, context, payload, document_id=entity_key, operation_id=operation_id
        )
    elif action == "UpdateDiagnosticOrderDraft":
        if expected_version < 1 or not isinstance(
            payload, UpdateDiagnosticOrderDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await update_diagnostic_order_draft(
            db,
            context,
            entity_key,
            expected_version,
            payload,
            operation_id=operation_id,
        )
    elif action == "CreateInformedConsentDraft":
        if expected_version != 0 or not isinstance(
            payload, CreateInformedConsentDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await create_informed_consent_draft(
            db, context, payload, document_id=entity_key, operation_id=operation_id
        )
    elif action == "UpdateInformedConsentDraft":
        if expected_version < 1 or not isinstance(
            payload, UpdateInformedConsentDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await update_informed_consent_draft(
            db,
            context,
            entity_key,
            expected_version,
            payload,
            operation_id=operation_id,
        )
    elif action == "CreateParentGuidanceDraft":
        if expected_version != 0 or not isinstance(
            payload, CreateParentGuidanceDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await create_parent_guidance_draft(
            db, context, payload, document_id=entity_key, operation_id=operation_id
        )
    elif action == "UpdateParentGuidanceDraft":
        if expected_version < 1 or not isinstance(
            payload, UpdateParentGuidanceDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await update_parent_guidance_draft(
            db,
            context,
            entity_key,
            expected_version,
            payload,
            operation_id=operation_id,
        )
    elif action == "CreateVaccinationCertificateDraft":
        if expected_version != 0 or not isinstance(
            payload, CreateVaccinationCertificateDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await create_vaccination_certificate_draft(
            db, context, payload, document_id=entity_key, operation_id=operation_id
        )
    elif action == "UpdateVaccinationCertificateDraft":
        if expected_version < 1 or not isinstance(
            payload, UpdateVaccinationCertificateDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await update_vaccination_certificate_draft(
            db,
            context,
            entity_key,
            expected_version,
            payload,
            operation_id=operation_id,
        )
    elif action == "CreateMedicalLeaveDraft":
        if expected_version != 0 or not isinstance(
            payload, CreateMedicalLeaveDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await create_medical_leave_draft(
            db, context, payload, document_id=entity_key, operation_id=operation_id
        )
    elif action == "UpdateMedicalLeaveDraft":
        if expected_version < 1 or not isinstance(
            payload, UpdateMedicalLeaveDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await update_medical_leave_draft(
            db,
            context,
            entity_key,
            expected_version,
            payload,
            operation_id=operation_id,
        )
    elif action == "CreateMedicalCertificateDraft":
        if expected_version != 0 or not isinstance(
            payload, CreateMedicalCertificateDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await create_medical_certificate_draft(
            db, context, payload, document_id=entity_key, operation_id=operation_id
        )
    elif action == "UpdateMedicalCertificateDraft":
        if expected_version < 1 or not isinstance(
            payload, UpdateMedicalCertificateDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await update_medical_certificate_draft(
            db,
            context,
            entity_key,
            expected_version,
            payload,
            operation_id=operation_id,
        )
    elif action == "CreateSpecialistReferralDraft":
        if expected_version != 0 or not isinstance(
            payload, CreateSpecialistReferralDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await create_specialist_referral_draft(
            db, context, payload, document_id=entity_key, operation_id=operation_id
        )
    elif action == "UpdateSpecialistReferralDraft":
        if expected_version < 1 or not isinstance(
            payload, UpdateSpecialistReferralDraftPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await update_specialist_referral_draft(
            db,
            context,
            entity_key,
            expected_version,
            payload,
            operation_id=operation_id,
        )
    elif action == "CreateAndEmitClinicalDocument":
        if expected_version != 0 or not isinstance(
            payload, CreateAndEmitClinicalDocumentPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await create_and_emit_clinical_document(
            db,
            context,
            payload,
            document_id=entity_key,
            operation_id=operation_id,
        )
    elif action == "EmitClinicalDocument":
        if expected_version < 1 or not isinstance(payload, EmitClinicalDocumentPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await emit_clinical_document(
            db,
            context,
            entity_key,
            expected_version,
            payload,
            operation_id=operation_id,
        )
    elif action == "SupersedeClinicalDocument":
        if expected_version < 1 or not isinstance(
            payload, SupersedeClinicalDocumentPayload
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await supersede_clinical_document(
            db,
            context,
            entity_key,
            expected_version,
            payload,
            operation_id=operation_id,
        )
    elif action == "VoidClinicalDocument":
        if expected_version < 1 or not isinstance(payload, VoidClinicalDocumentPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        outcome = await void_clinical_document(
            db,
            context,
            entity_key,
            expected_version,
            payload,
            operation_id=operation_id,
        )
    else:
        return Err(AccountRuleError("UNKNOWN_DOCUMENT_ACTION"))

    if isinstance(outcome, Err):
        return Err(_map_document_error(outcome.error))

    state = outcome.value
    changes = [
        AccountChange(
            "clinical_document",
            str(state.id),
            state,
            state.version,
            "clinical_documents",
        )
    ]
    if action == "SupersedeClinicalDocument" and isinstance(
        payload, SupersedeClinicalDocumentPayload
    ):
        replacement_res = await get_document(
            db, context, payload.replacement_document_id
        )
        if isinstance(replacement_res, Ok):
            rep_state = replacement_res.value
            changes.append(
                AccountChange(
                    "clinical_document",
                    str(rep_state.id),
                    rep_state,
                    rep_state.version,
                    "clinical_documents",
                )
            )
    return Ok(AccountEffect(state, state.version, changes, False))
