from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
    has_dentistry_module,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_records.application.access_cases import (
    clinical_page,
    clinical_read_scope,
    record_clinical_read,
)
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.encounters.application.encounters_cases import valid_encounter_for_record
from src.api.patients.application.patients_cases import (
    clinical_patient,
    clinical_server_time,
    lock_clinical_patient,
)
from src.api.specialties.domain.periodontogram import (
    PERIODONTAL_SITE_ORDER,
    DentalPeriodontalChartHistoryResponse,
    DentalPeriodontalChartQuery,
    DentalPeriodontalChartResponse,
    DentalPeriodontalCompareQuery,
    DentalPeriodontalComparisonResponse,
    InvalidateDentalPeriodontalChartPayload,
    PeriodontalSiteResponse,
    PeriodontalToothInput,
    PeriodontalToothResponse,
    RecordDentalPeriodontalChartPayload,
    UpdateDentalPeriodontalChartPayload,
    compare_periodontal_charts,
    compute_nic_mm,
    summarize_periodontal_teeth,
)
from src.api.specialties.repository.models import (
    DentalPeriodontalChart,
    DentalPeriodontalChartHistory,
    DentalPeriodontalSite,
    DentalPeriodontalTooth,
)
from src.api.specialties.repository.periodontogram_dao import (
    dao_periodontal_chart_histories,
    dao_periodontal_charts,
    dao_periodontal_sites,
    dao_periodontal_teeth,
)
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import PageQuery
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

PERIODONTAL_ACTIONS = (
    "RecordDentalPeriodontalChart",
    "UpdateDentalPeriodontalChart",
    "InvalidateDentalPeriodontalChart",
)


def _build_teeth_responses(
    tooth_rows: list[DentalPeriodontalTooth],
    site_rows: list[DentalPeriodontalSite],
) -> list[PeriodontalToothResponse]:
    sites_by_tooth: dict[UUID, list[DentalPeriodontalSite]] = {}
    for site in site_rows:
        sites_by_tooth.setdefault(site.tooth_record_id, []).append(site)

    order_index = {code: idx for idx, code in enumerate(PERIODONTAL_SITE_ORDER)}
    responses: list[PeriodontalToothResponse] = []
    for tooth in sorted(tooth_rows, key=lambda item: item.tooth_fdi):
        sorted_sites = sorted(
            sites_by_tooth.get(tooth.id, []),
            key=lambda item: order_index.get(item.site_code, 99),
        )
        site_responses = [
            PeriodontalSiteResponse(
                site_code=site.site_code,
                probing_depth_mm=site.probing_depth_mm,
                gingival_margin_mm=site.gingival_margin_mm,
                bleeding_on_probing=site.bleeding_on_probing,
                suppuration=site.suppuration,
                plaque=site.plaque,
                nic_mm=compute_nic_mm(site.probing_depth_mm, site.gingival_margin_mm),
                is_active_pocket=site.probing_depth_mm >= 4,
            )
            for site in sorted_sites
        ]
        responses.append(
            PeriodontalToothResponse(
                tooth_fdi=tooth.tooth_fdi,
                is_missing=tooth.is_missing,
                is_implant=tooth.is_implant,
                mobility_grade=tooth.mobility_grade,
                furcation_grade=tooth.furcation_grade,
                note=tooth.note,
                sites=site_responses,
            )
        )
    return responses


async def _load_teeth_for_version(
    db: AsyncSession,
    account_id: UUID,
    chart_id: UUID,
    chart_version: int,
) -> list[PeriodontalToothResponse]:
    tooth_rows = await dao_periodontal_teeth.for_chart_version(
        db, account_id, chart_id, chart_version
    )
    site_rows = await dao_periodontal_sites.for_tooth_ids(
        db, [tooth.id for tooth in tooth_rows]
    )
    return _build_teeth_responses(tooth_rows, site_rows)


