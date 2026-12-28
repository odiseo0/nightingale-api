from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import AccountContext
from src.api.diagnostic_results.application.report_cases import (
    attachment_response,
    report_response,
    result_response,
)
from src.api.diagnostic_results.domain.reports import DiagnosticReportResponse
from src.api.diagnostic_results.domain.results import (
    DiagnosticReportResultResponse,
    ReportAttachmentResponse,
)
from src.api.diagnostic_results.repository.dao import (
    dao_report_attachments,
    dao_report_results,
    dao_reports,
)
from src.api.sync.domain.downloads import SyncItem

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def snapshot_diagnostic_reports(
    db: AsyncSession, context: AccountContext
) -> list[SyncItem]:
    account_id = context.account.id
    reports = await dao_reports.valid_snapshot(db, account_id)
    results_by_report = await dao_report_results.valid_for_reports(
        db, account_id, [report.id for report in reports]
    )
    attachments = await dao_report_attachments.valid_snapshot(db, account_id)
    report_ids_by_attachment = await dao_reports.for_attachments(
        db, account_id, [attachment.id for attachment in attachments]
    )
    items: list[SyncItem] = []

    for report in reports:
        items.append(
            SyncItem(
                entity_type="diagnostic_report",
                entity_key=report.id,
                entity_version=report.version,
                state=report_response(report),
            )
        )
        for result in results_by_report.get(report.id, ()):
            items.append(
                SyncItem(
                    entity_type="diagnostic_report_result",
                    entity_key=result.id,
                    entity_version=result.version,
                    state=result_response(result),
                )
            )

    for attachment in attachments:
        report_id = report_ids_by_attachment.get(attachment.id)
        items.append(
            SyncItem(
                entity_type="report_attachment",
                entity_key=attachment.id,
                entity_version=attachment.version,
                state=attachment_response(attachment, report_id),
            )
        )

    return items


async def export_patient_diagnostic_reports(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    *,
    include_entered_in_error: bool = False,
) -> tuple[
    list[DiagnosticReportResponse],
    list[DiagnosticReportResultResponse],
    list[ReportAttachmentResponse],
]:
    where: dict[str, object] = {"account_id": account_id, "patient_id": patient_id}
    if not include_entered_in_error:
        where["record_status"] = "valid"
    reports, _ = await dao_reports.get_multi(
        db, where=where, ordering=[("id", False)], shows=None, include_total=False
    )
    results = []
    if reports:
        result_where: dict[str, object] = {
            "account_id": account_id,
            "report_id": [report.id for report in reports],
        }
        if not include_entered_in_error:
            result_where["record_status"] = "valid"
        results, _ = await dao_report_results.get_multi(
            db,
            where=result_where,
            ordering=[("id", False)],
            shows=None,
            include_total=False,
        )
    attachments, _ = await dao_report_attachments.get_multi(
        db, where=where, ordering=[("id", False)], shows=None, include_total=False
    )
    report_ids_by_attachment: dict[UUID, UUID] = {}
    for report in sorted(reports, key=lambda r: r.record_status == "valid"):
        if report.attachment_id is not None:
            report_ids_by_attachment[report.attachment_id] = report.id
    return (
        [report_response(row) for row in reports],
        [result_response(row) for row in results],
        [
            attachment_response(row, report_ids_by_attachment.get(row.id))
            for row in attachments
        ],
    )
