from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Literal

from src.api.clinical_documents.application.document_cases import (
    _document_type,
    dao_documents,
)
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    ProfessionalSnapshot,
    QrVerificationResponse,
)
from src.api.clinical_documents.domain.errors import ClinicalDocumentNotFound
from src.core import Err, Ok, Result
from src.core.db import transaction

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def _qr_status(value: str) -> Literal["issued", "superseded", "voided"] | None:
    if value == "issued":
        return "issued"
    if value == "superseded":
        return "superseded"
    if value == "voided":
        return "voided"
    return None


async def verify_clinical_document_qr(
    db: AsyncSession,
    token: str | None,
) -> Result[QrVerificationResponse, ClinicalDocumentNotFound]:
    """Minimal anti-enumeration public QR verification (D30 / CD-O09)."""

    if not token or not token.isascii() or not (16 <= len(token) <= 128):
        return Err(ClinicalDocumentNotFound())

    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    doc = await dao_documents.by_qr_token_hash(db, token_hash)
    if doc is None or doc.document_type == "informed_consent":
        return Err(ClinicalDocumentNotFound())

    status = _qr_status(doc.status)
    if (
        status is None
        or doc.document_number is None
        or doc.issued_date is None
        or doc.header_snapshot_json is None
        or doc.professional_snapshot_json is None
    ):
        return Err(ClinicalDocumentNotFound())

    header = AccountHeaderSnapshot.model_validate(doc.header_snapshot_json)
    professional = ProfessionalSnapshot.model_validate(doc.professional_snapshot_json)
    return Ok(
        QrVerificationResponse(
            document_number=doc.document_number,
            document_type=_document_type(doc.document_type),
            status=status,
            issued_date=doc.issued_date,
            account_display_name=header.display_name,
            professional_public_name=professional.public_name,
        )
    )


async def verify_clinical_document_qr_http(
    db: AsyncSession,
    token: str | None,
) -> Result[QrVerificationResponse, ClinicalDocumentNotFound]:
    async with transaction(db):
        return await verify_clinical_document_qr(db, token)
