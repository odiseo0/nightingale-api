from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Literal
from uuid import UUID, uuid7

from src.api.accounts.domain.accounts import AccountContext
from src.api.accounts.domain.errors import AccountNotFound
from src.api.appointments.application.appointments_cases import grant_anchor_appointment
from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.clinical_documents.application.artifact_cases import (
    StorageFetch,
    StorageSave,
    _render_pdf_bytes_for_doc,
    render_and_store_artifact,
)
from src.api.clinical_documents.application.document_cases import (
    _can_read,
    _document_type,
    _to_response,
    clinical_document_scope,
    dao_artifacts,
    dao_documents,
    dao_order_items,
    dao_rx_items,
)
from src.api.clinical_documents.domain.diagnostic_orders import (
    DiagnosticOrderItemResponse,
)
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    CopyKind,
    DocumentGrantAction,
    DocumentGrantCreateRequest,
    DocumentGrantIssuedResponse,
    DocumentGrantResponse,
    PatientClinicalDocumentView,
    ProfessionalSnapshot,
)
from src.api.clinical_documents.domain.errors import (
    ClinicalDocumentNotFound,
    ClinicalDocumentRuleError,
    DocumentGrantNotUsable,
    DocumentStorageUnavailable,
)
from src.api.clinical_documents.domain.prescriptions import PrescriptionItemResponse
from src.api.clinical_documents.repository import (
    ClinicalDocument,
    PatientDocumentGrant,
    PatientDocumentGrantDAO,
)
from src.api.patients.application.patients_cases import clinical_server_time
from src.core import Err, Ok, Result
from src.core.constants import DOCUMENT_GRANT_DAYS
from src.core.db import transaction
from src.core.schema import PageQuery, PaginatedResponse
from src.core.services import report_storage
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

dao_grants = PatientDocumentGrantDAO(PatientDocumentGrant)


def _grant_actions(values: list[str]) -> list[DocumentGrantAction]:
    result: list[DocumentGrantAction] = []
    for item in values:
        if item == "read_document":
            result.append("read_document")
        elif item == "download_pdf":
            result.append("download_pdf")
    return result


def _grant_status(
    row: PatientDocumentGrant, now: datetime
) -> Literal["active", "revoked", "expired"]:
    if row.revoked_at is not None:
        return "revoked"
    if row.expires_at is not None and row.expires_at <= now:
        return "expired"
    return "active"


def _grant_response(row: PatientDocumentGrant, now: datetime) -> DocumentGrantResponse:
    assert row.expires_at is not None
    return DocumentGrantResponse(
        grant_id=row.id,
        patient_id=row.patient_id,
        document_id=row.document_id,
        appointment_id=row.appointment_id,
        actions=_grant_actions(row.actions),
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        status=_grant_status(row, now),
    )


def _patient_doc_status(value: str) -> Literal["issued", "superseded", "voided"]:
    if value == "issued":
        return "issued"
    if value == "superseded":
        return "superseded"
    if value == "voided":
        return "voided"
    raise ValueError(f"Non-patient document status: {value}")


