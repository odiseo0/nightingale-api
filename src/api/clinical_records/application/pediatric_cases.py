from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
    has_adolescent_medicine_module,
    has_neonatology_module,
    has_pediatrics_module,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_records.application.access_cases import (
    clinical_page,
    clinical_read_scope,
    record_clinical_read,
)
from src.api.clinical_records.application.timeline_cases import (
    project_pediatric_adolescent_assessment,
    project_pediatric_development_assessment,
    project_pediatric_physical_exam,
    project_pediatric_screening,
)
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.clinical_records.domain.pediatric_adolescent import (
    ADOLESCENT_ASSESSMENT_DATA_FIELDS,
    InvalidatePediatricAdolescentAssessmentPayload,
    PediatricAdolescentAssessmentHistoryResponse,
    PediatricAdolescentAssessmentResponse,
    RecordPediatricAdolescentAssessmentPayload,
    UpdatePediatricAdolescentAssessmentPayload,
)
from src.api.clinical_records.domain.pediatric_development import (
    ASQ3_DOMAIN_SCORE_FIELDS,
    InvalidatePediatricDevelopmentAssessmentPayload,
    InvalidatePediatricScreeningPayload,
    PediatricDevelopmentAssessmentHistoryResponse,
    PediatricDevelopmentAssessmentResponse,
    PediatricQuery,
    PediatricScreeningHistoryResponse,
    PediatricScreeningResponse,
    RecordPediatricDevelopmentAssessmentPayload,
    RecordPediatricScreeningPayload,
    UpdatePediatricDevelopmentAssessmentPayload,
    UpdatePediatricScreeningPayload,
    screening_risk_band_valid,
    screening_score_valid,
)
from src.api.clinical_records.domain.pediatric_physical_exam import (
    PHYSICAL_EXAM_SYSTEMS,
    PHYSICAL_EXAM_TARGETED_FIELDS,
    InvalidatePediatricPhysicalExamPayload,
    PediatricPhysicalExamHistoryResponse,
    PediatricPhysicalExamResponse,
    RecordPediatricPhysicalExamPayload,
    UpdatePediatricPhysicalExamPayload,
    first_invalid_not_examined_system,
)
from src.api.clinical_records.repository.models import (
    PediatricAdolescentAssessment,
    PediatricAdolescentAssessmentHistory,
    PediatricDevelopmentAssessment,
    PediatricDevelopmentAssessmentHistory,
    PediatricPhysicalExam,
    PediatricPhysicalExamHistory,
    PediatricScreening,
    PediatricScreeningHistory,
)
from src.api.clinical_records.repository.pediatric_dao import (
    dao_pediatric_adolescent,
    dao_pediatric_adolescent_histories,
    dao_pediatric_development,
    dao_pediatric_development_histories,
    dao_pediatric_physical_exam_histories,
    dao_pediatric_physical_exams,
    dao_pediatric_screening_histories,
    dao_pediatric_screenings,
)
from src.api.encounters.application.encounters_cases import (
    encounter_for_record,
    valid_encounter_for_record,
)
from src.api.patients.application.patients_cases import (
    clinical_patient,
    clinical_server_time,
    clinical_today,
    lock_clinical_patient,
)
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import BaseModel
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


# AUD-26: critical milestone codes (matching desktop VPCD_MILESTONES_BY_STAGE)
# whose presence in milestones_pending_codes triggers an informative red flag at 4/9/12/18/24m.
_CRITICAL_MILESTONES_BY_AGE_MONTHS: tuple[tuple[int, frozenset[str]], ...] = (
    (4, frozenset({"lm_head", "lm_smile", "lm_track"})),
    (9, frozenset({"lmt_sit", "lmt_babble", "lmt_stranger"})),
    (12, frozenset({"lmt_sit", "lmt_babble", "t1_words", "t1_point"})),
    (18, frozenset({"t1_walk", "t1_point", "t1_words"})),
    (24, frozenset({"t1_walk", "t1_point", "t1_words", "pre_phrases"})),
)


def _development_red_flag_signal(row: PediatricDevelopmentAssessment) -> str | None:
    if row.record_status != "valid":
        return None
    alerts: list[str] = []
    if row.regression_detected:
        alerts.append("se registró pérdida o regresión de hitos previamente adquiridos")
    pending = set(getattr(row, "milestones_pending_codes", None) or [])
    if pending:
        age_m = int(row.age_months_at_assessment)
        critical_missing: set[str] = set()
        for threshold_m, codes in _CRITICAL_MILESTONES_BY_AGE_MONTHS:
            if age_m >= threshold_m:
                critical_missing.update(pending & codes)
        if critical_missing:
            alerts.append(
                f"hitos críticos pendientes a los {age_m} m ({', '.join(sorted(critical_missing))})"
            )
    if not alerts:
        return None
    return f"Alerta informativa: {'; '.join(alerts)}."


