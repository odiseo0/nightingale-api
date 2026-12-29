from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from src.api.accounts.domain.accounts import AccountContext
from src.api.accounts.domain.errors import AccountNotFound
from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.clinical_documents.application.consent_templates import (
    render_informed_consent_pdf,
)
from src.api.clinical_documents.application.document_cases import (
    _can_read,
    _to_response,
    clinical_document_scope,
    dao_artifacts,
    dao_documents,
    dao_medical_certificate_details,
    dao_medical_leave_details,
    dao_order_items,
    dao_rx_items,
    dao_specialist_referral_details,
)
from src.api.clinical_documents.application.general_templates import (
    render_medical_certificate_pdf,
    render_medical_leave_pdf,
    render_specialist_referral_pdf,
)
from src.api.clinical_documents.application.order_templates import (
    render_diagnostic_order_pdf,
)
from src.api.clinical_documents.application.prescription_templates import (
    render_parent_guidance_pdf,
    render_prescription_copy_pdf,
)
from src.api.clinical_documents.application.snapshot_cases import (
    derive_document_qr_token,
)
from src.api.clinical_documents.application.vaccination_certificate_templates import (
    render_vaccination_certificate_pdf,
)
from src.api.clinical_documents.domain.documents import (
    ClinicalDocumentArtifactResponse,
    CopyKind,
)
from src.api.clinical_documents.domain.errors import (
    ClinicalDocumentNotFound,
    ClinicalDocumentRuleError,
)
from src.api.patients.application.patients_cases import clinical_server_time
from src.core import Err, Ok, Result
from src.core.constants import MAX_DOCUMENT_PDF_BYTES
from src.core.db import transaction
from src.core.services import private_evidence, report_storage

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

type StorageSave = Callable[[UUID, UUID, bytes], Awaitable[str]]
type StorageFetch = Callable[[str], Awaitable[bytes]]


def _copy_matches_document(document_type: str, copy_kind: CopyKind) -> bool:
    if document_type == "prescription":
        return copy_kind in ("pharmacy", "patient")
    if document_type == "diagnostic_order":
        return copy_kind == "diagnostic_order"
    if document_type == "informed_consent":
        return copy_kind == "informed_consent"
    if document_type == "parent_guidance":
        return copy_kind == "parent_guidance"
    if document_type == "vaccination_certificate":
        return copy_kind == "vaccination_certificate"
    if document_type == "medical_leave":
        return copy_kind == "medical_leave"
    if document_type == "medical_certificate":
        return copy_kind == "medical_certificate"
    if document_type == "specialist_referral":
        return copy_kind == "specialist_referral"
    return False


async def _load_document_state(
    db: AsyncSession,
    account_id: UUID,
    doc,
    artifacts: list,
):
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
    return _to_response(
        doc,
        rx_items,
        order_items,
        artifacts,
        medical_leave=medical_leave,
        medical_certificate=medical_certificate,
        specialist_referral=specialist_referral,
    )


def _render_pdf_bytes_for_doc(
    document_type: str,
    copy_kind: CopyKind,
    state,
    effective_qr_url: str | None,
) -> bytes:
    if document_type == "prescription":
        rx_copy: CopyKind = "pharmacy" if copy_kind == "pharmacy" else "patient"
        return render_prescription_copy_pdf(
            state,
            "pharmacy" if rx_copy == "pharmacy" else "patient",
            verification_url=effective_qr_url,
        )
    if document_type == "informed_consent":
        return render_informed_consent_pdf(
            state,
            verification_url=None,
        )
    if document_type == "parent_guidance":
        return render_parent_guidance_pdf(
            state,
            verification_url=effective_qr_url,
        )
    if document_type == "vaccination_certificate":
        return render_vaccination_certificate_pdf(
            state,
            verification_url=effective_qr_url,
        )
    if document_type == "medical_leave":
        return render_medical_leave_pdf(
            state,
            verification_url=effective_qr_url,
        )
    if document_type == "medical_certificate":
        return render_medical_certificate_pdf(
            state,
            verification_url=effective_qr_url,
        )
    if document_type == "specialist_referral":
        return render_specialist_referral_pdf(
            state,
            verification_url=effective_qr_url,
        )
    return render_diagnostic_order_pdf(
        state,
        verification_url=effective_qr_url,
    )


