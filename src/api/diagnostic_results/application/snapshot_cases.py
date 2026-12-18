from typing import TYPE_CHECKING

from src.api.accounts.domain.accounts import AccountContext
from src.api.diagnostic_results.application.report_cases import (
    attachment_response,
    report_response,
    result_response,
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