async def issue_document_grant(
    db: AsyncSession,
    context: AccountContext,
    data: DocumentGrantCreateRequest,
) -> Result[
    DocumentGrantIssuedResponse,
    AccessDenied | ClinicalDocumentNotFound | ClinicalDocumentRuleError,
]:
    """Issue a limited patient access grant for a specific issued document (D30)."""

    if not context.owner:
        return Err(AccessDenied())

    account_id = context.account.id
    existing = await dao_grants.get(db, data.operation_id)
    if existing is not Empty:
        if existing.account_id != account_id:
            return Err(ClinicalDocumentNotFound())
        assert existing.expires_at is not None
        return Ok(
            DocumentGrantIssuedResponse(
                grant_id=existing.id,
                secret=None,
                duplicate=True,
                actions=_grant_actions(existing.actions),
                expires_at=existing.expires_at,
            )
        )

    doc = await dao_documents.get_for_account(db, account_id, data.document_id)
    if doc is None:
        return Err(ClinicalDocumentNotFound())
    if doc.document_type == "informed_consent":
        return Err(
            ClinicalDocumentRuleError("INFORMED_CONSENT_HUB_FORBIDDEN", doc.version)
        )
    if doc.document_type == "vaccination_certificate":
        return Err(
            ClinicalDocumentRuleError(
                "VACCINATION_CERTIFICATE_HUB_FORBIDDEN", doc.version
            )
        )
    if doc.document_type == "medical_leave":
        return Err(
            ClinicalDocumentRuleError("MEDICAL_LEAVE_HUB_FORBIDDEN", doc.version)
        )
    if doc.document_type == "medical_certificate":
        return Err(
            ClinicalDocumentRuleError("MEDICAL_CERTIFICATE_HUB_FORBIDDEN", doc.version)
        )
    if doc.document_type == "specialist_referral":
        return Err(
            ClinicalDocumentRuleError("SPECIALIST_REFERRAL_HUB_FORBIDDEN", doc.version)
        )
    if doc.document_type == "parent_guidance":
        return Err(
            ClinicalDocumentRuleError("PARENT_GUIDANCE_HUB_FORBIDDEN", doc.version)
        )
    if doc.status == "draft":
        return Err(ClinicalDocumentRuleError("DOCUMENT_NOT_ISSUED", doc.version))

    now = await clinical_server_time(db)
    if doc.appointment_id is not None:
        anchor = await grant_anchor_appointment(
            db, account_id, doc.patient_id, doc.appointment_id
        )
        expires_at = (anchor or now) + timedelta(days=DOCUMENT_GRANT_DAYS)
    else:
        expires_at = now + timedelta(days=DOCUMENT_GRANT_DAYS)

    secret = secrets.token_hex(32)
    secret_hash = hashlib.sha256(secret.encode("ascii")).hexdigest()
    actions = sorted(set(data.actions))

    grant = PatientDocumentGrant(
        id=data.operation_id,
        account_id=account_id,
        patient_id=doc.patient_id,
        document_id=doc.id,
        appointment_id=doc.appointment_id,
        secret_hash=secret_hash,
        actions=actions,
        expires_at=expires_at,
        created_by_user_id=context.actor.user_id,
        created_at=now,
        updated_at=now,
    )
    await dao_grants.add(db, grant)
    await record_control(
        db,
        ControlAudit(
            account_id=account_id,
            actor_user_id=context.actor.user_id,
            actor_device_id=context.actor.device_id,
            action="IssuePatientDocumentGrant",
            object_type="patient_document_grant",
            object_key=str(data.operation_id),
            outcome="accepted",
            correlation_id=uuid7(),
            occurred_at=now,
        ),
    )

    return Ok(
        DocumentGrantIssuedResponse(
            grant_id=grant.id,
            secret=secret,
            actions=_grant_actions(actions),
            expires_at=expires_at,
        )
    )


async def list_document_grants(
    db: AsyncSession,
    context: AccountContext,
    document_id: UUID,
) -> Result[list[DocumentGrantResponse], AccessDenied | ClinicalDocumentNotFound]:
    if not _can_read(context):
        return Err(AccessDenied())
    doc = await dao_documents.get_for_account(db, context.account.id, document_id)
    if doc is None:
        return Err(ClinicalDocumentNotFound())
    now = await clinical_server_time(db)
    rows = await dao_grants.list_for_document(db, context.account.id, document_id)
    return Ok([_grant_response(row, now) for row in rows])


async def revoke_document_grant(
    db: AsyncSession,
    context: AccountContext,
    grant_id: UUID,
) -> Result[DocumentGrantResponse, AccessDenied | ClinicalDocumentNotFound]:
    if not context.owner:
        return Err(AccessDenied())
    row = await dao_grants.get_for_account_update(db, context.account.id, grant_id)
    if row is None:
        return Err(ClinicalDocumentNotFound())
    now = await clinical_server_time(db)
    if row.revoked_at is None:
        row.revoked_at = now
        row.updated_at = now
        await dao_grants.flush(db)
        await record_control(
            db,
            ControlAudit(
                account_id=context.account.id,
                actor_user_id=context.actor.user_id,
                actor_device_id=context.actor.device_id,
                action="RevokePatientDocumentGrant",
                object_type="patient_document_grant",
                object_key=str(grant_id),
                outcome="accepted",
                correlation_id=uuid7(),
                occurred_at=now,
            ),
        )
    return Ok(_grant_response(row, now))


