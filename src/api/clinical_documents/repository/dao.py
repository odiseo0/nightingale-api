from collections import defaultdict
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, inspect, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.clinical_documents.repository.models import (
    ClinicalDocument,
    ClinicalDocumentArtifact,
    ClinicalDocumentHistory,
    ClinicalDocumentSequence,
    DiagnosticOrderItem,
    MedicalCertificateDetail,
    MedicalLeaveDetail,
    PatientDocumentGrant,
    PrescriptionItem,
    SpecialistReferralDetail,
)
from src.core.db import DAO
from src.core.schema import BaseModel


class ClinicalDocumentDAO(DAO[ClinicalDocument, BaseModel, BaseModel]):
    async def get_for_account(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
    ) -> ClinicalDocument | None:
        statement = (
            select(ClinicalDocument)
            .where(
                ClinicalDocument.account_id == account_id,
                ClinicalDocument.id == document_id,
            )
            .execution_options(populate_existing=True)
        )
        return await db.scalar(statement)

    async def by_qr_token_hash(
        self,
        db: AsyncSession,
        qr_token_hash: str,
    ) -> ClinicalDocument | None:
        statement = (
            select(ClinicalDocument)
            .where(ClinicalDocument.qr_token_hash == qr_token_hash)
            .execution_options(populate_existing=True)
        )
        return await db.scalar(statement)

    async def get_for_account_update(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
    ) -> ClinicalDocument | None:
        statement = (
            select(ClinicalDocument)
            .where(
                ClinicalDocument.account_id == account_id,
                ClinicalDocument.id == document_id,
            )
            .execution_options(populate_existing=True)
            .with_for_update()
        )
        return await db.scalar(statement)

    async def list_for_account(
        self,
        db: AsyncSession,
        account_id: UUID,
        *,
        patient_id: UUID | None = None,
        document_type: str | None = None,
        status: str | None = None,
        appointment_id: UUID | None = None,
        encounter_id: UUID | None = None,
        page: int = 1,
        shows: int = 100,
    ) -> tuple[list[ClinicalDocument], int]:
        filters = [ClinicalDocument.account_id == account_id]
        if patient_id is not None:
            filters.append(ClinicalDocument.patient_id == patient_id)
        if document_type is not None:
            filters.append(ClinicalDocument.document_type == document_type)
        if status is not None:
            filters.append(ClinicalDocument.status == status)
        if appointment_id is not None:
            filters.append(ClinicalDocument.appointment_id == appointment_id)
        if encounter_id is not None:
            filters.append(ClinicalDocument.encounter_id == encounter_id)

        total = int(
            await db.scalar(
                select(func.count()).select_from(ClinicalDocument).where(*filters)
            )
            or 0
        )
        offset = (page - 1) * shows
        rows = list(
            await db.scalars(
                select(ClinicalDocument)
                .where(*filters)
                .order_by(
                    ClinicalDocument.created_at.desc(), ClinicalDocument.id.desc()
                )
                .limit(shows)
                .offset(offset)
            )
        )
        return rows, total


class PrescriptionItemDAO(DAO[PrescriptionItem, BaseModel, BaseModel]):
    async def list_for_document(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
    ) -> list[PrescriptionItem]:
        statement = (
            select(PrescriptionItem)
            .where(
                PrescriptionItem.account_id == account_id,
                PrescriptionItem.document_id == document_id,
            )
            .order_by(PrescriptionItem.position.asc())
        )
        return list(await db.scalars(statement))

    async def list_for_documents(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_ids: list[UUID],
    ) -> dict[UUID, list[PrescriptionItem]]:
        grouped: dict[UUID, list[PrescriptionItem]] = defaultdict(list)
        if not document_ids:
            return grouped
        statement = (
            select(PrescriptionItem)
            .where(
                PrescriptionItem.account_id == account_id,
                PrescriptionItem.document_id.in_(document_ids),
            )
            .order_by(
                PrescriptionItem.document_id.asc(), PrescriptionItem.position.asc()
            )
        )
        for row in await db.scalars(statement):
            grouped[row.document_id].append(row)
        return grouped

    async def replace_for_document(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
        items: list[PrescriptionItem],
    ) -> list[PrescriptionItem]:
        await db.execute(
            delete(PrescriptionItem).where(
                PrescriptionItem.account_id == account_id,
                PrescriptionItem.document_id == document_id,
            )
        )
        if items:
            db.add_all(items)
        await self.flush(db)
        return items


