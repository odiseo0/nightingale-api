from __future__ import annotations

from collections.abc import Awaitable, Callable
import hashlib
from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from src.api.accounts.domain.accounts import AccountContext
from src.api.accounts.domain.errors import AccountNotFound
from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.clinical_documents.application.document_cases import (
    _can_read,
    _to_response,
    clinical_document_scope,
    dao_artifacts,
    dao_documents,
    dao_order_items,
    dao_rx_items,
)
from src.api.clinical_documents.application.consent_templates import (
    render_informed_consent_pdf,
)
from src.api.clinical_documents.application.order_templates import (
    render_diagnostic_order_pdf,
)
from src.api.clinical_documents.application.prescription_templates import (
    render_parent_guidance_pdf,
    render_prescription_copy_pdf,
)
from src.api.clinical_documents.application.vaccination_certificate_templates import (
    render_vaccination_certificate_pdf,
)
from src.api.clinical_documents.application.snapshot_cases import (
    derive_document_qr_token,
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
    return False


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

    if artifact.status == "ready" and artifact.storage_key is not None:
        return Ok(ClinicalDocumentArtifactResponse.model_validate(artifact))

    now = await clinical_server_time(db)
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
    state = _to_response(doc, rx_items, order_items, [artifact])
    if doc.document_type == "informed_consent":
        effective_qr_url = None
    else:
        effective_qr_url = verification_url
        if effective_qr_url is None and doc.issued_at is not None:
            derived = derive_document_qr_token(account_id, doc.id, doc.issued_at)
            if (
                derived is not None
                and hashlib.sha256(derived.encode("ascii")).hexdigest() == doc.qr_token_hash
            ):
                effective_qr_url = f"/v1/public/clinical-documents/verify/{derived}"

    try:
        if doc.document_type == "prescription":
            rx_copy: CopyKind = "pharmacy" if copy_kind == "pharmacy" else "patient"
            pdf_bytes = render_prescription_copy_pdf(
                state,
                "pharmacy" if rx_copy == "pharmacy" else "patient",
                verification_url=effective_qr_url,
            )
        elif doc.document_type == "informed_consent":
            pdf_bytes = render_informed_consent_pdf(
                state,
                verification_url=None,
            )
        elif doc.document_type == "parent_guidance":
            pdf_bytes = render_parent_guidance_pdf(
                state,
                verification_url=effective_qr_url,
            )
        elif doc.document_type == "vaccination_certificate":
            pdf_bytes = render_vaccination_certificate_pdf(
                state,
                verification_url=effective_qr_url,
            )
        else:
            pdf_bytes = render_diagnostic_order_pdf(
                state,
                verification_url=effective_qr_url,
            )
    except Exception:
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
    except Exception:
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

    if artifact.status != "ready" or artifact.storage_key is None:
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
    async with transaction(db):
        scope = await clinical_document_scope(db, credential, account_id)
        if isinstance(scope, Err):
            return scope
        return await retry_document_artifact(db, scope.value, document_id, copy_kind)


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
    async with transaction(db):
        scope = await clinical_document_scope(db, credential, account_id)
        if isinstance(scope, Err):
            return scope
        result = await download_document_artifact(
            db, scope.value, document_id, copy_kind
        )
        if isinstance(result, Ok):
            await record_control(
                db,
                ControlAudit(
                    account_id=account_id,
                    actor_user_id=scope.value.actor.user_id,
                    actor_device_id=scope.value.actor.device_id,
                    action="DownloadClinicalDocumentArtifact",
                    object_type="clinical_document",
                    object_key=str(document_id),
                    outcome="accepted",
                    correlation_id=uuid7(),
                    occurred_at=await clinical_server_time(db),
                ),
            )
        return result
