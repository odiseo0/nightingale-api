from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.application.management_cases import (
    account_professional,
    own_professional,
)
from src.api.accounts.domain.accounts import AccountContext
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_documents.application.document_cases import (
    _can_emit,
    _can_read,
    _document_status,
    _record_history,
    _to_response,
    dao_artifacts,
    dao_documents,
    dao_medical_certificate_details,
    dao_medical_leave_details,
    dao_order_items,
    dao_rx_items,
    dao_specialist_referral_details,
)
from src.api.clinical_documents.domain.documents import (
    ClinicalDocumentResponse,
    SupersedeClinicalDocumentPayload,
    VoidClinicalDocumentPayload,
    can_supersede,
    can_void,
)
from src.api.clinical_documents.domain.errors import (
    ClinicalDocumentNotFound,
    ClinicalDocumentRuleError,
)
from src.api.clinical_documents.repository import ClinicalDocument
from src.api.clinical_records.application.timeline_cases import project_stage3_entry
from src.api.patients.application.patients_cases import clinical_server_time
from src.core import Err, Ok, Result

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def _load_full_response(
    db: AsyncSession, account_id: UUID, doc: ClinicalDocument
) -> ClinicalDocumentResponse:
    rx_items = (
        await dao_rx_items.list_for_document(db, account_id, doc.id)
        if doc.document_type == "prescription"
        else []
    )
    order_items = (
        await dao_order_items.list_for_document(db, account_id, doc.id)
        if doc.document_type == "diagnostic_order"
        else []
    )
    medical_leave = (
        await dao_medical_leave_details.get_for_document(db, account_id, doc.id)
        if doc.document_type == "medical_leave"
        else None
    )
    medical_certificate = (
        await dao_medical_certificate_details.get_for_document(db, account_id, doc.id)
        if doc.document_type == "medical_certificate"
        else None
    )
    specialist_referral = (
        await dao_specialist_referral_details.get_for_document(db, account_id, doc.id)
        if doc.document_type == "specialist_referral"
        else None
    )
    artifacts = await dao_artifacts.list_for_document(db, account_id, doc.id)
    return _to_response(
        doc,
        rx_items,
        order_items,
        artifacts,
        medical_leave=medical_leave,
        medical_certificate=medical_certificate,
        specialist_referral=specialist_referral,
    )


async def _invalidate_document_artifacts(
    db: AsyncSession, account_id: UUID, document_id: UUID, now: datetime
) -> None:
    for art in await dao_artifacts.list_for_document(db, account_id, document_id):
        art.status = "pending"
        art.storage_key = None
        art.sha256 = None
        art.byte_size = None
        art.updated_at = now
    await dao_artifacts.flush(db)