class DiagnosticOrderItemDAO(DAO[DiagnosticOrderItem, BaseModel, BaseModel]):
    async def list_for_document(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
    ) -> list[DiagnosticOrderItem]:
        statement = (
            select(DiagnosticOrderItem)
            .where(
                DiagnosticOrderItem.account_id == account_id,
                DiagnosticOrderItem.document_id == document_id,
            )
            .order_by(DiagnosticOrderItem.position.asc())
        )
        return list(await db.scalars(statement))

    async def list_for_documents(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_ids: list[UUID],
    ) -> dict[UUID, list[DiagnosticOrderItem]]:
        grouped: dict[UUID, list[DiagnosticOrderItem]] = defaultdict(list)
        if not document_ids:
            return grouped
        statement = (
            select(DiagnosticOrderItem)
            .where(
                DiagnosticOrderItem.account_id == account_id,
                DiagnosticOrderItem.document_id.in_(document_ids),
            )
            .order_by(
                DiagnosticOrderItem.document_id.asc(),
                DiagnosticOrderItem.position.asc(),
            )
        )
        for row in await db.scalars(statement):
            grouped[row.document_id].append(row)
        return grouped

    async def replace_for_document(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
        items: list[DiagnosticOrderItem],
    ) -> list[DiagnosticOrderItem]:
        await db.execute(
            delete(DiagnosticOrderItem).where(
                DiagnosticOrderItem.account_id == account_id,
                DiagnosticOrderItem.document_id == document_id,
            )
        )
        if items:
            db.add_all(items)
        await self.flush(db)
        return items


class ClinicalDocumentHistoryDAO(DAO[ClinicalDocumentHistory, BaseModel, BaseModel]):
    async def list_for_document(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
    ) -> list[ClinicalDocumentHistory]:
        statement = (
            select(ClinicalDocumentHistory)
            .where(
                ClinicalDocumentHistory.account_id == account_id,
                ClinicalDocumentHistory.document_id == document_id,
            )
            .order_by(
                ClinicalDocumentHistory.version.asc(),
                ClinicalDocumentHistory.occurred_at.asc(),
            )
        )
        return list(await db.scalars(statement))

    async def page_for_document(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
        *,
        page: int = 1,
        shows: int = 100,
    ) -> tuple[list[ClinicalDocumentHistory], int]:
        filters = (
            ClinicalDocumentHistory.account_id == account_id,
            ClinicalDocumentHistory.document_id == document_id,
        )
        total = int(
            await db.scalar(
                select(func.count())
                .select_from(ClinicalDocumentHistory)
                .where(*filters)
            )
            or 0
        )
        offset = (page - 1) * shows
        rows = list(
            await db.scalars(
                select(ClinicalDocumentHistory)
                .where(*filters)
                .order_by(
                    ClinicalDocumentHistory.version.asc(),
                    ClinicalDocumentHistory.occurred_at.asc(),
                )
                .limit(shows)
                .offset(offset)
            )
        )
        return rows, total


class ClinicalDocumentSequenceDAO(DAO[ClinicalDocumentSequence, BaseModel, BaseModel]):
    async def next_value(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_type: str,
        sequence_year: int,
        now: datetime,
    ) -> int:
        statement = (
            pg_insert(ClinicalDocumentSequence)
            .values(
                account_id=account_id,
                document_type=document_type,
                sequence_year=sequence_year,
                last_value=1,
                updated_at=now,
            )
            .on_conflict_do_update(
                index_elements=[
                    ClinicalDocumentSequence.account_id,
                    ClinicalDocumentSequence.document_type,
                    ClinicalDocumentSequence.sequence_year,
                ],
                set_={
                    "last_value": ClinicalDocumentSequence.last_value + 1,
                    "updated_at": now,
                },
            )
            .returning(ClinicalDocumentSequence.last_value)
        )
        value = await db.scalar(statement)
        assert value is not None
        return int(value)


