from __future__ import annotations

from typing import TYPE_CHECKING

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
from src.api.sync.domain.downloads import SyncItem

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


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
        await dao_medical_certificate_details.list_for_documents(db, account_id, cert_ids)
        if cert_ids
        else {}
    )
    ref_map = (
        await dao_specialist_referral_details.list_for_documents(db, account_id, ref_ids)
        if ref_ids
        else {}
    )
    artifact_map = await dao_artifacts.list_for_documents(db, account_id, doc_ids)

    return [
        SyncItem(
            entity_type="clinical_document",
            entity_key=row.id,
            entity_version=row.version,
            state=_to_response(
                row,
                rx_map.get(row.id, []),
                order_map.get(row.id, []),
                artifact_map.get(row.id, []),
                medical_leave=leave_map.get(row.id),
                medical_certificate=cert_map.get(row.id),
                specialist_referral=ref_map.get(row.id),
            ),
        )
        for row in rows
    ]