async def render_and_store_artifact(
    db: AsyncSession,
    account_id: UUID,
    document_id: UUID,
    copy_kind: CopyKind,
    *,
    verification_url: str | None = None,
    storage_save: StorageSave = report_storage.save,
) -> Result[
    ClinicalDocumentArtifactResponse,
    ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    """Render an issued document PDF copy and persist it in private object storage."""

    doc = await dao_documents.get_for_account(db, account_id, document_id)
    if doc is None:
        return Err(ClinicalDocumentNotFound())
    if doc.status == "draft":
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_ISSUED", doc.version))
    if not _copy_matches_document(doc.document_type, copy_kind):
        return Err(ClinicalDocumentNotFound())

    artifact = await dao_artifacts.get_for_document_copy_update(
        db, account_id, doc.id, copy_kind, doc.template_version
    )
    if artifact is None:
        return Err(ClinicalDocumentNotFound())

    is_stale = (
        doc.status in ("voided", "superseded") and artifact.updated_at < doc.updated_at
    )
    if artifact.status == "ready" and artifact.storage_key is not None and not is_stale:
        return Ok(ClinicalDocumentArtifactResponse.model_validate(artifact))

    now = await clinical_server_time(db)
    state = await _load_document_state(db, account_id, doc, [artifact])
    if doc.document_type == "informed_consent":
        effective_qr_url = None
    else:
        effective_qr_url = verification_url
        if effective_qr_url is None and doc.issued_at is not None:
            derived = derive_document_qr_token(account_id, doc.id, doc.issued_at)
            if derived is None and doc.status != "draft":
                return Err(
                    ClinicalDocumentRuleError(
                        "QR_SIGNING_KEY_NOT_CONFIGURED", doc.version
                    )
                )
            if (
                derived is not None
                and hashlib.sha256(derived.encode("ascii")).hexdigest()
                == doc.qr_token_hash
            ):
                effective_qr_url = f"/v1/public/clinical-documents/verify/{derived}"

    try:
        pdf_bytes = await asyncio.to_thread(
            _render_pdf_bytes_for_doc,
            doc.document_type,
            copy_kind,
            state,
            effective_qr_url,
        )
    except Exception:  # noqa: BLE001 - map renderer failures to RENDER_ERROR artifact state
        artifact.attempt_count += 1
        artifact.status = "failed"
        artifact.last_error_code = "RENDER_ERROR"
        artifact.updated_at = now
        await dao_artifacts.flush(db)
        return Err(ClinicalDocumentRuleError("ARTIFACT_RENDER_FAILED", doc.version))

    validated = private_evidence.validate_capture(pdf_bytes, MAX_DOCUMENT_PDF_BYTES)
    if isinstance(validated, Err):
        artifact.attempt_count += 1
        artifact.status = "failed"
        artifact.last_error_code = validated.error.reason.upper()
        artifact.updated_at = now
        await dao_artifacts.flush(db)
        return Err(ClinicalDocumentRuleError("ARTIFACT_RENDER_FAILED", doc.version))

    content_type, sha256 = validated.value
    try:
        storage_key = await storage_save(account_id, artifact.id, pdf_bytes)
    except report_storage.StorageError, OSError:
        artifact.attempt_count += 1
        artifact.status = "failed"
        artifact.last_error_code = "STORAGE_ERROR"
        artifact.updated_at = now
        await dao_artifacts.flush(db)
        return Err(ClinicalDocumentRuleError("ARTIFACT_RENDER_FAILED", doc.version))

    artifact.attempt_count += 1
    artifact.status = "ready"
    artifact.storage_key = storage_key
    artifact.content_type = content_type
    artifact.sha256 = sha256
    artifact.byte_size = len(pdf_bytes)
    artifact.last_error_code = None
    artifact.updated_at = now
    await dao_artifacts.flush(db)
    return Ok(ClinicalDocumentArtifactResponse.model_validate(artifact))


async def retry_document_artifact(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
    copy_kind: CopyKind,
    *,
    verification_url: str | None = None,
    storage_save: StorageSave = report_storage.save,
) -> Result[
    ClinicalDocumentArtifactResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_read(context):
        return Err(AccessDenied())
    return await render_and_store_artifact(
        db,
        context.account.id,
        document_id,
        copy_kind,
        verification_url=verification_url,
        storage_save=storage_save,
    )


async def download_document_artifact(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
    copy_kind: CopyKind,
    *,
    verification_url: str | None = None,
    storage_save: StorageSave = report_storage.save,
    storage_fetch: StorageFetch = report_storage.fetch,
) -> Result[
    tuple[str, bytes],
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    if not _can_read(context):
        return Err(AccessDenied())

    doc = await dao_documents.get_for_account(db, context.account.id, document_id)
    if doc is None:
        return Err(ClinicalDocumentNotFound())
    if doc.status == "draft":
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_ISSUED", doc.version))
    if not _copy_matches_document(doc.document_type, copy_kind):
        return Err(ClinicalDocumentNotFound())

    artifact = await dao_artifacts.get_for_document_copy(
        db, context.account.id, doc.id, copy_kind, doc.template_version
    )
    if artifact is None:
        return Err(ClinicalDocumentNotFound())

    is_stale = (
        doc.status in ("voided", "superseded") and artifact.updated_at < doc.updated_at
    )
    if artifact.status != "ready" or artifact.storage_key is None or is_stale:
        rendered = await render_and_store_artifact(
            db,
            context.account.id,
            doc.id,
            copy_kind,
            verification_url=verification_url,
            storage_save=storage_save,
        )
        if isinstance(rendered, Err):
            return rendered
        artifact = await dao_artifacts.get_for_document_copy(
            db, context.account.id, doc.id, copy_kind, doc.template_version
        )
        if artifact is None or artifact.storage_key is None:
            return Err(ClinicalDocumentNotFound())

    try:
        content = await storage_fetch(artifact.storage_key)
    except report_storage.StorageError:
        return Err(ClinicalDocumentRuleError("ARTIFACT_STORAGE_MISSING", doc.version))

    return Ok((artifact.content_type or "application/pdf", content))


async def _render_pdf_bytes_for_doc(
    state,
    qr_token_hash: str | None,
    copy_kind: CopyKind,
    account_id: UUID,
    verification_url: str | None,
) -> Result[tuple[str, str, bytes], ClinicalDocumentRuleError]:
    if state.document_type == "informed_consent":
        effective_qr_url = None
    else:
        effective_qr_url = verification_url
        if effective_qr_url is None and state.issued_at is not None:
            derived = derive_document_qr_token(account_id, state.id, state.issued_at)
            if derived is None and state.status != "draft":
                return Err(
                    ClinicalDocumentRuleError(
                        "QR_SIGNING_KEY_NOT_CONFIGURED", state.version
                    )
                )
            if (
                derived is not None
                and hashlib.sha256(derived.encode("ascii")).hexdigest() == qr_token_hash
            ):
                effective_qr_url = f"/v1/public/clinical-documents/verify/{derived}"
    try:
        if state.document_type == "prescription":
            rx_copy: CopyKind = "pharmacy" if copy_kind == "pharmacy" else "patient"
            pdf_bytes = render_prescription_copy_pdf(
                state,
                "pharmacy" if rx_copy == "pharmacy" else "patient",
                verification_url=effective_qr_url,
            )
        elif state.document_type == "informed_consent":
            pdf_bytes = render_informed_consent_pdf(state, verification_url=None)
        elif state.document_type == "parent_guidance":
            pdf_bytes = render_parent_guidance_pdf(
                state, verification_url=effective_qr_url
            )
        elif state.document_type == "vaccination_certificate":
            pdf_bytes = render_vaccination_certificate_pdf(
                state, verification_url=effective_qr_url
            )
        elif state.document_type == "medical_leave":
            pdf_bytes = render_medical_leave_pdf(
                state, verification_url=effective_qr_url
            )
        elif state.document_type == "medical_certificate":
            pdf_bytes = render_medical_certificate_pdf(
                state, verification_url=effective_qr_url
            )
        elif state.document_type == "specialist_referral":
            pdf_bytes = render_specialist_referral_pdf(
                state, verification_url=effective_qr_url
            )
        else:
            pdf_bytes = render_diagnostic_order_pdf(
                state, verification_url=effective_qr_url
            )
    except Exception:  # noqa: BLE001 - map renderer failures to RENDER_ERROR artifact state
        return Err(ClinicalDocumentRuleError("RENDER_ERROR", state.version))
    validated = private_evidence.validate_capture(pdf_bytes, MAX_DOCUMENT_PDF_BYTES)
    if isinstance(validated, Err):
        return Err(
            ClinicalDocumentRuleError(validated.error.reason.upper(), state.version)
        )
    content_type, sha256 = validated.value
    return Ok((content_type, sha256, pdf_bytes))


async def retry_document_artifact_http(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    document_id: UUID,
    copy_kind: CopyKind,
) -> Result[
    ClinicalDocumentArtifactResponse,
    InvalidCredential
    | AccessDenied
    | AccountNotFound
    | ClinicalDocumentNotFound
    | ClinicalDocumentRuleError,
]:
    # Phase 1: short read/auth transaction (no external object storage I/O inside DB txn).
    async with transaction(db):
        scope = await clinical_document_scope(db, credential, account_id)
        if isinstance(scope, Err):
            return scope
        if not _can_read(scope.value):
            return Err(AccessDenied())
        doc = await dao_documents.get_for_account(db, account_id, document_id)
        if doc is None:
            return Err(ClinicalDocumentNotFound())
        if doc.status == "draft":
            return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_ISSUED", doc.version))
        if not _copy_matches_document(doc.document_type, copy_kind):
            return Err(ClinicalDocumentNotFound())
        artifact = await dao_artifacts.get_for_document_copy(
            db, account_id, doc.id, copy_kind, doc.template_version
        )
        if artifact is None:
            return Err(ClinicalDocumentNotFound())
        is_stale = (
            doc.status in ("voided", "superseded")
            and artifact.updated_at < doc.updated_at
        )
        if (
            artifact.status == "ready"
            and artifact.storage_key is not None
            and not is_stale
        ):
            return Ok(ClinicalDocumentArtifactResponse.model_validate(artifact))
        state = await _load_document_state(db, account_id, doc, [artifact])
        artifact_id = artifact.id
        doc_version = doc.version
        qr_token_hash = doc.qr_token_hash

    # Phase 2: external render & object storage upload outside any DB transaction/lock.
    rendered = await _render_pdf_bytes_for_doc(
        state, qr_token_hash, copy_kind, account_id, None
    )
    storage_key: str | None = None
    error_code: str | None = None
    content_type = ""
    sha256 = ""
    pdf_bytes = b""
    if isinstance(rendered, Err):
        error_code = rendered.error.code
        if error_code == "QR_SIGNING_KEY_NOT_CONFIGURED":
            return rendered
    else:
        content_type, sha256, pdf_bytes = rendered.value
        try:
            storage_key = await report_storage.save(account_id, artifact_id, pdf_bytes)
        except report_storage.StorageError, OSError:
            error_code = "STORAGE_ERROR"

    # Phase 3: short commit transaction updating artifact metadata only.
    async with transaction(db):
        doc_now = await dao_documents.get_for_account(db, account_id, document_id)
        if doc_now is None:
            return Err(ClinicalDocumentNotFound())
        if storage_key is not None and doc_now.version != doc_version:
            return Err(ClinicalDocumentRuleError("VERSION_CONFLICT", doc_now.version))
        artifact_row = await dao_artifacts.get_for_document_copy_update(
            db, account_id, document_id, copy_kind, state.template_version
        )
        if artifact_row is None:
            return Err(ClinicalDocumentNotFound())
        now = await clinical_server_time(db)
        artifact_row.attempt_count += 1
        artifact_row.updated_at = now
        if storage_key is None:
            artifact_row.status = "failed"
            artifact_row.last_error_code = error_code or "ARTIFACT_RENDER_FAILED"
            await dao_artifacts.flush(db)
            return Err(ClinicalDocumentRuleError("ARTIFACT_RENDER_FAILED", doc_version))
        artifact_row.status = "ready"
        artifact_row.storage_key = storage_key
        artifact_row.content_type = content_type
        artifact_row.sha256 = sha256
        artifact_row.byte_size = len(pdf_bytes)
        artifact_row.last_error_code = None
        await dao_artifacts.flush(db)
        return Ok(ClinicalDocumentArtifactResponse.model_validate(artifact_row))


async def download_document_artifact_http(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    document_id: UUID,
    copy_kind: CopyKind,
) -> Result[
    tuple[str, bytes],
    InvalidCredential
    | AccessDenied
    | AccountNotFound
    | ClinicalDocumentNotFound
    | ClinicalDocumentRuleError,
]:
    # Phase 1: short auth/read transaction.
    async with transaction(db):
        scope = await clinical_document_scope(db, credential, account_id)
        if isinstance(scope, Err):
            return scope
        if not _can_read(scope.value):
            return Err(AccessDenied())
        doc = await dao_documents.get_for_account(db, account_id, document_id)
        if doc is None:
            return Err(ClinicalDocumentNotFound())
        if doc.status == "draft":
            return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_ISSUED", doc.version))
        if not _copy_matches_document(doc.document_type, copy_kind):
            return Err(ClinicalDocumentNotFound())
        artifact = await dao_artifacts.get_for_document_copy(
            db, account_id, doc.id, copy_kind, doc.template_version
        )
        if artifact is None:
            return Err(ClinicalDocumentNotFound())
        is_stale = (
            doc.status in ("voided", "superseded")
            and artifact.updated_at < doc.updated_at
        )
        needs_render = (
            artifact.status != "ready" or artifact.storage_key is None or is_stale
        )
        storage_key = artifact.storage_key
        content_type = artifact.content_type or "application/pdf"
        doc_version = doc.version
        actor_user_id = scope.value.actor.user_id
        actor_device_id = scope.value.actor.device_id
        state = None
        qr_token_hash = doc.qr_token_hash
        if needs_render:
            state = await _load_document_state(db, account_id, doc, [artifact])
        artifact_id = artifact.id

    # Phase 2: external render/upload/fetch strictly outside DB transaction.
    rendered_bytes: bytes | None = None
    rendered_meta: tuple[str, str, int, str] | None = None
    render_error_code: str | None = None
    if needs_render and state is not None:
        rendered = await _render_pdf_bytes_for_doc(
            state, qr_token_hash, copy_kind, account_id, None
        )
        if isinstance(rendered, Err):
            render_error_code = rendered.error.code
            if render_error_code == "QR_SIGNING_KEY_NOT_CONFIGURED":
                return rendered
        else:
            ct, sha256, pdf_bytes = rendered.value
            try:
                new_key = await report_storage.save(account_id, artifact_id, pdf_bytes)
                rendered_meta = (ct, sha256, len(pdf_bytes), new_key)
                rendered_bytes = pdf_bytes
                content_type = ct
                storage_key = new_key
            except report_storage.StorageError, OSError:
                render_error_code = "STORAGE_ERROR"

    if render_error_code is not None and state is not None:
        async with transaction(db):
            artifact_row = await dao_artifacts.get_for_document_copy_update(
                db, account_id, document_id, copy_kind, state.template_version
            )
            if artifact_row is not None:
                now = await clinical_server_time(db)
                artifact_row.attempt_count += 1
                artifact_row.status = "failed"
                artifact_row.last_error_code = render_error_code
                artifact_row.updated_at = now
                await dao_artifacts.flush(db)
        return Err(ClinicalDocumentRuleError("ARTIFACT_RENDER_FAILED", doc_version))

    if rendered_bytes is not None:
        content = rendered_bytes
    else:
        if storage_key is None:
            return Err(ClinicalDocumentNotFound())
        try:
            content = await report_storage.fetch(storage_key)
        except report_storage.StorageError:
            return Err(
                ClinicalDocumentRuleError("ARTIFACT_STORAGE_MISSING", doc_version)
            )

    # Phase 3: short transaction to persist updated artifact metadata (if rendered) + audit.
    async with transaction(db):
        now = await clinical_server_time(db)
        if rendered_meta is not None and state is not None:
            doc_now = await dao_documents.get_for_account(db, account_id, document_id)
            if doc_now is None:
                return Err(ClinicalDocumentNotFound())
            if doc_now.version != doc_version:
                return Err(
                    ClinicalDocumentRuleError("VERSION_CONFLICT", doc_now.version)
                )
            artifact_row = await dao_artifacts.get_for_document_copy_update(
                db, account_id, document_id, copy_kind, state.template_version
            )
            if artifact_row is not None:
                ct, sha256, byte_size, new_key = rendered_meta
                artifact_row.attempt_count += 1
                artifact_row.status = "ready"
                artifact_row.storage_key = new_key
                artifact_row.content_type = ct
                artifact_row.sha256 = sha256
                artifact_row.byte_size = byte_size
                artifact_row.last_error_code = None
                artifact_row.updated_at = now
                await dao_artifacts.flush(db)
        await record_control(
            db,
            ControlAudit(
                account_id=account_id,
                actor_user_id=actor_user_id,
                actor_device_id=actor_device_id,
                action="DownloadClinicalDocumentArtifact",
                object_type="clinical_document",
                object_key=str(document_id),
                outcome="accepted",
                correlation_id=uuid7(),
                occurred_at=now,
            ),
        )
    return Ok((content_type, content))