class ClinicalDocumentArtifactDAO(DAO[ClinicalDocumentArtifact, BaseModel, BaseModel]):
    async def get_for_document_copy(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
        copy_kind: str,
        template_version: str,
    ) -> ClinicalDocumentArtifact | None:
        statement = (
            select(ClinicalDocumentArtifact)
            .where(
                ClinicalDocumentArtifact.account_id == account_id,
                ClinicalDocumentArtifact.document_id == document_id,
                ClinicalDocumentArtifact.copy_kind == copy_kind,
                ClinicalDocumentArtifact.template_version == template_version,
            )
            .execution_options(populate_existing=True)
        )
        return await db.scalar(statement)

    async def get_for_document_copy_update(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
        copy_kind: str,
        template_version: str,
    ) -> ClinicalDocumentArtifact | None:
        statement = (
            select(ClinicalDocumentArtifact)
            .where(
                ClinicalDocumentArtifact.account_id == account_id,
                ClinicalDocumentArtifact.document_id == document_id,
                ClinicalDocumentArtifact.copy_kind == copy_kind,
                ClinicalDocumentArtifact.template_version == template_version,
            )
            .execution_options(populate_existing=True)
            .with_for_update()
        )
        return await db.scalar(statement)

    async def add_many(
        self,
        db: AsyncSession,
        artifacts: list[ClinicalDocumentArtifact],
    ) -> list[ClinicalDocumentArtifact]:
        if artifacts:
            db.add_all(artifacts)
            await self.flush(db)
        return artifacts

    async def list_for_document(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
    ) -> list[ClinicalDocumentArtifact]:
        statement = (
            select(ClinicalDocumentArtifact)
            .where(
                ClinicalDocumentArtifact.account_id == account_id,
                ClinicalDocumentArtifact.document_id == document_id,
            )
            .execution_options(populate_existing=True)
            .order_by(ClinicalDocumentArtifact.copy_kind.asc())
        )
        return list(await db.scalars(statement))

    async def list_for_documents(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_ids: list[UUID],
    ) -> dict[UUID, list[ClinicalDocumentArtifact]]:
        grouped: dict[UUID, list[ClinicalDocumentArtifact]] = defaultdict(list)
        if not document_ids:
            return grouped
        statement = (
            select(ClinicalDocumentArtifact)
            .where(
                ClinicalDocumentArtifact.account_id == account_id,
                ClinicalDocumentArtifact.document_id.in_(document_ids),
            )
            .execution_options(populate_existing=True)
            .order_by(
                ClinicalDocumentArtifact.document_id.asc(),
                ClinicalDocumentArtifact.copy_kind.asc(),
            )
        )
        for row in await db.scalars(statement):
            grouped[row.document_id].append(row)
        return grouped


class PatientDocumentGrantDAO(DAO[PatientDocumentGrant, BaseModel, BaseModel]):
    async def get_for_account(
        self,
        db: AsyncSession,
        account_id: UUID,
        grant_id: UUID,
    ) -> PatientDocumentGrant | None:
        statement = (
            select(PatientDocumentGrant)
            .where(
                PatientDocumentGrant.account_id == account_id,
                PatientDocumentGrant.id == grant_id,
            )
            .execution_options(populate_existing=True)
        )
        return await db.scalar(statement)

    async def get_for_account_update(
        self,
        db: AsyncSession,
        account_id: UUID,
        grant_id: UUID,
    ) -> PatientDocumentGrant | None:
        statement = (
            select(PatientDocumentGrant)
            .where(
                PatientDocumentGrant.account_id == account_id,
                PatientDocumentGrant.id == grant_id,
            )
            .execution_options(populate_existing=True)
            .with_for_update()
        )
        return await db.scalar(statement)

    async def by_secret_hash(
        self,
        db: AsyncSession,
        secret_hash: str,
    ) -> PatientDocumentGrant | None:
        statement = (
            select(PatientDocumentGrant)
            .where(PatientDocumentGrant.secret_hash == secret_hash)
            .execution_options(populate_existing=True)
        )
        return await db.scalar(statement)

    async def list_for_document(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
    ) -> list[PatientDocumentGrant]:
        statement = (
            select(PatientDocumentGrant)
            .where(
                PatientDocumentGrant.account_id == account_id,
                PatientDocumentGrant.document_id == document_id,
            )
            .execution_options(populate_existing=True)
            .order_by(PatientDocumentGrant.created_at.desc())
        )
        return list(await db.scalars(statement))

    async def page_for_document(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
        *,
        page: int = 1,
        shows: int = 100,
    ) -> tuple[list[PatientDocumentGrant], int]:
        filters = (
            PatientDocumentGrant.account_id == account_id,
            PatientDocumentGrant.document_id == document_id,
        )
        total = int(
            await db.scalar(
                select(func.count()).select_from(PatientDocumentGrant).where(*filters)
            )
            or 0
        )
        offset = (page - 1) * shows
        rows = list(
            await db.scalars(
                select(PatientDocumentGrant)
                .where(*filters)
                .order_by(PatientDocumentGrant.created_at.desc())
                .limit(shows)
                .offset(offset)
            )
        )
        return rows, total


