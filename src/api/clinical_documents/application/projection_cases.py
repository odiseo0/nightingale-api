from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import AccountContext
from src.api.clinical_documents.application.document_cases import (
    _to_response,
    dao_artifacts,
    dao_documents,
    dao_medical_certificate_details,
    dao_medical_leave_details,
    dao_order_items,
    dao_rx_items,
    dao_specialist_referral_details,
)
from src.api.clinical_documents.domain.documents import ClinicalDocumentResponse
from src.api.sync.domain.downloads import SyncItem

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.ext.asyncio import AsyncSession

    from src.api.clinical_documents.repository.models import ClinicalDocument


async def _hydrate_documents(
    db: AsyncSession, account_id: UUID, rows: Sequence[ClinicalDocument]
) -> list[ClinicalDocumentResponse]:
    doc_ids = [row.id for row in rows]
    rx_map = await dao_rx_items.list_for_documents(db, account_id, doc_ids)
    order_map = await dao_order_items.list_for_documents(db, account_id, doc_ids)
    leave_ids = [row.id for row in rows if row.document_type == "medical_leave"]
    cert_ids = [row.id for row in rows if row.document_type == "medical_certificate"]
    ref_ids = [row.id for row in rows if row.document_type == "specialist_referral"]
    leave_map = (
        await dao_medical_leave_details.list_for_documents(db, account_id, leave_ids)
        if leave_ids
        else {}
    )
    cert_map = (
        await dao_medical_certificate_details.list_for_documents(
            db, account_id, cert_ids
        )
        if cert_ids
        else {}
    )
    ref_map = (
        await dao_specialist_referral_details.list_for_documents(
            db, account_id, ref_ids
        )
        if ref_ids
        else {}
    )
    artifact_map = await dao_artifacts.list_for_documents(db, account_id, doc_ids)
    return [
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


async def snapshot_clinical_documents(
    db: AsyncSession, context: AccountContext
) -> list[SyncItem]:
    """Snapshot for the closed clinical_documents audience (D29 / T23).

    Includes drafts and issued/superseded/voided documents with item lists and
    artifact metadata; never includes PDF bytes, qr_token_hash, or grant secrets.
    """
    if not (
        context.owner
        or context.clinical_document_permissions.granted("clinical_documents_read")
    ):
        return []

    account_id = context.account.id
    rows, _ = await dao_documents.list_for_account(db, account_id, page=1, shows=500)
    if not rows:
        return []

    hydrated = await _hydrate_documents(db, account_id, rows)
    return [
        SyncItem(
            entity_type="clinical_document",
            entity_key=state.id,
            entity_version=state.version,
            state=state,
        )
        for state in hydrated
    ]


async def export_patient_clinical_documents(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    *,
    include_voided: bool = False,
) -> list[ClinicalDocumentResponse]:
    all_rows = []
    page = 1
    batch_size = 500
    while True:
        batch, _ = await dao_documents.list_for_account(
            db, account_id, patient_id=patient_id, page=page, shows=batch_size
        )
        if not batch:
            break
        all_rows.extend(
            row for row in batch if include_voided or row.status != "voided"
        )
        if len(batch) < batch_size:
            break
        page += 1
    if not all_rows:
        return []

    return await _hydrate_documents(db, account_id, all_rows)