async def usable_document_grant(
    db: AsyncSession,
    secret: str | None,
    action: DocumentGrantAction,
) -> Result[PatientDocumentGrant, DocumentGrantNotUsable]:
    if not secret:
        return Err(DocumentGrantNotUsable())
    secret_hash = hashlib.sha256(secret.encode("ascii")).hexdigest()
    grant = await dao_grants.by_secret_hash(db, secret_hash)
    if grant is None:
        return Err(DocumentGrantNotUsable())
    now = await clinical_server_time(db)
    if _grant_status(grant, now) != "active" or action not in grant.actions:
        return Err(DocumentGrantNotUsable())
    return Ok(grant)


async def _accessible_documents(
    db: AsyncSession, grant: PatientDocumentGrant
) -> list[ClinicalDocument]:
    root = await dao_documents.get_for_account(db, grant.account_id, grant.document_id)
    if (
        root is None
        or root.patient_id != grant.patient_id
        or root.status == "draft"
        or root.document_type not in ("prescription", "diagnostic_order")
    ):
        return []

    result = [root]
    visited: set[UUID] = {root.id}
    current = root
    for _ in range(16):
        next_id = current.superseded_by_document_id
        if next_id is None or next_id in visited:
            break
        nxt = await dao_documents.get_for_account(db, grant.account_id, next_id)
        if (
            nxt is None
            or nxt.patient_id != grant.patient_id
            or nxt.appointment_id != root.appointment_id
            or nxt.status == "draft"
            or nxt.document_type not in ("prescription", "diagnostic_order")
        ):
            break
        visited.add(nxt.id)
        result.append(nxt)
        current = nxt
    return result


async def _to_patient_view(
    db: AsyncSession, doc: ClinicalDocument
) -> PatientClinicalDocumentView:
    assert doc.document_number is not None
    assert doc.issued_date is not None
    assert doc.header_snapshot_json is not None
    assert doc.professional_snapshot_json is not None
    header = AccountHeaderSnapshot.model_validate(doc.header_snapshot_json)
    professional = ProfessionalSnapshot.model_validate(doc.professional_snapshot_json)
    rx_items = (
        await dao_rx_items.list_for_document(db, doc.account_id, doc.id)
        if doc.document_type == "prescription"
        else []
    )
    order_items = (
        await dao_order_items.list_for_document(db, doc.account_id, doc.id)
        if doc.document_type == "diagnostic_order"
        else []
    )
    available_copies: list[CopyKind] = (
        ["patient"] if doc.document_type == "prescription" else ["diagnostic_order"]
    )
    return PatientClinicalDocumentView(
        id=doc.id,
        document_type=_document_type(doc.document_type),
        status=_patient_doc_status(doc.status),
        document_number=doc.document_number,
        issued_date=doc.issued_date,
        account_display_name=header.display_name,
        professional_public_name=professional.public_name,
        clinical_reason=doc.clinical_reason,
        general_instructions=doc.general_instructions,
        prescription_items=[
            PrescriptionItemResponse.model_validate(item) for item in rx_items
        ],
        diagnostic_order_items=[
            DiagnosticOrderItemResponse.model_validate(item) for item in order_items
        ],
        superseded_by_document_id=doc.superseded_by_document_id,
        void_reason=doc.void_reason,
        available_copies=available_copies,
    )


async def read_patient_documents(
    db: AsyncSession,
    secret: str | None,
) -> Result[list[PatientClinicalDocumentView], DocumentGrantNotUsable]:
    grant = await usable_document_grant(db, secret, "read_document")
    if isinstance(grant, Err):
        return grant
    docs = await _accessible_documents(db, grant.value)
    return Ok([await _to_patient_view(db, doc) for doc in docs])


async def read_patient_document(
    db: AsyncSession,
    secret: str | None,
    document_id: UUID,
) -> Result[PatientClinicalDocumentView, DocumentGrantNotUsable]:
    grant = await usable_document_grant(db, secret, "read_document")
    if isinstance(grant, Err):
        return grant
    docs = await _accessible_documents(db, grant.value)
    target = next((doc for doc in docs if doc.id == document_id), None)
    if target is None:
        return Err(DocumentGrantNotUsable())
    return Ok(await _to_patient_view(db, target))