def build_periodontal_chart_response(
    row: DentalPeriodontalChart | DentalPeriodontalChartHistory,
    tooth_rows: list[DentalPeriodontalTooth],
    site_rows: list[DentalPeriodontalSite],
) -> DentalPeriodontalChartResponse:
    teeth = _build_teeth_responses(tooth_rows, site_rows)
    return DentalPeriodontalChartResponse(
        chart_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        charted_at=row.charted_at,
        notes=row.notes,
        captured_at_local=row.captured_at_local,
        teeth=teeth,
        summary=summarize_periodontal_teeth(teeth),
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


async def periodontal_chart_response(
    db: AsyncSession, row: DentalPeriodontalChart | DentalPeriodontalChartHistory
) -> DentalPeriodontalChartResponse:
    teeth = await _load_teeth_for_version(db, row.account_id, row.id, row.version)
    return DentalPeriodontalChartResponse(
        chart_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        charted_at=row.charted_at,
        notes=row.notes,
        captured_at_local=row.captured_at_local,
        teeth=teeth,
        summary=summarize_periodontal_teeth(teeth),
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


async def _periodontal_history_response(
    db: AsyncSession, row: DentalPeriodontalChartHistory
) -> DentalPeriodontalChartHistoryResponse:
    base = await periodontal_chart_response(db, row)
    return DentalPeriodontalChartHistoryResponse(
        **base.model_dump(),
        action=row.action,
        actor_user_id=row.actor_user_id,
        operation_id=row.operation_id,
        changed_at=row.changed_at,
    )


async def _persist_teeth_for_version(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    chart_id: UUID,
    chart_version: int,
    teeth: list[PeriodontalToothInput],
) -> None:
    tooth_rows: list[DentalPeriodontalTooth] = []
    site_rows: list[DentalPeriodontalSite] = []

    for tooth in teeth:
        tooth_id = uuid7()
        tooth_rows.append(
            DentalPeriodontalTooth(
                id=tooth_id,
                account_id=account_id,
                patient_id=patient_id,
                chart_id=chart_id,
                chart_version=chart_version,
                tooth_fdi=tooth.tooth_fdi,
                is_missing=tooth.is_missing,
                is_implant=tooth.is_implant,
                mobility_grade=tooth.mobility_grade,
                furcation_grade=tooth.furcation_grade,
                note=tooth.note,
            )
        )
        for site in tooth.sites:
            site_rows.append(
                DentalPeriodontalSite(
                    id=uuid7(),
                    account_id=account_id,
                    patient_id=patient_id,
                    tooth_record_id=tooth_id,
                    site_code=site.site_code,
                    probing_depth_mm=site.probing_depth_mm,
                    gingival_margin_mm=site.gingival_margin_mm,
                    bleeding_on_probing=site.bleeding_on_probing,
                    suppuration=site.suppuration,
                    plaque=site.plaque,
                )
            )

    await dao_periodontal_teeth.add_many(db, tooth_rows)
    await dao_periodontal_sites.add_many(db, site_rows)


def _teeth_to_inputs(
    teeth: list[PeriodontalToothResponse],
) -> list[PeriodontalToothInput]:
    return [
        PeriodontalToothInput(
            tooth_fdi=tooth.tooth_fdi,
            is_missing=tooth.is_missing,
            is_implant=tooth.is_implant,
            mobility_grade=tooth.mobility_grade,
            furcation_grade=tooth.furcation_grade,
            note=tooth.note,
            sites=[
                site.model_dump(exclude={"nic_mm", "is_active_pocket"})
                for site in tooth.sites
            ],
        )
        for tooth in teeth
    ]


async def apply_periodontal_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload,
    operation_id: UUID,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if context.clinical_permissions.specialty_templates != "read_write":
        return Err(AccessDenied())
    if not has_dentistry_module(context):
        return Err(AccessDenied())

    if action == "RecordDentalPeriodontalChart":
        if not isinstance(payload, RecordDentalPeriodontalChartPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))
        if (
            await dao_periodontal_charts.get_by(
                db,
                where={"account_id": context.account.id, "id": entity_key},
                execution_options={"populate_existing": True},
            )
            is not Empty
        ):
            return Err(AccountRuleError("VERSION_CONFLICT", 1))
        if (
            await lock_clinical_patient(db, context.account.id, payload.patient_id)
            is Empty
        ):
            return Err(AccountObjectNotFound())
        if payload.encounter_id is not None and not await valid_encounter_for_record(
            db, context.account.id, payload.patient_id, payload.encounter_id
        ):
            return Err(AccountObjectNotFound())

        now = await clinical_server_time(db)
        if payload.charted_at > now:
            return Err(AccountRuleError("VALIDATION_ERROR"))

        row = DentalPeriodontalChart(
            id=entity_key,
            account_id=context.account.id,
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            charted_at=payload.charted_at,
            notes=payload.notes,
            captured_at_local=payload.captured_at_local,
            record_status="valid",
            correction_reason=None,
            created_by_user_id=context.actor.user_id,
            updated_by_user_id=context.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        await dao_periodontal_charts.add(db, row)
        await _persist_teeth_for_version(
            db, context.account.id, payload.patient_id, row.id, 1, payload.teeth
        )
        event = "created"
    else:
        row = await dao_periodontal_charts.get_by(
            db,
            where={"account_id": context.account.id, "id": entity_key},
            for_update=True,
            execution_options={"populate_existing": True},
        )
        if row is Empty:
            return Err(AccountObjectNotFound())
        if row.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", row.version))
        if row.record_status != "valid":
            return Err(AccountRuleError("INVALID_STATE_TRANSITION", row.version))

        now = await clinical_server_time(db)
        existing_teeth = await _load_teeth_for_version(
            db, row.account_id, row.id, row.version
        )

        if action == "InvalidateDentalPeriodontalChart":
            if not isinstance(payload, InvalidateDentalPeriodontalChartPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            row.record_status = "entered-in-error"
            row.correction_reason = payload.correction_reason
            teeth_to_persist = _teeth_to_inputs(existing_teeth)
            event = "invalidated"
        elif action == "UpdateDentalPeriodontalChart":
            if not isinstance(payload, UpdateDentalPeriodontalChartPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            if payload.charted_at is not None and payload.charted_at > now:
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))
            changes = payload.model_dump(exclude_unset=True)
            header_changes = {k: v for k, v in changes.items() if k != "teeth"}
            teeth_changed = payload.teeth is not None
            if not teeth_changed and all(
                getattr(row, name) == value for name, value in header_changes.items()
            ):
                return Err(AccountRuleError("NO_CHANGES", row.version))
            for name, value in header_changes.items():
                setattr(row, name, value)
            teeth_to_persist = (
                payload.teeth
                if payload.teeth is not None
                else _teeth_to_inputs(existing_teeth)
            )
            event = "updated"
        else:
            return Err(AccountRuleError("UNSUPPORTED_OPERATION"))

        row.updated_by_user_id = context.actor.user_id
        row.date_updated = now
        row.version += 1
        await dao_periodontal_charts.flush(db)
        await _persist_teeth_for_version(
            db, row.account_id, row.patient_id, row.id, row.version, teeth_to_persist
        )

    state = await periodontal_chart_response(db, row)
    await dao_periodontal_chart_histories.add(
        db,
        DentalPeriodontalChartHistory(
            account_id=row.account_id,
            id=row.id,
            patient_id=row.patient_id,
            encounter_id=row.encounter_id,
            charted_at=row.charted_at,
            notes=row.notes,
            captured_at_local=row.captured_at_local,
            record_status=row.record_status,
            correction_reason=row.correction_reason,
            version=row.version,
            created_by_user_id=row.created_by_user_id,
            updated_by_user_id=row.updated_by_user_id,
            date_added=row.date_added,
            date_updated=row.date_updated,
            action=event,
            actor_user_id=context.actor.user_id,
            operation_id=operation_id,
            changed_at=row.date_updated,
        ),
    )

    return Ok(
        AccountEffect(
            state,
            state.version,
            [
                AccountChange(
                    "dental_periodontal_chart",
                    str(row.id),
                    state,
                    state.version,
                    "clinical_specialty_templates",
                )
            ],
            False,
        )
    )


async def read_periodontal_charts(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: DentalPeriodontalChartQuery | PageQuery,
    chart_id: UUID | None = None,
):
    async with transaction(db):
        scope = await clinical_read_scope(
            db, credential, account_id, "specialty_templates"
        )
        if isinstance(scope, Err):
            return scope

        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())

        if chart_id is None:
            if not isinstance(query, DentalPeriodontalChartQuery):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            rows, total = await dao_periodontal_charts.page(
                db, account_id, patient_id, query
            )
            items = [await periodontal_chart_response(db, row) for row in rows]
            response = clinical_page(items, total, lambda item: item)
            action = "ReadDentalPeriodontalCharts"
        else:
            row = await dao_periodontal_charts.get_by(
                db,
                where={"account_id": account_id, "id": chart_id},
                execution_options={"populate_existing": True},
            )
            if row is Empty or row.patient_id != patient_id:
                return Err(AccountObjectNotFound())
            response = await periodontal_chart_response(db, row)
            action = "ReadDentalPeriodontalChart"

        await record_clinical_read(
            db,
            scope.value,
            action,
            "dental_periodontal_chart",
            str(chart_id or patient_id),
        )

    return Ok(response)


async def read_periodontal_chart_history(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    chart_id: UUID,
    query: ClinicalHistoryQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(
            db, credential, account_id, "specialty_templates"
        )
        if isinstance(scope, Err):
            return scope

        row = await dao_periodontal_charts.get_by(
            db,
            where={"account_id": account_id, "id": chart_id},
            execution_options={"populate_existing": True},
        )
        if row is Empty or row.patient_id != patient_id:
            return Err(AccountObjectNotFound())

        rows, total = await dao_periodontal_chart_histories.get_multi(
            db,
            where={"account_id": account_id, "id": chart_id},
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("version", False)],
            after_version=query.after_version,
        )
        items = [await _periodontal_history_response(db, item) for item in rows]
        response = clinical_page(items, total, lambda item: item)
        await record_clinical_read(
            db,
            scope.value,
            "ReadDentalPeriodontalChartHistory",
            "dental_periodontal_chart",
            str(chart_id),
        )

    return Ok(response)


async def read_periodontal_chart_comparison(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: DentalPeriodontalCompareQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(
            db, credential, account_id, "specialty_templates"
        )
        if isinstance(scope, Err):
            return scope

        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())

        baseline_row = await dao_periodontal_charts.get_by(
            db,
            where={"account_id": account_id, "id": query.baseline_chart_id},
            execution_options={"populate_existing": True},
        )
        current_row = await dao_periodontal_charts.get_by(
            db,
            where={"account_id": account_id, "id": query.current_chart_id},
            execution_options={"populate_existing": True},
        )
        if (
            baseline_row is Empty
            or current_row is Empty
            or baseline_row.patient_id != patient_id
            or current_row.patient_id != patient_id
            or baseline_row.record_status != "valid"
            or current_row.record_status != "valid"
        ):
            return Err(AccountObjectNotFound())

        baseline = await periodontal_chart_response(db, baseline_row)
        current = await periodontal_chart_response(db, current_row)
        response: DentalPeriodontalComparisonResponse = compare_periodontal_charts(
            baseline, current
        )
        await record_clinical_read(
            db,
            scope.value,
            "CompareDentalPeriodontalCharts",
            "dental_periodontal_chart",
            f"{query.baseline_chart_id}:{query.current_chart_id}",
        )

    return Ok(response)