def development_response(
    row: PediatricDevelopmentAssessment,
) -> PediatricDevelopmentAssessmentResponse:
    red_flag_signal = _development_red_flag_signal(row)
    return PediatricDevelopmentAssessmentResponse(
        assessment_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        assessed_at=row.assessed_at,
        age_months_at_assessment=row.age_months_at_assessment,
        gross_motor_status=row.gross_motor_status,
        fine_motor_status=row.fine_motor_status,
        language_hearing_status=row.language_hearing_status,
        social_adaptive_status=row.social_adaptive_status,
        regression_detected=row.regression_detected,
        regression_notes=row.regression_notes,
        summary_notes=row.summary_notes,
        milestones_achieved_codes=list(
            getattr(row, "milestones_achieved_codes", None) or []
        ),
        milestones_pending_codes=list(
            getattr(row, "milestones_pending_codes", None) or []
        ),
        executive_function_notes=getattr(row, "executive_function_notes", None),
        red_flag_signal=red_flag_signal,
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


def development_history_response(
    row: PediatricDevelopmentAssessmentHistory,
) -> PediatricDevelopmentAssessmentHistoryResponse:
    return PediatricDevelopmentAssessmentHistoryResponse(
        assessment_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        assessed_at=row.assessed_at,
        age_months_at_assessment=row.age_months_at_assessment,
        gross_motor_status=row.gross_motor_status,
        fine_motor_status=row.fine_motor_status,
        language_hearing_status=row.language_hearing_status,
        social_adaptive_status=row.social_adaptive_status,
        regression_detected=row.regression_detected,
        regression_notes=row.regression_notes,
        summary_notes=row.summary_notes,
        milestones_achieved_codes=list(
            getattr(row, "milestones_achieved_codes", None) or []
        ),
        milestones_pending_codes=list(
            getattr(row, "milestones_pending_codes", None) or []
        ),
        executive_function_notes=getattr(row, "executive_function_notes", None),
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        action=row.action,
        actor_user_id=row.actor_user_id,
        operation_id=row.operation_id,
        changed_at=row.changed_at,
        version=row.version,
    )


def screening_response(row: PediatricScreening) -> PediatricScreeningResponse:
    return PediatricScreeningResponse(
        screening_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        instrument_code=row.instrument_code,
        screened_at=row.screened_at,
        raw_score=row.raw_score,
        risk_band=row.risk_band,
        self_harm_ideation_positive=getattr(row, "self_harm_ideation_positive", None),
        asq3_communication_score=getattr(row, "asq3_communication_score", None),
        asq3_gross_motor_score=getattr(row, "asq3_gross_motor_score", None),
        asq3_fine_motor_score=getattr(row, "asq3_fine_motor_score", None),
        asq3_problem_solving_score=getattr(row, "asq3_problem_solving_score", None),
        asq3_personal_social_score=getattr(row, "asq3_personal_social_score", None),
        domain_summary=row.domain_summary,
        follow_up_note=row.follow_up_note,
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


def screening_history_response(
    row: PediatricScreeningHistory,
) -> PediatricScreeningHistoryResponse:
    return PediatricScreeningHistoryResponse(
        screening_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        instrument_code=row.instrument_code,
        screened_at=row.screened_at,
        raw_score=row.raw_score,
        risk_band=row.risk_band,
        self_harm_ideation_positive=getattr(row, "self_harm_ideation_positive", None),
        asq3_communication_score=getattr(row, "asq3_communication_score", None),
        asq3_gross_motor_score=getattr(row, "asq3_gross_motor_score", None),
        asq3_fine_motor_score=getattr(row, "asq3_fine_motor_score", None),
        asq3_problem_solving_score=getattr(row, "asq3_problem_solving_score", None),
        asq3_personal_social_score=getattr(row, "asq3_personal_social_score", None),
        domain_summary=row.domain_summary,
        follow_up_note=row.follow_up_note,
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        action=row.action,
        actor_user_id=row.actor_user_id,
        operation_id=row.operation_id,
        changed_at=row.changed_at,
        version=row.version,
    )


async def apply_pediatric_development_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if context.clinical_permissions.encounters != "read_write":
        return Err(AccessDenied())
    if not has_pediatrics_module(context):
        return Err(AccessDenied())

    if action == "RecordPediatricDevelopmentAssessment":
        if not isinstance(payload, RecordPediatricDevelopmentAssessmentPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))
        existing_dev = await dao_pediatric_development.get_by(
            db,
            where={"account_id": context.account.id, "id": entity_key},
            execution_options={"populate_existing": True},
        )
        if existing_dev is not Empty:
            return Err(AccountRuleError("VERSION_CONFLICT", existing_dev.version))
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
        row = PediatricDevelopmentAssessment(
            id=entity_key,
            account_id=context.account.id,
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            **payload.model_dump(exclude={"patient_id", "encounter_id"}),
            record_status="valid",
            correction_reason=None,
            created_by_user_id=context.actor.user_id,
            updated_by_user_id=context.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        await dao_pediatric_development.add(db, row)
        event = "created"
    else:
        row = await dao_pediatric_development.get_by(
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

        if action == "InvalidatePediatricDevelopmentAssessment":
            if not isinstance(payload, InvalidatePediatricDevelopmentAssessmentPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            row.record_status = "entered-in-error"
            row.correction_reason = payload.correction_reason
            event = "invalidated"
        elif action == "UpdatePediatricDevelopmentAssessment":
            if not isinstance(payload, UpdatePediatricDevelopmentAssessmentPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            changes = payload.model_dump(exclude_unset=True)
            next_achieved = changes.get(
                "milestones_achieved_codes", row.milestones_achieved_codes or []
            )
            next_pending = changes.get(
                "milestones_pending_codes", row.milestones_pending_codes or []
            )
            if set(next_achieved) & set(next_pending):
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))
            if all(getattr(row, name) == value for name, value in changes.items()):
                return Err(AccountRuleError("NO_CHANGES", row.version))
            for name, value in changes.items():
                setattr(row, name, value)
            event = "updated"
        else:
            return Err(AccountRuleError("UNSUPPORTED_OPERATION"))

        row.updated_by_user_id = context.actor.user_id
        row.date_updated = await clinical_server_time(db)
        row.version += 1
        await dao_pediatric_development.flush(db)

    await dao_pediatric_development_histories.add(
        db,
        PediatricDevelopmentAssessmentHistory(
            account_id=row.account_id,
            id=row.id,
            patient_id=row.patient_id,
            encounter_id=row.encounter_id,
            assessed_at=row.assessed_at,
            age_months_at_assessment=row.age_months_at_assessment,
            gross_motor_status=row.gross_motor_status,
            fine_motor_status=row.fine_motor_status,
            language_hearing_status=row.language_hearing_status,
            social_adaptive_status=row.social_adaptive_status,
            regression_detected=row.regression_detected,
            regression_notes=row.regression_notes,
            summary_notes=row.summary_notes,
            milestones_achieved_codes=list(row.milestones_achieved_codes or []),
            milestones_pending_codes=list(row.milestones_pending_codes or []),
            executive_function_notes=row.executive_function_notes,
            record_status=row.record_status,
            correction_reason=row.correction_reason,
            version=row.version,
            action=event,
            actor_user_id=context.actor.user_id,
            operation_id=operation_id,
            changed_at=row.date_updated,
        ),
    )
    state = development_response(row)
    await project_pediatric_development_assessment(db, context.account.id, state)
    return Ok(
        AccountEffect(
            state,
            state.version,
            [
                AccountChange(
                    "pediatric_development_assessment",
                    str(row.id),
                    state,
                    state.version,
                    "clinical_encounters",
                )
            ],
            False,
        )
    )


async def apply_pediatric_screening_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if context.clinical_permissions.encounters != "read_write":
        return Err(AccessDenied())
    if not has_pediatrics_module(context):
        return Err(AccessDenied())

    if action == "RecordPediatricScreening":
        if not isinstance(payload, RecordPediatricScreeningPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        # D55 (O2): high-complexity ROP screening requires neonatology submodule enabled.
        if payload.instrument_code == "rop_screening" and not has_neonatology_module(
            context
        ):
            return Err(AccessDenied())
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))
        existing_scr = await dao_pediatric_screenings.get_by(
            db,
            where={"account_id": context.account.id, "id": entity_key},
            execution_options={"populate_existing": True},
        )
        if existing_scr is not Empty:
            return Err(AccountRuleError("VERSION_CONFLICT", existing_scr.version))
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
        row = PediatricScreening(
            id=entity_key,
            account_id=context.account.id,
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            **payload.model_dump(exclude={"patient_id", "encounter_id"}),
            record_status="valid",
            correction_reason=None,
            created_by_user_id=context.actor.user_id,
            updated_by_user_id=context.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        await dao_pediatric_screenings.add(db, row)
        event = "created"
    else:
        row = await dao_pediatric_screenings.get_by(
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

        if action == "InvalidatePediatricScreening":
            if not isinstance(payload, InvalidatePediatricScreeningPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            if row.instrument_code == "rop_screening" and not has_neonatology_module(
                context
            ):
                return Err(AccessDenied())
            row.record_status = "entered-in-error"
            row.correction_reason = payload.correction_reason
            event = "invalidated"
        elif action == "UpdatePediatricScreening":
            if not isinstance(payload, UpdatePediatricScreeningPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            changes = payload.model_dump(exclude_unset=True)
            next_instrument = changes.get("instrument_code", row.instrument_code)
            if (
                row.instrument_code == "rop_screening"
                or next_instrument == "rop_screening"
            ) and not has_neonatology_module(context):
                return Err(AccessDenied())
            next_score = changes.get("raw_score", row.raw_score)
            next_band = changes.get("risk_band", row.risk_band)
            next_self_harm = changes.get(
                "self_harm_ideation_positive",
                getattr(row, "self_harm_ideation_positive", None),
            )
            if next_self_harm is not None and next_instrument not in ("phq9a", "epds"):
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))
            if next_instrument != "asq3" and any(
                changes.get(f, getattr(row, f, None)) is not None
                for f in ASQ3_DOMAIN_SCORE_FIELDS
            ):
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))
            if not screening_score_valid(
                next_instrument, next_score
            ) or not screening_risk_band_valid(next_instrument, next_score, next_band):
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))
            if all(getattr(row, name) == value for name, value in changes.items()):
                return Err(AccountRuleError("NO_CHANGES", row.version))
            for name, value in changes.items():
                setattr(row, name, value)
            event = "updated"
        else:
            return Err(AccountRuleError("UNSUPPORTED_OPERATION"))

        row.updated_by_user_id = context.actor.user_id
        row.date_updated = await clinical_server_time(db)
        row.version += 1
        await dao_pediatric_screenings.flush(db)

    await dao_pediatric_screening_histories.add(
        db,
        PediatricScreeningHistory(
            account_id=row.account_id,
            id=row.id,
            patient_id=row.patient_id,
            encounter_id=row.encounter_id,
            instrument_code=row.instrument_code,
            screened_at=row.screened_at,
            raw_score=row.raw_score,
            risk_band=row.risk_band,
            self_harm_ideation_positive=row.self_harm_ideation_positive,
            asq3_communication_score=row.asq3_communication_score,
            asq3_gross_motor_score=row.asq3_gross_motor_score,
            asq3_fine_motor_score=row.asq3_fine_motor_score,
            asq3_problem_solving_score=row.asq3_problem_solving_score,
            asq3_personal_social_score=row.asq3_personal_social_score,
            domain_summary=row.domain_summary,
            follow_up_note=row.follow_up_note,
            record_status=row.record_status,
            correction_reason=row.correction_reason,
            version=row.version,
            action=event,
            actor_user_id=context.actor.user_id,
            operation_id=operation_id,
            changed_at=row.date_updated,
        ),
    )
    state = screening_response(row)
    await project_pediatric_screening(db, context.account.id, state)
    return Ok(
        AccountEffect(
            state,
            state.version,
            [
                AccountChange(
                    "pediatric_screening",
                    str(row.id),
                    state,
                    state.version,
                    "clinical_encounters",
                )
            ],
            False,
        )
    )


