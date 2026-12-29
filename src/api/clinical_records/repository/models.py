from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Boolean, Integer, Numeric, SmallInteger, Text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from src.core.db.model import Base, Date


class PatientClinicalProfile(Date, Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID] = mapped_column(primary_key=True)
    sex_at_birth: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(Text, server_default="unknown")
    gestational_age_weeks: Mapped[int | None] = mapped_column(SmallInteger)
    gestational_age_days: Mapped[int | None] = mapped_column(SmallInteger)
    birth_weight_g: Mapped[int | None] = mapped_column(Integer)
    delivery_mode: Mapped[str | None] = mapped_column(Text)
    apgar_1min: Mapped[int | None] = mapped_column(SmallInteger)
    apgar_5min: Mapped[int | None] = mapped_column(SmallInteger)
    birth_length_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    birth_head_circumference_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    blood_type_rh: Mapped[str | None] = mapped_column(Text)
    prenatal_visits_count: Mapped[int | None] = mapped_column(SmallInteger)
    prenatal_complications_note: Mapped[str | None] = mapped_column(Text)
    perinatal_complications_note: Mapped[str | None] = mapped_column(Text)
    nicu_stay_days: Mapped[int | None] = mapped_column(SmallInteger)
    neonatal_jaundice: Mapped[bool | None] = mapped_column(Boolean)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class PatientNote(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    body: Mapped[str] = mapped_column(Text)
    captured_at_local: Mapped[datetime | None]
    is_adolescent_confidential: Mapped[bool] = mapped_column(
        Boolean, server_default="false"
    )
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class PatientNoteHistory(Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    body: Mapped[str] = mapped_column(Text)
    captured_at_local: Mapped[datetime | None]
    is_adolescent_confidential: Mapped[bool] = mapped_column(Boolean)
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class PatientMeasurement(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    kind: Mapped[str] = mapped_column(Text)
    measured_at: Mapped[datetime]
    captured_at_local: Mapped[datetime | None]
    method: Mapped[str | None] = mapped_column(Text)
    body_site: Mapped[str | None] = mapped_column(Text)
    value: Mapped[Decimal | None] = mapped_column(Numeric)
    systolic_value: Mapped[Decimal | None] = mapped_column(Numeric)
    diastolic_value: Mapped[Decimal | None] = mapped_column(Numeric)
    unit: Mapped[str] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class PatientMeasurementHistory(Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    kind: Mapped[str] = mapped_column(Text)
    measured_at: Mapped[datetime]
    captured_at_local: Mapped[datetime | None]
    method: Mapped[str | None] = mapped_column(Text)
    body_site: Mapped[str | None] = mapped_column(Text)
    value: Mapped[Decimal | None] = mapped_column(Numeric)
    systolic_value: Mapped[Decimal | None] = mapped_column(Numeric)
    diastolic_value: Mapped[Decimal | None] = mapped_column(Numeric)
    unit: Mapped[str] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class PatientImmunization(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    vaccine_name: Mapped[str] = mapped_column(Text)
    occurrence_date: Mapped[str] = mapped_column(Text)
    record_kind: Mapped[str] = mapped_column(Text, server_default="unknown")
    source_type: Mapped[str] = mapped_column(Text, server_default="unknown")
    captured_at_local: Mapped[datetime | None]
    product_name: Mapped[str | None] = mapped_column(Text)
    dose_description: Mapped[str | None] = mapped_column(Text)
    lot_number: Mapped[str | None] = mapped_column(Text)
    route: Mapped[str | None] = mapped_column(Text)
    body_site: Mapped[str | None] = mapped_column(Text)
    location_text: Mapped[str | None] = mapped_column(Text)
    administrator_name: Mapped[str | None] = mapped_column(Text)
    cvx_code: Mapped[str | None] = mapped_column(Text)
    manufacturer: Mapped[str | None] = mapped_column(Text)
    expiration_date: Mapped[date | None]
    funding_source: Mapped[str] = mapped_column(Text, server_default="unknown")
    adverse_event_note: Mapped[str | None] = mapped_column(Text)
    contraindication_note: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class PatientImmunizationHistory(Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    vaccine_name: Mapped[str] = mapped_column(Text)
    occurrence_date: Mapped[str] = mapped_column(Text)
    record_kind: Mapped[str] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(Text)
    captured_at_local: Mapped[datetime | None]
    product_name: Mapped[str | None] = mapped_column(Text)
    dose_description: Mapped[str | None] = mapped_column(Text)
    lot_number: Mapped[str | None] = mapped_column(Text)
    route: Mapped[str | None] = mapped_column(Text)
    body_site: Mapped[str | None] = mapped_column(Text)
    location_text: Mapped[str | None] = mapped_column(Text)
    administrator_name: Mapped[str | None] = mapped_column(Text)
    cvx_code: Mapped[str | None] = mapped_column(Text)
    manufacturer: Mapped[str | None] = mapped_column(Text)
    expiration_date: Mapped[date | None]
    funding_source: Mapped[str] = mapped_column(Text, server_default="unknown")
    adverse_event_note: Mapped[str | None] = mapped_column(Text)
    contraindication_note: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class PatientAntecedent(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    category: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    related_person_description: Mapped[str | None] = mapped_column(Text)
    occurrence_date: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(Text, server_default="unknown")
    captured_at_local: Mapped[datetime | None]
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class PatientAntecedentHistory(Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    category: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    related_person_description: Mapped[str | None] = mapped_column(Text)
    occurrence_date: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(Text)
    captured_at_local: Mapped[datetime | None]
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class PatientClinicalTimeline(Base):
    __tablename__: str = "patient_clinical_timeline"

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID] = mapped_column(primary_key=True)
    entry_type: Mapped[str] = mapped_column(Text, primary_key=True)
    entry_id: Mapped[UUID] = mapped_column(primary_key=True)
    source_section: Mapped[str] = mapped_column(Text)
    occurred_at: Mapped[datetime | None]
    occurrence_date: Mapped[str | None] = mapped_column(Text)
    date_precision: Mapped[str] = mapped_column(Text)
    sort_key: Mapped[str] = mapped_column(Text)
    accepted_at: Mapped[datetime]
    entity_version: Mapped[int]
    record_status: Mapped[str] = mapped_column(Text)
    is_confidential: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )


class PatientClinicalProfileHistory(Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    sex_at_birth: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(Text)
    gestational_age_weeks: Mapped[int | None] = mapped_column(SmallInteger)
    gestational_age_days: Mapped[int | None] = mapped_column(SmallInteger)
    birth_weight_g: Mapped[int | None] = mapped_column(Integer)
    delivery_mode: Mapped[str | None] = mapped_column(Text)
    apgar_1min: Mapped[int | None] = mapped_column(SmallInteger)
    apgar_5min: Mapped[int | None] = mapped_column(SmallInteger)
    birth_length_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    birth_head_circumference_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    blood_type_rh: Mapped[str | None] = mapped_column(Text)
    prenatal_visits_count: Mapped[int | None] = mapped_column(SmallInteger)
    prenatal_complications_note: Mapped[str | None] = mapped_column(Text)
    perinatal_complications_note: Mapped[str | None] = mapped_column(Text)
    nicu_stay_days: Mapped[int | None] = mapped_column(SmallInteger)
    neonatal_jaundice: Mapped[bool | None] = mapped_column(Boolean)
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class PediatricDevelopmentAssessment(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    assessed_at: Mapped[datetime]
    age_months_at_assessment: Mapped[int] = mapped_column(SmallInteger)
    gross_motor_status: Mapped[str] = mapped_column(Text)
    fine_motor_status: Mapped[str] = mapped_column(Text)
    language_hearing_status: Mapped[str] = mapped_column(Text)
    social_adaptive_status: Mapped[str] = mapped_column(Text)
    regression_detected: Mapped[bool] = mapped_column(Boolean, server_default="false")
    regression_notes: Mapped[str | None] = mapped_column(Text)
    summary_notes: Mapped[str | None] = mapped_column(Text)
    milestones_achieved_codes: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default="{}"
    )
    milestones_pending_codes: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default="{}"
    )
    executive_function_notes: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class PediatricDevelopmentAssessmentHistory(Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    assessed_at: Mapped[datetime]
    age_months_at_assessment: Mapped[int] = mapped_column(SmallInteger)
    gross_motor_status: Mapped[str] = mapped_column(Text)
    fine_motor_status: Mapped[str] = mapped_column(Text)
    language_hearing_status: Mapped[str] = mapped_column(Text)
    social_adaptive_status: Mapped[str] = mapped_column(Text)
    regression_detected: Mapped[bool] = mapped_column(Boolean)
    regression_notes: Mapped[str | None] = mapped_column(Text)
    summary_notes: Mapped[str | None] = mapped_column(Text)
    milestones_achieved_codes: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list
    )
    milestones_pending_codes: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list
    )
    executive_function_notes: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class PediatricScreening(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    instrument_code: Mapped[str] = mapped_column(Text)
    screened_at: Mapped[datetime]
    raw_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    risk_band: Mapped[str] = mapped_column(Text)
    self_harm_ideation_positive: Mapped[bool | None] = mapped_column(Boolean)
    asq3_communication_score: Mapped[int | None] = mapped_column(SmallInteger)
    asq3_gross_motor_score: Mapped[int | None] = mapped_column(SmallInteger)
    asq3_fine_motor_score: Mapped[int | None] = mapped_column(SmallInteger)
    asq3_problem_solving_score: Mapped[int | None] = mapped_column(SmallInteger)
    asq3_personal_social_score: Mapped[int | None] = mapped_column(SmallInteger)
    domain_summary: Mapped[str | None] = mapped_column(Text)
    follow_up_note: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class PediatricScreeningHistory(Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    instrument_code: Mapped[str] = mapped_column(Text)
    screened_at: Mapped[datetime]
    raw_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    risk_band: Mapped[str] = mapped_column(Text)
    self_harm_ideation_positive: Mapped[bool | None] = mapped_column(Boolean)
    asq3_communication_score: Mapped[int | None] = mapped_column(SmallInteger)
    asq3_gross_motor_score: Mapped[int | None] = mapped_column(SmallInteger)
    asq3_fine_motor_score: Mapped[int | None] = mapped_column(SmallInteger)
    asq3_problem_solving_score: Mapped[int | None] = mapped_column(SmallInteger)
    asq3_personal_social_score: Mapped[int | None] = mapped_column(SmallInteger)
    domain_summary: Mapped[str | None] = mapped_column(Text)
    follow_up_note: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class PediatricPhysicalExam(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    examined_at: Mapped[datetime]
    captured_at_local: Mapped[datetime | None]
    age_stage: Mapped[str | None] = mapped_column(Text)
    general_appearance_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    general_appearance_note: Mapped[str | None] = mapped_column(Text)
    skin_status: Mapped[str] = mapped_column(Text, server_default="not_examined")
    skin_note: Mapped[str | None] = mapped_column(Text)
    head_ent_status: Mapped[str] = mapped_column(Text, server_default="not_examined")
    head_ent_note: Mapped[str | None] = mapped_column(Text)
    cardiopulmonary_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    cardiopulmonary_note: Mapped[str | None] = mapped_column(Text)
    abdomen_status: Mapped[str] = mapped_column(Text, server_default="not_examined")
    abdomen_note: Mapped[str | None] = mapped_column(Text)
    genitourinary_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    genitourinary_note: Mapped[str | None] = mapped_column(Text)
    musculoskeletal_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    musculoskeletal_note: Mapped[str | None] = mapped_column(Text)
    neurological_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    neurological_note: Mapped[str | None] = mapped_column(Text)
    anterior_fontanelle_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    ortolani_barlow_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    meningeal_signs_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    reflex_rooting_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    reflex_sucking_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    reflex_moro_status: Mapped[str] = mapped_column(Text, server_default="not_examined")
    reflex_palmar_grasp_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    summary_notes: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class PediatricPhysicalExamHistory(Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    examined_at: Mapped[datetime]
    captured_at_local: Mapped[datetime | None]
    age_stage: Mapped[str | None] = mapped_column(Text)
    general_appearance_status: Mapped[str] = mapped_column(Text)
    general_appearance_note: Mapped[str | None] = mapped_column(Text)
    skin_status: Mapped[str] = mapped_column(Text)
    skin_note: Mapped[str | None] = mapped_column(Text)
    head_ent_status: Mapped[str] = mapped_column(Text)
    head_ent_note: Mapped[str | None] = mapped_column(Text)
    cardiopulmonary_status: Mapped[str] = mapped_column(Text)
    cardiopulmonary_note: Mapped[str | None] = mapped_column(Text)
    abdomen_status: Mapped[str] = mapped_column(Text)
    abdomen_note: Mapped[str | None] = mapped_column(Text)
    genitourinary_status: Mapped[str] = mapped_column(Text)
    genitourinary_note: Mapped[str | None] = mapped_column(Text)
    musculoskeletal_status: Mapped[str] = mapped_column(Text)
    musculoskeletal_note: Mapped[str | None] = mapped_column(Text)
    neurological_status: Mapped[str] = mapped_column(Text)
    neurological_note: Mapped[str | None] = mapped_column(Text)
    anterior_fontanelle_status: Mapped[str] = mapped_column(Text)
    ortolani_barlow_status: Mapped[str] = mapped_column(Text)
    meningeal_signs_status: Mapped[str] = mapped_column(Text)
    reflex_rooting_status: Mapped[str] = mapped_column(Text)
    reflex_sucking_status: Mapped[str] = mapped_column(Text)
    reflex_moro_status: Mapped[str] = mapped_column(Text)
    reflex_palmar_grasp_status: Mapped[str] = mapped_column(Text)
    summary_notes: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class PediatricAdolescentAssessment(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    assessed_at: Mapped[datetime]
    captured_at_local: Mapped[datetime | None]
    is_confidential: Mapped[bool] = mapped_column(Boolean, server_default="true")
    tanner_breast_genital: Mapped[int | None] = mapped_column(SmallInteger)
    tanner_pubic_hair: Mapped[int | None] = mapped_column(SmallInteger)
    tanner_testicular_volume_ml: Mapped[int | None] = mapped_column(SmallInteger)
    thelarche_age_years: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    pubarche_age_years: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    menarche_age_years: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    last_menstrual_period_date: Mapped[str | None] = mapped_column(Text)
    menstrual_cycle_notes: Mapped[str | None] = mapped_column(Text)
    headsss_home: Mapped[str | None] = mapped_column(Text)
    headsss_education: Mapped[str | None] = mapped_column(Text)
    headsss_activities: Mapped[str | None] = mapped_column(Text)
    headsss_drugs: Mapped[str | None] = mapped_column(Text)
    headsss_sexuality: Mapped[str | None] = mapped_column(Text)
    headsss_suicide_mood: Mapped[str | None] = mapped_column(Text)
    headsss_safety: Mapped[str | None] = mapped_column(Text)
    summary_notes: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class PediatricAdolescentAssessmentHistory(Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    assessed_at: Mapped[datetime]
    captured_at_local: Mapped[datetime | None]
    is_confidential: Mapped[bool] = mapped_column(Boolean)
    tanner_breast_genital: Mapped[int | None] = mapped_column(SmallInteger)
    tanner_pubic_hair: Mapped[int | None] = mapped_column(SmallInteger)
    tanner_testicular_volume_ml: Mapped[int | None] = mapped_column(SmallInteger)
    thelarche_age_years: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    pubarche_age_years: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    menarche_age_years: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    last_menstrual_period_date: Mapped[str | None] = mapped_column(Text)
    menstrual_cycle_notes: Mapped[str | None] = mapped_column(Text)
    headsss_home: Mapped[str | None] = mapped_column(Text)
    headsss_education: Mapped[str | None] = mapped_column(Text)
    headsss_activities: Mapped[str | None] = mapped_column(Text)
    headsss_drugs: Mapped[str | None] = mapped_column(Text)
    headsss_sexuality: Mapped[str | None] = mapped_column(Text)
    headsss_suicide_mood: Mapped[str | None] = mapped_column(Text)
    headsss_safety: Mapped[str | None] = mapped_column(Text)
    summary_notes: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class GeneralPhysicalExam(Date, Base):
    __tablename__: str = "general_physical_exams"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    examined_at: Mapped[datetime]
    captured_at_local: Mapped[datetime | None]
    general_appearance_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    general_appearance_note: Mapped[str | None] = mapped_column(Text)
    head_ent_status: Mapped[str] = mapped_column(Text, server_default="not_examined")
    head_ent_note: Mapped[str | None] = mapped_column(Text)
    neck_thyroid_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    neck_thyroid_note: Mapped[str | None] = mapped_column(Text)
    cardiopulmonary_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    cardiopulmonary_note: Mapped[str | None] = mapped_column(Text)
    abdomen_status: Mapped[str] = mapped_column(Text, server_default="not_examined")
    abdomen_note: Mapped[str | None] = mapped_column(Text)
    genitourinary_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    genitourinary_note: Mapped[str | None] = mapped_column(Text)
    musculoskeletal_extremities_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    musculoskeletal_extremities_note: Mapped[str | None] = mapped_column(Text)
    neurological_skin_status: Mapped[str] = mapped_column(
        Text, server_default="not_examined"
    )
    neurological_skin_note: Mapped[str | None] = mapped_column(Text)
    summary_notes: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class GeneralPhysicalExamHistory(Base):
    __tablename__: str = "general_physical_exam_histories"

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    examined_at: Mapped[datetime]
    captured_at_local: Mapped[datetime | None]
    general_appearance_status: Mapped[str] = mapped_column(Text)
    general_appearance_note: Mapped[str | None] = mapped_column(Text)
    head_ent_status: Mapped[str] = mapped_column(Text)
    head_ent_note: Mapped[str | None] = mapped_column(Text)
    neck_thyroid_status: Mapped[str] = mapped_column(Text)
    neck_thyroid_note: Mapped[str | None] = mapped_column(Text)
    cardiopulmonary_status: Mapped[str] = mapped_column(Text)
    cardiopulmonary_note: Mapped[str | None] = mapped_column(Text)
    abdomen_status: Mapped[str] = mapped_column(Text)
    abdomen_note: Mapped[str | None] = mapped_column(Text)
    genitourinary_status: Mapped[str] = mapped_column(Text)
    genitourinary_note: Mapped[str | None] = mapped_column(Text)
    musculoskeletal_extremities_status: Mapped[str] = mapped_column(Text)
    musculoskeletal_extremities_note: Mapped[str | None] = mapped_column(Text)
    neurological_skin_status: Mapped[str] = mapped_column(Text)
    neurological_skin_note: Mapped[str | None] = mapped_column(Text)
    summary_notes: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]