async def download_patient_document_artifact(
    db: AsyncSession,
    secret: str | None,
    document_id: UUID,
    copy_kind: CopyKind,
    *,
    verification_url: str | None = None,
    storage_save: StorageSave = report_storage.save,
    storage_fetch: StorageFetch = report_storage.fetch,
) -> Result[
    tuple[str, bytes],
    DocumentGrantNotUsable | DocumentStorageUnavailable,
]:
    if copy_kind not in ("patient", "diagnostic_order"):
        return Err(DocumentGrantNotUsable())
    grant = await usable_document_grant(db, secret, "download_pdf")
    if isinstance(grant, Err):
        return grant
    docs = await _accessible_documents(db, grant.value)
    target = next((doc for doc in docs if doc.id == document_id), None)
    if target is None:
        return Err(DocumentGrantNotUsable())

    expected_copy: CopyKind = (
        "patient" if target.document_type == "prescription" else "diagnostic_order"
    )
    if copy_kind != expected_copy:
        return Err(DocumentGrantNotUsable())

    artifact = await dao_artifacts.get_for_document_copy(
        db, target.account_id, target.id, copy_kind, target.template_version
    )
    if artifact is None:
        return Err(DocumentGrantNotUsable())
    is_stale = (
        target.status in ("voided", "superseded")
        and artifact.updated_at < target.updated_at
    )
    if artifact.status != "ready" or artifact.storage_key is None or is_stale:
        rendered = await render_and_store_artifact(
            db,
            target.account_id,
            target.id,
            copy_kind,
            verification_url=verification_url,
            storage_save=storage_save,
        )
        if isinstance(rendered, Err):
            return Err(DocumentGrantNotUsable())
        artifact = await dao_artifacts.get_for_document_copy(
            db, target.account_id, target.id, copy_kind, target.template_version
        )
        if artifact is None or artifact.storage_key is None:
            return Err(DocumentGrantNotUsable())

    try:
        content = await storage_fetch(artifact.storage_key)
    except report_storage.StorageNotFoundError:
        return Err(DocumentGrantNotUsable())
    except report_storage.StorageError:
        return Err(DocumentStorageUnavailable())

    return Ok((artifact.content_type or "application/pdf", content))


async def issue_document_grant_http(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    document_id: UUID,
    data: DocumentGrantCreateRequest,
) -> Result[
    DocumentGrantIssuedResponse,
    InvalidCredential
    | AccessDenied
    | AccountNotFound
    | ClinicalDocumentNotFound
    | ClinicalDocumentRuleError,
]:
    if data.document_id != document_id:
        return Err(ClinicalDocumentRuleError("DOCUMENT_ID_MISMATCH"))
    async with transaction(db):
        scope = await clinical_document_scope(db, credential, account_id)
        if isinstance(scope, Err):
            return scope
        return await issue_document_grant(db, scope.value, data)


