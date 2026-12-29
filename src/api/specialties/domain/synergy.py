import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import UUID7, AwareDatetime, ConfigDict, Field

from src.api.accounts.domain.accounts import SpecialtyModule
from src.api.clinical_records.domain.immunization_rules import (
    ImmunizationRecordInput,
    ScheduleProfile,
    evaluate_immunization_schedule,
)
from src.core.schema import BaseModel

FollowUpSourceKind = Literal[
    "pediatric_control",
    "immunization_next_dose",
    "dental_lab_order",
    "dental_provisional",
    "fluoride_varnish",
]
FollowUpUrgency = Literal["overdue", "upcoming", "routine"]
NeutralBookingLabel = Literal[
    "Control pediátrico sugerido",
    "Refuerzo de vacunación",
    "Prueba o cementado dental",
    "Control de provisional dental",
    "Control preventivo odontopediátrico",
]

_URGENCY_RANK: dict[FollowUpUrgency, int] = {
    "overdue": 0,
    "upcoming": 1,
    "routine": 2,
}


@dataclass(frozen=True)
class LabOrderFollowUpInput:
    order_id: UUID
    promised_date: str | None
    order_status: str
    clinical_stage: str


@dataclass(frozen=True)
class ProvisionalPlanFollowUpInput:
    plan_id: UUID
    provisional_due_date: str | None
    title: str


@dataclass(frozen=True)
class PreventiveFollowUpInput:
    record_id: UUID
    fluoride_next_due_date: str | None
    caries_risk_level: str


class ClinicalFollowUpSuggestion(BaseModel):
    suggestion_key: str
    source_kind: FollowUpSourceKind
    source_entity_id: UUID7 | None = None
    suggested_date: date
    urgency: FollowUpUrgency
    neutral_booking_label: NeutralBookingLabel
    suggested_duration_minutes: int | None = Field(default=None, ge=5, le=240)
    clinical_rationale: str

    model_config = ConfigDict(extra="forbid", validate_default=True)


class ClinicalFollowUpSuggestionsResponse(BaseModel):
    patient_id: UUID7
    evaluated_at: AwareDatetime
    missing_read_sections: list[str] = Field(default_factory=list)
    suggestions: list[ClinicalFollowUpSuggestion] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid", validate_default=True)


def _parse_clinical_date(value: str | None) -> date | None:
    if not value:
        return None
    parts = value.strip().split("-")
    try:
        if len(parts) == 3:
            return date(int(parts[0]), int(parts[1]), int(parts[2]))
        if len(parts) == 2:
            year, month = int(parts[0]), int(parts[1])
            return date(year, month, calendar.monthrange(year, month)[1])
        if len(parts) == 1 and len(parts[0]) == 4:
            return date(int(parts[0]), 12, 31)
    except ValueError:
        return None
    return None


def _completed_years(birth_date: date | None, reference_date: date) -> int | None:
    if birth_date is None or birth_date > reference_date:
        return None
    years = reference_date.year - birth_date.year
    if (reference_date.month, reference_date.day) < (birth_date.month, birth_date.day):
        years -= 1
    return years


def _urgency_for(
    suggested: date, today: date, *, upcoming_days: int
) -> FollowUpUrgency:
    if suggested < today:
        return "overdue"
    if suggested <= today + timedelta(days=upcoming_days):
        return "upcoming"
    return "routine"


