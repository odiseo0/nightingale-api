from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import DAO
from src.core.schema import BaseModel

from .models import (
    DiagnosticReport,
    DiagnosticReportHistory,
    DiagnosticReportResult,
    DiagnosticReportResultHistory,
    ReportAttachment,
    ReportAttachmentHistory,
)


class DiagnosticReportDAO(DAO[DiagnosticReport, BaseModel, BaseModel]):
    async def page(self, db, account_id: UUID, patient_id: UUID, query):
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.patient_id == patient_id
        )

        if query.report_kind is not None:
            statement = statement.where(self.model.report_kind == query.report_kind)

        if query.report_status is not None:
            statement = statement.where(self.model.report_status == query.report_status)

        if query.imaging_modality is not None:
            statement = statement.where(
                self.model.imaging_modality == query.imaging_modality
            )

        if query.tooth_fdi is not None:
            statement = statement.where(self.model.teeth_fdi.any(query.tooth_fdi))

        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.sample_date, self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows), total

    async def valid_snapshot(self, db, account_id: UUID) -> list[DiagnosticReport]:
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id, self.model.record_status == "valid"
            )
        )

        return list(rows)

    async def for_attachment(
        self, db: AsyncSession, account_id: UUID, attachment_id: UUID
    ) -> UUID | None:
        return await db.scalar(
            select(self.model.id)
            .join(self.model.attachment)
            .where(
                self.model.account_id == account_id,
                ReportAttachment.id == attachment_id,
            )
            .order_by(self.model.date_added.asc(), self.model.id.asc())
            .limit(1)
        )

    async def for_attachments(
        self, db: AsyncSession, account_id: UUID, attachment_ids: Sequence[UUID]
    ) -> dict[UUID, UUID]:
        if not attachment_ids:
            return {}

        rows = (
            await db.execute(
                select(ReportAttachment.id, self.model.id)
                .join(self.model.attachment)
                .where(
                    self.model.account_id == account_id,
                    ReportAttachment.id.in_(attachment_ids),
                )
                .order_by(self.model.date_added.asc(), self.model.id.asc())
            )
        ).all()

        resolved: dict[UUID, UUID] = {}
        for attachment_id, report_id in rows:
            resolved.setdefault(attachment_id, report_id)
        return resolved


class DiagnosticReportResultDAO(DAO[DiagnosticReportResult, BaseModel, BaseModel]):
    async def for_report(
        self, db, account_id: UUID, report_id: UUID
    ) -> list[DiagnosticReportResult]:
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id,
                self.model.report_id == report_id,
            )
        )

        return list(rows)

    async def valid_for_reports(
        self, db: AsyncSession, account_id: UUID, report_ids: Sequence[UUID]
    ) -> dict[UUID, list[DiagnosticReportResult]]:
        if not report_ids:
            return {}

        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id,
                self.model.report_id.in_(report_ids),
                self.model.record_status == "valid",
            )
        )
        grouped: dict[UUID, list[DiagnosticReportResult]] = {}
        for row in rows:
            grouped.setdefault(row.report_id, []).append(row)

        return grouped

    async def page_for_report(
        self, db: AsyncSession, account_id: UUID, report_id: UUID, query
    ) -> tuple[list[DiagnosticReportResult], int]:
        statement = select(self.model).where(
            self.model.account_id == account_id,
            self.model.report_id == report_id,
        )
        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows), total


class ReportAttachmentDAO(DAO[ReportAttachment, BaseModel, BaseModel]):
    async def valid_snapshot(self, db, account_id):
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id, self.model.record_status == "valid"
            )
        )

        return list(rows)

    async def page_for_patient(self, db, account_id, patient_id, offset, shows):
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.patient_id == patient_id
        )
        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.uploaded_at, self.model.id)
            .offset(offset)
            .limit(shows)
        )

        return list(rows), total


dao_reports = DiagnosticReportDAO(DiagnosticReport)
dao_report_histories = DAO(DiagnosticReportHistory)
dao_report_results = DiagnosticReportResultDAO(DiagnosticReportResult)
dao_report_result_histories = DAO(DiagnosticReportResultHistory)
dao_report_attachments = ReportAttachmentDAO(ReportAttachment)
dao_report_attachment_histories = DAO(ReportAttachmentHistory)