async def supersede_clinical_document(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
    expected_version: int,
    payload: SupersedeClinicalDocumentPayload,
    *,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    """Mark an issued document as superseded by another issued replacement document."""

    if not _can_emit(context):
        return Err(AccessDenied())
    if payload.replacement_document_id == document_id:
        return Err(ClinicalDocumentRuleError("SELF_SUPERSESSION_FORBIDDEN"))

    # Lock both rows in deterministic UUID order to avoid concurrent deadlocks.
    first_id, second_id = sorted((document_id, payload.replacement_document_id))
    first_doc = await dao_documents.get_for_account_update(
        db, context.account.id, first_id
    )
    second_doc = await dao_documents.get_for_account_update(
        db, context.account.id, second_id
    )

    original = first_doc if first_id == document_id else second_doc
    replacement = second_doc if first_id == document_id else first_doc

    if original is None:
        return Err(ClinicalDocumentNotFound())
    if not can_supersede(_document_status(original.status)):
        return Err(
            ClinicalDocumentRuleError("DOCUMENT_NOT_SUPERSEDABLE", original.version)
        )
    if original.version != expected_version:
        return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", original.version))

    professional_result = await own_professional(db, context.actor.user_id)
    if isinstance(professional_result, Err):
        return Err(
            ClinicalDocumentRuleError(
                "PROFESSIONAL_PROFILE_REQUIRED", original.version
            )
        )
    linked_professional = await account_professional(
        db, context, professional_result.value.id, own=True
    )
    if isinstance(linked_professional, Err):
        return Err(
            ClinicalDocumentRuleError(
                "PROFESSIONAL_PROFILE_REQUIRED", original.version
            )
        )

    if (
        replacement is None
        or replacement.patient_id != original.patient_id
        or replacement.document_type != original.document_type
        or replacement.status != "issued"
        or replacement.supersedes_document_id is not None
    ):
        return Err(
            ClinicalDocumentRuleError("INVALID_REPLACEMENT_DOCUMENT", original.version)
        )

    now = await clinical_server_time(db)
    original.status = "superseded"
    original.superseded_by_document_id = replacement.id
    original.updated_at = now
    original.version += 1

    replacement.supersedes_document_id = original.id
    replacement.updated_at = now
    replacement.version += 1

    await dao_documents.flush(db)
    # AUD-20: invalidate cached PDF artifacts so next download renders "SUSTITUIDO" watermark.
    await _invalidate_document_artifacts(db, context.account.id, original.id, now)

    original_state = await _load_full_response(db, context.account.id, original)
    replacement_state = await _load_full_response(db, context.account.id, replacement)

    await _record_history(
        db,
        original,
        event_kind="superseded",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=original_state,
        occurred_at=now,
        reason=payload.reason,
    )
    await _record_history(
        db,
        replacement,
        event_kind="updated",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=replacement_state,
        occurred_at=now,
        reason=payload.reason,
    )
    if original.issued_date is not None:
        await project_stage3_entry(
            db,
            context.account.id,
            patient_id=original.patient_id,
            entry_type="clinical_document",
            entry_id=original.id,
            source_section="clinical_documents",
            occurrence_date=original.issued_date.isoformat(),
            occurred_at=original.issued_at or now,
            date_precision="day",
            accepted_at=now,
            entity_version=original.version,
            record_status="valid",
        )
    if replacement.issued_date is not None:
        await project_stage3_entry(
            db,
            context.account.id,
            patient_id=replacement.patient_id,
            entry_type="clinical_document",
            entry_id=replacement.id,
            source_section="clinical_documents",
            occurrence_date=replacement.issued_date.isoformat(),
            occurred_at=replacement.issued_at or now,
            date_precision="day",
            accepted_at=now,
            entity_version=replacement.version,
            record_status="valid",
        )
    return Ok(original_state)


async def void_clinical_document(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
    expected_version: int,
    payload: VoidClinicalDocumentPayload,
    *,
    operation_id: UUID | None = None,
) -> Result[
    ClinicalDocumentResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    """Terminally void an issued document while preserving its artifacts and history."""

    if not _can_emit(context):
        return Err(AccessDenied())

    doc = await dao_documents.get_for_account_update(db, context.account.id, document_id)
    if doc is None:
        return Err(ClinicalDocumentNotFound())
    if not can_void(_document_status(doc.status)):
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_VOIDABLE", doc.version))
    if doc.version != expected_version:
        return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", doc.version))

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

    now = await clinical_server_time(db)
    doc.status = "voided"
    doc.voided_at = now
    doc.void_reason = payload.reason
    doc.updated_at = now
    doc.version += 1
    await dao_documents.flush(db)
    # AUD-20: invalidate cached PDF artifacts so next download renders "ANULADO" watermark.
    await _invalidate_document_artifacts(db, context.account.id, doc.id, now)

    state = await _load_full_response(db, context.account.id, doc)
    await _record_history(
        db,
        doc,
        event_kind="voided",
        actor_user_id=context.actor.user_id,
        operation_id=operation_id,
        state=state,
        occurred_at=now,
        reason=payload.reason,
    )
    if doc.issued_date is not None:
        await project_stage3_entry(
            db,
            context.account.id,
            patient_id=doc.patient_id,
            entry_type="clinical_document",
            entry_id=doc.id,
            source_section="clinical_documents",
            occurrence_date=doc.issued_date.isoformat(),
            occurred_at=doc.issued_at or now,
            date_precision="day",
            accepted_at=now,
            entity_version=doc.version,
            record_status="entered-in-error",
        )
    return Ok(state)


async def get_document_chain(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
) -> Result[
    list[ClinicalDocumentResponse], AccessDenied | ClinicalDocumentNotFound
]:
    """Return the ordered replacement chain containing document_id."""

    if not _can_read(context):
        return Err(AccessDenied())

    pivot = await dao_documents.get_for_account(db, context.account.id, document_id)
    if pivot is None:
        return Err(ClinicalDocumentNotFound())

    seen: set[UUID] = {pivot.id}
    head = pivot
    for _ in range(32):
        prev_id = head.supersedes_document_id
        if prev_id is None or prev_id in seen:
            break
        prev_doc = await dao_documents.get_for_account(db, context.account.id, prev_id)
        if prev_doc is None:
            break
        seen.add(prev_doc.id)
        head = prev_doc

    chain_rows = [head]
    visited: set[UUID] = {head.id}
    current = head
    for _ in range(32):
        next_id = current.superseded_by_document_id
        if next_id is None or next_id in visited:
            break
        next_doc = await dao_documents.get_for_account(db, context.account.id, next_id)
        if next_doc is None:
            break
        visited.add(next_doc.id)
        chain_rows.append(next_doc)
        current = next_doc

    responses = [
        await _load_full_response(db, context.account.id, row)
        for row in chain_rows
    ]
    return Ok(responses)