def evaluate_clinical_follow_up_suggestions(
    *,
    patient_id: UUID7,
    evaluated_at: datetime,
    today: date,
    birth_date: date | None,
    enabled_specialty_modules: list[SpecialtyModule],
    missing_read_sections: list[str],
    last_encounter_date: date | None = None,
    immunization_records: list[ImmunizationRecordInput] | None = None,
    lab_orders: list[LabOrderFollowUpInput] | None = None,
    provisional_plans: list[ProvisionalPlanFollowUpInput] | None = None,
    preventive_records: list[PreventiveFollowUpInput] | None = None,
    schedule_profile: ScheduleProfile = "cdc_cdsi",
) -> ClinicalFollowUpSuggestionsResponse:
    """Compute non-invasive read-only Clinic -> Agenda follow-up suggestions."""
    suggestions: list[ClinicalFollowUpSuggestion] = []
    age_years = _completed_years(birth_date, today)

    # 1. Pediatric well-child / preventive control
    if (
        "encounters" not in missing_read_sections
        and age_years is not None
        and age_years < 18
        and (
            "pediatrics" in enabled_specialty_modules
            or "pediatric_dentistry" in enabled_specialty_modules
        )
    ):
        if age_years < 1:
            interval = 60
        elif age_years <= 2:
            interval = 90
        elif age_years <= 5:
            interval = 180
        else:
            interval = 365
        suggested = (
            last_encounter_date + timedelta(days=interval)
            if last_encounter_date is not None
            else today
        )
        suggestions.append(
            ClinicalFollowUpSuggestion(
                suggestion_key="pediatric_control",
                source_kind="pediatric_control",
                source_entity_id=None,
                suggested_date=suggested,
                urgency=_urgency_for(suggested, today, upcoming_days=30),
                neutral_booking_label="Control pediátrico sugerido",
                suggested_duration_minutes=30,
                clinical_rationale=f"Control periódico sugerido cada {interval} días según edad ({age_years} años).",
            )
        )

    # 2. Next immunization doses (CDC CDSi pure evaluator — pediatric patients/modules only)
    if (
        "immunizations" not in missing_read_sections
        and birth_date is not None
        and age_years is not None
        and age_years < 18
        and (
            "pediatrics" in enabled_specialty_modules
            or "pediatric_dentistry" in enabled_specialty_modules
        )
        and immunization_records is not None
    ):
        eval_result = evaluate_immunization_schedule(
            patient_id=str(patient_id),
            birth_date=birth_date,
            evaluated_on=today,
            records=immunization_records,
            schedule_profile=schedule_profile,
        )
        for series in eval_result.series:
            if series.status in ("due_now", "catch_up_due"):
                suggestions.append(
                    ClinicalFollowUpSuggestion(
                        suggestion_key=f"immunization:{series.antigen}",
                        source_kind="immunization_next_dose",
                        source_entity_id=None,
                        suggested_date=today,
                        urgency="overdue"
                        if series.status == "catch_up_due"
                        else "upcoming",
                        neutral_booking_label="Refuerzo de vacunación",
                        suggested_duration_minutes=20,
                        clinical_rationale=f"{series.label}: {series.note}",
                    )
                )

    # 3. Dental lab orders with promised date
    if "specialty_templates" not in missing_read_sections and lab_orders:
        for order in lab_orders:
            if order.order_status not in (
                "ordered",
                "sent_to_lab",
                "received_from_lab",
            ):
                continue
            promised = _parse_clinical_date(order.promised_date)
            if promised is None:
                continue
            suggestions.append(
                ClinicalFollowUpSuggestion(
                    suggestion_key=f"dental_lab:{order.order_id}",
                    source_kind="dental_lab_order",
                    source_entity_id=order.order_id,
                    suggested_date=promised,
                    urgency=_urgency_for(promised, today, upcoming_days=14),
                    neutral_booking_label="Prueba o cementado dental",
                    suggested_duration_minutes=45,
                    clinical_rationale=f"Orden de laboratorio dental ({order.clinical_stage}) con fecha prometida {order.promised_date}.",
                )
            )

    # 4. Dental provisional care plans
    if "care_plans" not in missing_read_sections and provisional_plans:
        for plan in provisional_plans:
            due = _parse_clinical_date(plan.provisional_due_date)
            if due is None:
                continue
            suggestions.append(
                ClinicalFollowUpSuggestion(
                    suggestion_key=f"dental_provisional:{plan.plan_id}",
                    source_kind="dental_provisional",
                    source_entity_id=plan.plan_id,
                    suggested_date=due,
                    urgency=_urgency_for(due, today, upcoming_days=14),
                    neutral_booking_label="Control de provisional dental",
                    suggested_duration_minutes=30,
                    clinical_rationale=f"Seguimiento de tratamiento provisional ({plan.title}) previsto para {plan.provisional_due_date}.",
                )
            )

    # 5. Pediatric dental fluoride varnish reinforcement (latest valid preventive record only)
    if "specialty_templates" not in missing_read_sections and preventive_records:
        latest_record = preventive_records[0]
        due = _parse_clinical_date(latest_record.fluoride_next_due_date)
        if due is not None:
            suggestions.append(
                ClinicalFollowUpSuggestion(
                    suggestion_key=f"fluoride_varnish:{latest_record.record_id}",
                    source_kind="fluoride_varnish",
                    source_entity_id=latest_record.record_id,
                    suggested_date=due,
                    urgency=_urgency_for(due, today, upcoming_days=30),
                    neutral_booking_label="Control preventivo odontopediátrico",
                    suggested_duration_minutes=30,
                    clinical_rationale=f"Refuerzo preventivo de flúor (riesgo {latest_record.caries_risk_level}) previsto para {latest_record.fluoride_next_due_date}.",
                )
            )

    suggestions.sort(
        key=lambda item: (
            _URGENCY_RANK[item.urgency],
            item.suggested_date,
            item.suggestion_key,
        )
    )

    return ClinicalFollowUpSuggestionsResponse(
        patient_id=patient_id,
        evaluated_at=evaluated_at,
        missing_read_sections=list(missing_read_sections),
        suggestions=suggestions,
    )