async def read_pediatric_development(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: PediatricQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")
        if isinstance(scope, Err):
            return scope
        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())
        rows, total = await dao_pediatric_development.page(
            db, account_id, patient_id, query
        )
        response = clinical_page(rows, total, development_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadPediatricDevelopmentAssessments",
            "pediatric_development_assessment",
            str(patient_id),
        )
    return Ok(response)


async def read_pediatric_development_history(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    assessment_id: UUID,
    query: ClinicalHistoryQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")
        if isinstance(scope, Err):
            return scope
        row = await dao_pediatric_development.get_by(
            db,
            where={"account_id": account_id, "id": assessment_id},
            execution_options={"populate_existing": True},
        )
        if row is Empty or row.patient_id != patient_id:
            return Err(AccountObjectNotFound())
        rows, total = await dao_pediatric_development_histories.get_multi(
            db,
            where={"account_id": account_id, "id": assessment_id},
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("version", False)],
            after_version=query.after_version,
        )
        response = clinical_page(rows, total, development_history_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadPediatricDevelopmentAssessmentHistory",
            "pediatric_development_assessment",
            str(assessment_id),
        )
    return Ok(response)


async def read_pediatric_screenings(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: PediatricQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")
        if isinstance(scope, Err):
            return scope
        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())
        rows, total = await dao_pediatric_screenings.page(
            db, account_id, patient_id, query
        )
        response = clinical_page(rows, total, screening_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadPediatricScreenings",
            "pediatric_screening",
            str(patient_id),
        )
    return Ok(response)