async def list_document_grants_http(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    document_id: UUID,
    query: PageQuery,
) -> Result[
    PaginatedResponse[DocumentGrantResponse],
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
        rows, total = await dao_grants.page_for_document(
            db, account_id, doc.id, page=query.page, shows=query.shows
        )
        now = await clinical_server_time(db)
        return Ok(
            PaginatedResponse[DocumentGrantResponse](
                items=[_grant_response(row, now) for row in rows],
                total=total,
            )
        )


async def revoke_document_grant_http(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    grant_id: UUID,
) -> Result[
    DocumentGrantResponse,
    InvalidCredential | AccessDenied | AccountNotFound | ClinicalDocumentNotFound,
]:
    async with transaction(db):
        scope = await clinical_document_scope(db, credential, account_id)
        if isinstance(scope, Err):
            return scope
        return await revoke_document_grant(db, scope.value, grant_id)


async def read_patient_documents_http(
    db: AsyncSession,
    secret: str | None,
    query: PageQuery,
) -> Result[PaginatedResponse[PatientClinicalDocumentView], DocumentGrantNotUsable]:
    async with transaction(db):
        result = await read_patient_documents(db, secret)
        if isinstance(result, Err):
            return result
        all_items = result.value
        offset = (query.page - 1) * query.shows
        return Ok(
            PaginatedResponse[PatientClinicalDocumentView](
                items=all_items[offset : offset + query.shows],
                total=len(all_items),
            )
        )


async def read_patient_document_http(
    db: AsyncSession,
    secret: str | None,
    document_id: UUID,
) -> Result[PatientClinicalDocumentView, DocumentGrantNotUsable]:
    async with transaction(db):
        return await read_patient_document(db, secret, document_id)


async def download_patient_document_artifact_http(
    db: AsyncSession,
    secret: str | None,
    document_id: UUID,
    copy_kind: CopyKind,
    *,
    verification_url: str | None = None,
    storage_save: StorageSave = report_storage.save,
    storage_fetch: StorageFetch = report_storage.fetch,
) -> Result[
    tuple[str, bytes],
    DocumentGrantNotUsable | DocumentStorageUnavailable,
]:
    """Three-phase Hub PDF download: never hold a DB transaction across object storage I/O."""
    if copy_kind not in ("patient", "diagnostic_order"):
        return Err(DocumentGrantNotUsable())

    # Phase 1: short auth/read transaction.
    async with transaction(db):
        grant = await usable_document_grant(db, secret, "download_pdf")
        if isinstance(grant, Err):
            return grant
        docs = await _accessible_documents(db, grant.value)
        target = next((doc for doc in docs if doc.id == document_id), None)
        if target is None:
            return Err(DocumentGrantNotUsable())
        expected_copy: CopyKind = (
            "patient" if target.document_type == "prescription" else "diagnostic_order"
        )
        if copy_kind != expected_copy:
            return Err(DocumentGrantNotUsable())
        artifact = await dao_artifacts.get_for_document_copy(
            db, target.account_id, target.id, copy_kind, target.template_version
        )
        if artifact is None:
            return Err(DocumentGrantNotUsable())
        is_stale = (
            target.status in ("voided", "superseded")
            and artifact.updated_at < target.updated_at
        )
        needs_render = (
            artifact.status != "ready" or artifact.storage_key is None or is_stale
        )
        account_id = target.account_id
        doc_id = target.id
        doc_version = target.version
        template_version = target.template_version
        qr_token_hash = target.qr_token_hash
        artifact_id = artifact.id
        storage_key = artifact.storage_key
        content_type = artifact.content_type or "application/pdf"
        state = None
        if needs_render:
            rx_items = (
                await dao_rx_items.list_for_document(db, account_id, doc_id)
                if target.document_type == "prescription"
                else []
            )
            order_items = (
                await dao_order_items.list_for_document(db, account_id, doc_id)
                if target.document_type == "diagnostic_order"
                else []
            )
            state = _to_response(target, rx_items, order_items, [artifact])

    # Phase 2: external render/upload/fetch strictly outside DB transaction.
    rendered_meta: tuple[str, str, int, str] | None = None
    render_error_code: str | None = None
    content: bytes
    if needs_render and state is not None:
        rendered = await _render_pdf_bytes_for_doc(
            state, qr_token_hash, copy_kind, account_id, verification_url
        )
        if isinstance(rendered, Err):
            render_error_code = rendered.error.code
            content = b""
        else:
            ct, sha256, pdf_bytes = rendered.value
            try:
                new_key = await storage_save(account_id, artifact_id, pdf_bytes)
                rendered_meta = (ct, sha256, len(pdf_bytes), new_key)
                content = pdf_bytes
                content_type = ct
            except report_storage.StorageError, OSError:
                render_error_code = "STORAGE_ERROR"
                content = b""
    else:
        if storage_key is None:
            return Err(DocumentGrantNotUsable())
        try:
            content = await storage_fetch(storage_key)
        except report_storage.StorageNotFoundError:
            return Err(DocumentGrantNotUsable())
        except report_storage.StorageError:
            return Err(DocumentStorageUnavailable())

    # Phase 3: short commit transaction if rendering ran.
    if needs_render and state is not None:
        async with transaction(db):
            doc_now = await dao_documents.get_for_account(db, account_id, doc_id)
            artifact_row = await dao_artifacts.get_for_document_copy_update(
                db, account_id, doc_id, copy_kind, template_version
            )
            now = await clinical_server_time(db)
            if render_error_code is not None:
                if (
                    artifact_row is not None
                    and render_error_code != "QR_SIGNING_KEY_NOT_CONFIGURED"
                ):
                    artifact_row.attempt_count += 1
                    artifact_row.status = "failed"
                    artifact_row.last_error_code = render_error_code
                    artifact_row.updated_at = now
                    await dao_artifacts.flush(db)
                if render_error_code == "STORAGE_ERROR":
                    return Err(DocumentStorageUnavailable())
                return Err(DocumentGrantNotUsable())
            if doc_now is None or doc_now.version != doc_version:
                return Err(DocumentGrantNotUsable())
            if artifact_row is not None and rendered_meta is not None:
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

    return Ok((content_type, content))