class MedicalLeaveDetailDAO(DAO[MedicalLeaveDetail, BaseModel, BaseModel]):
    async def get_for_document(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
    ) -> MedicalLeaveDetail | None:
        statement = (
            select(MedicalLeaveDetail)
            .where(
                MedicalLeaveDetail.account_id == account_id,
                MedicalLeaveDetail.document_id == document_id,
            )
            .execution_options(populate_existing=True)
        )
        return await db.scalar(statement)

    async def list_for_documents(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_ids: list[UUID],
    ) -> dict[UUID, MedicalLeaveDetail]:
        if not document_ids:
            return {}
        statement = (
            select(MedicalLeaveDetail)
            .where(
                MedicalLeaveDetail.account_id == account_id,
                MedicalLeaveDetail.document_id.in_(document_ids),
            )
            .execution_options(populate_existing=True)
        )
        return {row.document_id: row for row in await db.scalars(statement)}

    async def upsert_for_document(
        self,
        db: AsyncSession,
        row: MedicalLeaveDetail,
    ) -> MedicalLeaveDetail:
        state = inspect(row, raiseerr=False)
        if state is not None and state.persistent and state.session is db.sync_session:
            await self.flush(db)
            return row
        existing = await self.get_for_document(db, row.account_id, row.document_id)
        if existing is None:
            db.add(row)
            await self.flush(db)
            return row
        existing.scope = row.scope
        existing.start_date = row.start_date
        existing.end_date = row.end_date
        existing.rest_days = row.rest_days
        existing.include_diagnosis = row.include_diagnosis
        existing.diagnosis_text = row.diagnosis_text
        existing.recommendations = row.recommendations
        await self.flush(db)
        return existing


class MedicalCertificateDetailDAO(DAO[MedicalCertificateDetail, BaseModel, BaseModel]):
    async def get_for_document(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
    ) -> MedicalCertificateDetail | None:
        statement = (
            select(MedicalCertificateDetail)
            .where(
                MedicalCertificateDetail.account_id == account_id,
                MedicalCertificateDetail.document_id == document_id,
            )
            .execution_options(populate_existing=True)
        )
        return await db.scalar(statement)

    async def list_for_documents(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_ids: list[UUID],
    ) -> dict[UUID, MedicalCertificateDetail]:
        if not document_ids:
            return {}
        statement = (
            select(MedicalCertificateDetail)
            .where(
                MedicalCertificateDetail.account_id == account_id,
                MedicalCertificateDetail.document_id.in_(document_ids),
            )
            .execution_options(populate_existing=True)
        )
        return {row.document_id: row for row in await db.scalars(statement)}

    async def upsert_for_document(
        self,
        db: AsyncSession,
        row: MedicalCertificateDetail,
    ) -> MedicalCertificateDetail:
        state = inspect(row, raiseerr=False)
        if state is not None and state.persistent and state.session is db.sync_session:
            await self.flush(db)
            return row
        existing = await self.get_for_document(db, row.account_id, row.document_id)
        if existing is None:
            db.add(row)
            await self.flush(db)
            return row
        existing.purpose = row.purpose
        existing.certificate_body = row.certificate_body
        existing.recipient = row.recipient
        await self.flush(db)
        return existing


class SpecialistReferralDetailDAO(DAO[SpecialistReferralDetail, BaseModel, BaseModel]):
    async def get_for_document(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_id: UUID,
    ) -> SpecialistReferralDetail | None:
        statement = (
            select(SpecialistReferralDetail)
            .where(
                SpecialistReferralDetail.account_id == account_id,
                SpecialistReferralDetail.document_id == document_id,
            )
            .execution_options(populate_existing=True)
        )
        return await db.scalar(statement)

    async def list_for_documents(
        self,
        db: AsyncSession,
        account_id: UUID,
        document_ids: list[UUID],
    ) -> dict[UUID, SpecialistReferralDetail]:
        if not document_ids:
            return {}
        statement = (
            select(SpecialistReferralDetail)
            .where(
                SpecialistReferralDetail.account_id == account_id,
                SpecialistReferralDetail.document_id.in_(document_ids),
            )
            .execution_options(populate_existing=True)
        )
        return {row.document_id: row for row in await db.scalars(statement)}

    async def upsert_for_document(
        self,
        db: AsyncSession,
        row: SpecialistReferralDetail,
    ) -> SpecialistReferralDetail:
        state = inspect(row, raiseerr=False)
        if state is not None and state.persistent and state.session is db.sync_session:
            await self.flush(db)
            return row
        existing = await self.get_for_document(db, row.account_id, row.document_id)
        if existing is None:
            db.add(row)
            await self.flush(db)
            return row
        existing.target_specialty = row.target_specialty
        existing.priority = row.priority
        existing.referral_reason = row.referral_reason
        existing.clinical_summary = row.clinical_summary
        existing.studies_summary = row.studies_summary
        existing.target_professional_name = row.target_professional_name
        await self.flush(db)
        return existing