async def read_pediatric_screening_history(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    screening_id: UUID,
    query: ClinicalHistoryQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")
        if isinstance(scope, Err):
            return scope
        row = await dao_pediatric_screenings.get_by(
            db,
            where={"account_id": account_id, "id": screening_id},
            execution_options={"populate_existing": True},
        )
        if row is Empty or row.patient_id != patient_id:
            return Err(AccountObjectNotFound())
        rows, total = await dao_pediatric_screening_histories.get_multi(
            db,
            where={"account_id": account_id, "id": screening_id},
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("version", False)],
            after_version=query.after_version,
        )
        response = clinical_page(rows, total, screening_history_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadPediatricScreeningHistory",
            "pediatric_screening",
            str(screening_id),
        )
    return Ok(response)


_PHYSICAL_EXAM_DATA_FIELDS: tuple[str, ...] = (
    "examined_at",
    "captured_at_local",
    "age_stage",
    *(
        field
        for system in PHYSICAL_EXAM_SYSTEMS
        for field in (f"{system}_status", f"{system}_note")
    ),
    *PHYSICAL_EXAM_TARGETED_FIELDS,
    "summary_notes",
)


def physical_exam_response(row: PediatricPhysicalExam) -> PediatricPhysicalExamResponse:
    return PediatricPhysicalExamResponse(
        exam_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        **{name: getattr(row, name) for name in _PHYSICAL_EXAM_DATA_FIELDS},
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


def physical_exam_history_response(
    row: PediatricPhysicalExamHistory,
) -> PediatricPhysicalExamHistoryResponse:
    return PediatricPhysicalExamHistoryResponse(
        exam_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        **{name: getattr(row, name) for name in _PHYSICAL_EXAM_DATA_FIELDS},
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        action=row.action,
        actor_user_id=row.actor_user_id,
        operation_id=row.operation_id,
        changed_at=row.changed_at,
        version=row.version,
    )


async def apply_pediatric_physical_exam_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID,
    *,
    occurred_at_local: datetime | None = None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if context.clinical_permissions.encounters != "read_write":
        return Err(AccessDenied())
    if not has_pediatrics_module(context):
        return Err(AccessDenied())

    if action == "RecordPediatricPhysicalExam":
        if not isinstance(payload, RecordPediatricPhysicalExamPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))
        existing_exam = await dao_pediatric_physical_exams.get_by(
            db,
            where={"account_id": context.account.id, "id": entity_key},
            execution_options={"populate_existing": True},
        )
        if existing_exam is not Empty:
            return Err(AccountRuleError("VERSION_CONFLICT", existing_exam.version))
        if (
            await lock_clinical_patient(db, context.account.id, payload.patient_id)
            is Empty
        ):
            return Err(AccountObjectNotFound())
        if payload.encounter_id is not None:
            if not await valid_encounter_for_record(
                db, context.account.id, payload.patient_id, payload.encounter_id
            ):
                return Err(AccountObjectNotFound())
            existing = await dao_pediatric_physical_exams.active_for_encounter(
                db, context.account.id, payload.encounter_id
            )
            if existing is not Empty:
                return Err(
                    AccountRuleError("INVALID_STATE_TRANSITION", existing.version)
                )

        now = await clinical_server_time(db)
        exam_data = payload.model_dump(exclude={"patient_id", "encounter_id"})
        if exam_data.get("captured_at_local") is None and occurred_at_local is not None:
            exam_data["captured_at_local"] = occurred_at_local
        row = PediatricPhysicalExam(
            id=entity_key,
            account_id=context.account.id,
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            **exam_data,
            record_status="valid",
            correction_reason=None,
            created_by_user_id=context.actor.user_id,
            updated_by_user_id=context.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        await dao_pediatric_physical_exams.add(db, row)
        event = "created"
    else:
        row = await dao_pediatric_physical_exams.get_by(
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

        if action == "InvalidatePediatricPhysicalExam":
            if not isinstance(payload, InvalidatePediatricPhysicalExamPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            row.record_status = "entered-in-error"
            row.correction_reason = payload.correction_reason
            event = "invalidated"
        elif action == "UpdatePediatricPhysicalExam":
            if not isinstance(payload, UpdatePediatricPhysicalExamPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            changes = payload.model_dump(exclude_unset=True)
            if (
                first_invalid_not_examined_system(
                    lambda system: changes.get(
                        f"{system}_status", getattr(row, f"{system}_status")
                    ),
                    lambda system: changes.get(
                        f"{system}_note", getattr(row, f"{system}_note")
                    ),
                )
                is not None
            ):
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))
            if all(getattr(row, name) == value for name, value in changes.items()):
                return Err(AccountRuleError("NO_CHANGES", row.version))
            for name, value in changes.items():
                setattr(row, name, value)
            event = "updated"
        else:
            return Err(AccountRuleError("UNSUPPORTED_OPERATION"))

        row.updated_by_user_id = context.actor.user_id
        row.date_updated = await clinical_server_time(db)
        row.version += 1
        await dao_pediatric_physical_exams.flush(db)

    await dao_pediatric_physical_exam_histories.add(
        db,
        PediatricPhysicalExamHistory(
            account_id=row.account_id,
            id=row.id,
            patient_id=row.patient_id,
            encounter_id=row.encounter_id,
            **{name: getattr(row, name) for name in _PHYSICAL_EXAM_DATA_FIELDS},
            record_status=row.record_status,
            correction_reason=row.correction_reason,
            version=row.version,
            action=event,
            actor_user_id=context.actor.user_id,
            operation_id=operation_id,
            changed_at=row.date_updated,
        ),
    )
    state = physical_exam_response(row)
    await project_pediatric_physical_exam(db, context.account.id, state)
    return Ok(
        AccountEffect(
            state,
            state.version,
            [
                AccountChange(
                    "pediatric_physical_exam",
                    str(row.id),
                    state,
                    state.version,
                    "clinical_encounters",
                )
            ],
            False,
        )
    )


async def read_pediatric_physical_exams(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: PediatricQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")
        if isinstance(scope, Err):
            return scope
        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())
        rows, total = await dao_pediatric_physical_exams.page(
            db, account_id, patient_id, query
        )
        response = clinical_page(rows, total, physical_exam_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadPediatricPhysicalExams",
            "pediatric_physical_exam",
            str(patient_id),
        )
    return Ok(response)


async def read_pediatric_physical_exam_history(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    exam_id: UUID,
    query: ClinicalHistoryQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")
        if isinstance(scope, Err):
            return scope
        row = await dao_pediatric_physical_exams.get_by(
            db,
            where={"account_id": account_id, "id": exam_id},
            execution_options={"populate_existing": True},
        )
        if row is Empty or row.patient_id != patient_id:
            return Err(AccountObjectNotFound())
        rows, total = await dao_pediatric_physical_exam_histories.get_multi(
            db,
            where={"account_id": account_id, "id": exam_id},
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("version", False)],
            after_version=query.after_version,
        )
        response = clinical_page(rows, total, physical_exam_history_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadPediatricPhysicalExamHistory",
            "pediatric_physical_exam",
            str(exam_id),
        )
    return Ok(response)


def adolescent_assessment_response(
    row: PediatricAdolescentAssessment,
) -> PediatricAdolescentAssessmentResponse:
    return PediatricAdolescentAssessmentResponse(
        assessment_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        **{name: getattr(row, name) for name in ADOLESCENT_ASSESSMENT_DATA_FIELDS},
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


def adolescent_assessment_history_response(
    row: PediatricAdolescentAssessmentHistory,
) -> PediatricAdolescentAssessmentHistoryResponse:
    return PediatricAdolescentAssessmentHistoryResponse(
        assessment_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        **{name: getattr(row, name) for name in ADOLESCENT_ASSESSMENT_DATA_FIELDS},
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        action=row.action,
        actor_user_id=row.actor_user_id,
        operation_id=row.operation_id,
        changed_at=row.changed_at,
        version=row.version,
    )


async def _validate_adolescent_chronology(
    db: AsyncSession,
    context: AccountContext,
    patient: object,
    *,
    thelarche: Decimal | None,
    pubarche: Decimal | None,
    menarche: Decimal | None,
    lmp_date: str | None,
) -> bool:
    if thelarche is not None and menarche is not None and menarche < thelarche:
        return False
    birth_date = getattr(patient, "birth_date", None)
    has_puberty_ages = any(v is not None for v in (thelarche, pubarche, menarche))
    if lmp_date is None and (birth_date is None or not has_puberty_ages):
        return True
    time_zone = (
        getattr(getattr(context, "account", None), "time_zone", None)
        or "America/Caracas"
    )
    today = await clinical_today(db, time_zone)
    if lmp_date is not None:
        parts = [int(p) for p in lmp_date.split("-")]
        today_t = (today.year, today.month, today.day)
        if tuple(parts) > today_t[: len(parts)]:
            return False
        if birth_date is not None:
            bd_t = (birth_date.year, birth_date.month, birth_date.day)
            if tuple(parts) < bd_t[: len(parts)]:
                return False
    if birth_date is not None and today >= birth_date:
        age_years_dec = Decimal((today - birth_date).days) / Decimal(
            "365.25"
        ) + Decimal("0.25")
        for val in (thelarche, pubarche, menarche):
            if val is not None and val > age_years_dec:
                return False
    return True


async def apply_pediatric_adolescent_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID,
    *,
    occurred_at_local: datetime | None = None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if context.clinical_permissions.encounters != "read_write":
        return Err(AccessDenied())

    if action == "RecordPediatricAdolescentAssessment":
        if not isinstance(payload, RecordPediatricAdolescentAssessmentPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        if payload.is_confidential and not context.owner:
            return Err(AccessDenied())
        if not has_adolescent_medicine_module(context):
            return Err(AccountRuleError("SPECIALTY_MODULE_DISABLED"))
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))
        existing = await dao_pediatric_adolescent.get_by(
            db,
            where={"account_id": context.account.id, "id": entity_key},
            execution_options={"populate_existing": True},
        )
        if existing is not Empty:
            if bool(getattr(existing, "is_confidential", False)) and not context.owner:
                return Err(AccessDenied())
            return Err(AccountRuleError("VERSION_CONFLICT", existing.version))
        patient_row = await lock_clinical_patient(
            db, context.account.id, payload.patient_id
        )
        if patient_row is Empty:
            return Err(AccountObjectNotFound())
        if not await _validate_adolescent_chronology(
            db,
            context,
            patient_row,
            thelarche=payload.thelarche_age_years,
            pubarche=payload.pubarche_age_years,
            menarche=payload.menarche_age_years,
            lmp_date=payload.last_menstrual_period_date,
        ):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        if payload.encounter_id is not None and not await valid_encounter_for_record(
            db,
            context.account.id,
            payload.patient_id,
            payload.encounter_id,
            include_confidential=bool(context.owner and payload.is_confidential),
        ):
            return Err(AccountObjectNotFound())

        now = await clinical_server_time(db)
        adol_data = {
            name: getattr(payload, name) for name in ADOLESCENT_ASSESSMENT_DATA_FIELDS
        }
        if adol_data.get("captured_at_local") is None and occurred_at_local is not None:
            adol_data["captured_at_local"] = occurred_at_local
        row = PediatricAdolescentAssessment(
            id=entity_key,
            account_id=context.account.id,
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            **adol_data,
            record_status="valid",
            correction_reason=None,
            created_by_user_id=context.actor.user_id,
            updated_by_user_id=context.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        await dao_pediatric_adolescent.add(db, row)
        was_confidential = False
        event = "created"
    else:
        row = await dao_pediatric_adolescent.get_by(
            db,
            where={"account_id": context.account.id, "id": entity_key},
            for_update=True,
            execution_options={"populate_existing": True},
        )
        if row is Empty:
            return Err(AccountObjectNotFound())
        was_confidential = bool(row.is_confidential)
        if was_confidential and not context.owner:
            return Err(AccessDenied())
        # AUD-33: assistants cannot mutate/invalidate even non-confidential adolescent assessments
        # when adolescent_medicine submodule is disabled.
        if not context.owner and not has_adolescent_medicine_module(context):
            return Err(AccountRuleError("SPECIALTY_MODULE_DISABLED", row.version))
        if (
            action == "UpdatePediatricAdolescentAssessment"
            and isinstance(payload, UpdatePediatricAdolescentAssessmentPayload)
            and payload.is_confidential is True
            and not context.owner
        ):
            return Err(AccessDenied())
        if row.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", row.version))
        if row.record_status != "valid":
            return Err(AccountRuleError("INVALID_STATE_TRANSITION", row.version))

        if action == "InvalidatePediatricAdolescentAssessment":
            if not isinstance(payload, InvalidatePediatricAdolescentAssessmentPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            row.record_status = "entered-in-error"
            row.correction_reason = payload.correction_reason
            event = "invalidated"
        elif action == "UpdatePediatricAdolescentAssessment":
            if not isinstance(payload, UpdatePediatricAdolescentAssessmentPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            changes = payload.model_dump(exclude_unset=True)
            if changes.get("is_confidential") is True and not was_confidential:
                if not context.owner:
                    return Err(AccessDenied())
                if not has_adolescent_medicine_module(context):
                    return Err(
                        AccountRuleError("SPECIALTY_MODULE_DISABLED", row.version)
                    )
            if (
                was_confidential
                and changes.get("is_confidential") is False
                and row.encounter_id is not None
                and not await encounter_for_record(
                    db,
                    context.account.id,
                    row.patient_id,
                    row.encounter_id,
                    include_confidential=False,
                )
            ):
                return Err(AccountRuleError("INVALID_STATE_TRANSITION", row.version))
            patient_row = await clinical_patient(db, context.account.id, row.patient_id)
            if not await _validate_adolescent_chronology(
                db,
                context,
                patient_row if patient_row is not Empty else None,
                thelarche=changes.get("thelarche_age_years", row.thelarche_age_years),
                pubarche=changes.get("pubarche_age_years", row.pubarche_age_years),
                menarche=changes.get("menarche_age_years", row.menarche_age_years),
                lmp_date=changes.get(
                    "last_menstrual_period_date", row.last_menstrual_period_date
                ),
            ):
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))
            if all(getattr(row, name) == value for name, value in changes.items()):
                return Err(AccountRuleError("NO_CHANGES", row.version))
            for name, value in changes.items():
                setattr(row, name, value)
            event = "updated"
        else:
            return Err(AccountRuleError("UNSUPPORTED_OPERATION"))

        row.updated_by_user_id = context.actor.user_id
        row.date_updated = await clinical_server_time(db)
        row.version += 1
        await dao_pediatric_adolescent.flush(db)

    await dao_pediatric_adolescent_histories.add(
        db,
        PediatricAdolescentAssessmentHistory(
            account_id=row.account_id,
            id=row.id,
            patient_id=row.patient_id,
            encounter_id=row.encounter_id,
            **{name: getattr(row, name) for name in ADOLESCENT_ASSESSMENT_DATA_FIELDS},
            record_status=row.record_status,
            correction_reason=row.correction_reason,
            version=row.version,
            action=event,
            actor_user_id=context.actor.user_id,
            operation_id=operation_id,
            changed_at=row.date_updated,
        ),
    )
    state = adolescent_assessment_response(row)
    await project_pediatric_adolescent_assessment(db, context.account.id, state)
    effect_changes: list[AccountChange] = []
    if event == "updated" and not was_confidential and state.is_confidential:
        effect_changes.append(
            AccountChange(
                "pediatric_adolescent_assessment",
                str(row.id),
                None,
                state.version,
                "clinical_encounters",
                change_kind="remove",
            )
        )
    effect_changes.append(
        AccountChange(
            "pediatric_adolescent_assessment",
            str(row.id),
            state,
            state.version,
            "owner" if state.is_confidential else "clinical_encounters",
        )
    )
    return Ok(AccountEffect(state, state.version, effect_changes, False))


async def read_pediatric_adolescent(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: PediatricQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")
        if isinstance(scope, Err):
            return scope
        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())
        rows, total = await dao_pediatric_adolescent.page(
            db,
            account_id,
            patient_id,
            query,
            include_confidential=scope.value.owner,
        )
        response = clinical_page(rows, total, adolescent_assessment_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadPediatricAdolescentAssessments",
            "pediatric_adolescent_assessment",
            str(patient_id),
        )
    return Ok(response)


async def read_pediatric_adolescent_history(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    assessment_id: UUID,
    query: ClinicalHistoryQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")
        if isinstance(scope, Err):
            return scope
        row = await dao_pediatric_adolescent.get_by(
            db,
            where={"account_id": account_id, "id": assessment_id},
            execution_options={"populate_existing": True},
        )
        if row is Empty or row.patient_id != patient_id:
            return Err(AccountObjectNotFound())
        if row.is_confidential and not scope.value.owner:
            return Err(AccessDenied())
        history_where: dict[str, object] = {
            "account_id": account_id,
            "id": assessment_id,
        }
        if not scope.value.owner:
            history_where["is_confidential"] = False

        rows, total = await dao_pediatric_adolescent_histories.get_multi(
            db,
            where=history_where,
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("version", False)],
            after_version=query.after_version,
        )
        response = clinical_page(rows, total, adolescent_assessment_history_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadPediatricAdolescentAssessmentHistory",
            "pediatric_adolescent_assessment",
            str(assessment_id),
        )
    return Ok(response)


async def is_adolescent_assessment_confidential(
    db: AsyncSession, account_id: UUID, assessment_id: UUID
) -> bool:
    row = await dao_pediatric_adolescent.get_by(
        db,
        where={"account_id": account_id, "id": assessment_id},
        execution_options={"populate_existing": True},
    )
    return row is not Empty and bool(row.is_confidential)
