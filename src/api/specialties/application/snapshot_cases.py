from typing import TYPE_CHECKING

from src.api.accounts.domain.accounts import AccountContext
from src.api.specialties.application.dental_sessions_cases import (
    lab_order_response,
    session_note_response,
)
from src.api.specialties.application.odontogram_cases import (
    finding_response,
    treatment_response,
)
from src.api.specialties.application.pediatric_preventive_cases import (
    pediatric_preventive_response,
)
from src.api.specialties.application.periodontogram_cases import (
    build_periodontal_chart_response,
)
from src.api.specialties.application.template_cases import (
    build_record_response,
    build_template_response,
)
from src.api.specialties.repository.dao import (
    dao_specialty_record_values,
    dao_specialty_records,
    dao_template_fields,
    dao_templates,
)
from src.api.specialties.repository.dental_sessions_dao import (
    dao_dental_lab_orders,
    dao_dental_session_notes,
)
from src.api.specialties.repository.pediatric_preventive_dao import (
    dao_pediatric_dental_preventive,
)
from src.api.specialties.repository.periodontogram_dao import (
    dao_periodontal_charts,
    dao_periodontal_sites,
    dao_periodontal_teeth,
)
from src.api.specialties.repository.specialty_dao import (
    dao_dental_findings,
    dao_dental_treatments,
)
from src.api.sync.domain.downloads import SyncItem

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def snapshot_specialty_templates(
    db: AsyncSession, context: AccountContext
) -> list[SyncItem]:
    account_id = context.account.id
    items: list[SyncItem] = []

    records = await dao_specialty_records.valid_snapshot(db, account_id)
    required = {(record.template_id, record.template_version) for record in records}
    templates = await dao_templates.for_snapshot(db, account_id, required)
    fields_by_template = await dao_template_fields.for_versions(
        db, account_id, [(template.id, template.version) for template in templates]
    )
    for template in templates:
        items.append(
            SyncItem(
                entity_type="specialty_template",
                entity_key={"templateId": template.id, "version": str(template.version)},
                entity_version=template.version,
                state=build_template_response(
                    template, fields_by_template.get((template.id, template.version), [])
                ),
            )
        )

    values_by_record = await dao_specialty_record_values.for_record_versions(
        db, account_id, [(record.id, record.version) for record in records]
    )
    for record in records:
        items.append(
            SyncItem(
                entity_type="specialty_record",
                entity_key=record.id,
                entity_version=record.version,
                state=build_record_response(
                    record, values_by_record.get((record.id, record.version), [])
                ),
            )
        )

    for finding in await dao_dental_findings.valid_snapshot(db, account_id):
        items.append(
            SyncItem(
                entity_type="dental_finding",
                entity_key=finding.id,
                entity_version=finding.version,
                state=finding_response(finding),
            )
        )

    for treatment in await dao_dental_treatments.valid_snapshot(db, account_id):
        items.append(
            SyncItem(
                entity_type="dental_treatment",
                entity_key=treatment.id,
                entity_version=treatment.version,
                state=treatment_response(treatment),
            )
        )

    charts = await dao_periodontal_charts.valid_snapshot(db, account_id)
    teeth_by_chart = await dao_periodontal_teeth.for_chart_versions(
        db, account_id, [(chart.id, chart.version) for chart in charts]
    )
    all_tooth_ids = [
        tooth.id for teeth in teeth_by_chart.values() for tooth in teeth
    ]
    sites_by_tooth: dict = {}
    for site in await dao_periodontal_sites.for_tooth_ids(db, all_tooth_ids):
        sites_by_tooth.setdefault(site.tooth_record_id, []).append(site)

    for chart in charts:
        chart_teeth = teeth_by_chart.get((chart.id, chart.version), [])
        chart_sites = [
            site for tooth in chart_teeth for site in sites_by_tooth.get(tooth.id, ())
        ]
        items.append(
            SyncItem(
                entity_type="dental_periodontal_chart",
                entity_key=chart.id,
                entity_version=chart.version,
                state=build_periodontal_chart_response(
                    chart, chart_teeth, chart_sites
                ),
            )
        )

    for session in await dao_dental_session_notes.valid_snapshot(db, account_id):
        items.append(
            SyncItem(
                entity_type="dental_session_note",
                entity_key=session.id,
                entity_version=session.version,
                state=session_note_response(session),
            )
        )

    for order in await dao_dental_lab_orders.valid_snapshot(db, account_id):
        items.append(
            SyncItem(
                entity_type="dental_lab_order",
                entity_key=order.id,
                entity_version=order.version,
                state=lab_order_response(order),
            )
        )

    for preventive in await dao_pediatric_dental_preventive.valid_snapshot(db, account_id):
        items.append(
            SyncItem(
                entity_type="pediatric_dental_preventive_record",
                entity_key=preventive.id,
                entity_version=preventive.version,
                state=pediatric_preventive_response(preventive),
            )
        )

    return items
