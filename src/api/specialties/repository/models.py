from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Numeric, SmallInteger, Text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from src.core.db.model import Base, Date


class SpecialtyTemplate(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    name: Mapped[str] = mapped_column(Text)
    specialty: Mapped[str] = mapped_column(Text, server_default="dentistry")
    template_status: Mapped[str] = mapped_column(Text, server_default="active")
    change_note: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class SpecialtyTemplateHistory(Date, Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    specialty: Mapped[str] = mapped_column(Text)
    template_status: Mapped[str] = mapped_column(Text)
    change_note: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class SpecialtyTemplateFieldRow(Base):
    __tablename__: str = "specialty_template_fields"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    template_id: Mapped[UUID]
    template_version: Mapped[int]
    field_key: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text)
    field_kind: Mapped[str] = mapped_column(Text)
    required: Mapped[bool]
    options: Mapped[str | None] = mapped_column(Text)
    display_order: Mapped[int]


class SpecialtyRecord(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    template_id: Mapped[UUID]
    template_version: Mapped[int]
    recorded_at: Mapped[datetime]
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class SpecialtyRecordHistory(Date, Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    template_id: Mapped[UUID]
    template_version: Mapped[int]
    recorded_at: Mapped[datetime]
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class SpecialtyRecordValueRow(Base):
    __tablename__: str = "specialty_record_values"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    record_id: Mapped[UUID]
    record_version: Mapped[int]
    field_key: Mapped[str] = mapped_column(Text)
    value_text: Mapped[str | None] = mapped_column(Text)
    value_number: Mapped[Decimal | None] = mapped_column(Numeric)
    value_boolean: Mapped[bool | None]
    value_date: Mapped[str | None] = mapped_column(Text)


class DentalFinding(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    layer: Mapped[str] = mapped_column(Text, server_default="active_finding")
    tooth_fdi: Mapped[int]
    surface: Mapped[str | None] = mapped_column(Text)
    finding_kind: Mapped[str] = mapped_column(Text)
    finding_status: Mapped[str] = mapped_column(Text, server_default="active")
    note: Mapped[str | None] = mapped_column(Text)
    recorded_date: Mapped[str | None] = mapped_column(Text)
    captured_at_local: Mapped[datetime | None]
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class DentalFindingHistory(Date, Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    layer: Mapped[str] = mapped_column(Text)
    tooth_fdi: Mapped[int]
    surface: Mapped[str | None] = mapped_column(Text)
    finding_kind: Mapped[str] = mapped_column(Text)
    finding_status: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    recorded_date: Mapped[str | None] = mapped_column(Text)
    captured_at_local: Mapped[datetime | None]
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class DentalTreatment(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    finding_id: Mapped[UUID]
    treatment_kind: Mapped[str] = mapped_column(Text)
    treatment_status: Mapped[str] = mapped_column(Text, server_default="planned")
    note: Mapped[str | None] = mapped_column(Text)
    performed_date: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class DentalTreatmentHistory(Date, Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    finding_id: Mapped[UUID]
    treatment_kind: Mapped[str] = mapped_column(Text)
    treatment_status: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    performed_date: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class DentalPeriodontalChart(Date, Base):
    __tablename__: str = "dental_periodontal_charts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    charted_at: Mapped[datetime]
    notes: Mapped[str | None] = mapped_column(Text)
    captured_at_local: Mapped[datetime | None]
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class DentalPeriodontalChartHistory(Date, Base):
    __tablename__: str = "dental_periodontal_chart_histories"

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    charted_at: Mapped[datetime]
    notes: Mapped[str | None] = mapped_column(Text)
    captured_at_local: Mapped[datetime | None]
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class DentalPeriodontalTooth(Base):
    __tablename__: str = "dental_periodontal_teeth"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    chart_id: Mapped[UUID]
    chart_version: Mapped[int]
    tooth_fdi: Mapped[int] = mapped_column(SmallInteger)
    is_missing: Mapped[bool] = mapped_column(server_default="false")
    is_implant: Mapped[bool] = mapped_column(server_default="false")
    mobility_grade: Mapped[int | None] = mapped_column(SmallInteger)
    furcation_grade: Mapped[int | None] = mapped_column(SmallInteger)
    note: Mapped[str | None] = mapped_column(Text)


class DentalPeriodontalSite(Base):
    __tablename__: str = "dental_periodontal_sites"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    tooth_record_id: Mapped[UUID]
    site_code: Mapped[str] = mapped_column(Text)
    probing_depth_mm: Mapped[int] = mapped_column(SmallInteger)
    gingival_margin_mm: Mapped[int] = mapped_column(SmallInteger)
    bleeding_on_probing: Mapped[bool] = mapped_column(server_default="false")
    suppuration: Mapped[bool] = mapped_column(server_default="false")
    plaque: Mapped[bool] = mapped_column(server_default="false")


class DentalSessionNote(Date, Base):
    __tablename__: str = "dental_session_notes"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    care_plan_id: Mapped[UUID | None]
    session_at: Mapped[datetime]
    branch: Mapped[str] = mapped_column(Text)
    teeth_fdi: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    surfaces: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    anesthesia_technique: Mapped[str | None] = mapped_column(Text)
    anesthetic_drug: Mapped[str | None] = mapped_column(Text)
    vasoconstrictor: Mapped[str | None] = mapped_column(Text)
    anesthesia_carpules: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    isolation_kind: Mapped[str | None] = mapped_column(Text)
    adhesive_system: Mapped[str | None] = mapped_column(Text)
    resin_brand: Mapped[str | None] = mapped_column(Text)
    resin_shade: Mapped[str | None] = mapped_column(Text)
    canal_count: Mapped[int | None] = mapped_column(SmallInteger)
    working_length_mm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    reference_point: Mapped[str | None] = mapped_column(Text)
    master_apical_file: Mapped[str | None] = mapped_column(Text)
    irrigant: Mapped[str | None] = mapped_column(Text)
    obturation_or_medication: Mapped[str | None] = mapped_column(Text)
    extraction_complexity: Mapped[str | None] = mapped_column(Text)
    suture_material: Mapped[str | None] = mapped_column(Text)
    suture_removal_due_date: Mapped[str | None] = mapped_column(Text)
    implant_brand: Mapped[str | None] = mapped_column(Text)
    implant_diameter_mm: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    implant_length_mm: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    insertion_torque_ncm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    shade_guide: Mapped[str | None] = mapped_column(Text)
    cement_type: Mapped[str | None] = mapped_column(Text)
    post_op_bite_precaution: Mapped[bool] = mapped_column(server_default="false")
    post_op_extraction_care: Mapped[bool] = mapped_column(server_default="false")
    post_op_white_diet: Mapped[bool] = mapped_column(server_default="false")
    post_op_notes: Mapped[str | None] = mapped_column(Text)
    captured_at_local: Mapped[datetime | None]
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class DentalSessionNoteHistory(Date, Base):
    __tablename__: str = "dental_session_note_histories"

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    care_plan_id: Mapped[UUID | None]
    session_at: Mapped[datetime]
    branch: Mapped[str] = mapped_column(Text)
    teeth_fdi: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    surfaces: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    anesthesia_technique: Mapped[str | None] = mapped_column(Text)
    anesthetic_drug: Mapped[str | None] = mapped_column(Text)
    vasoconstrictor: Mapped[str | None] = mapped_column(Text)
    anesthesia_carpules: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    isolation_kind: Mapped[str | None] = mapped_column(Text)
    adhesive_system: Mapped[str | None] = mapped_column(Text)
    resin_brand: Mapped[str | None] = mapped_column(Text)
    resin_shade: Mapped[str | None] = mapped_column(Text)
    canal_count: Mapped[int | None] = mapped_column(SmallInteger)
    working_length_mm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    reference_point: Mapped[str | None] = mapped_column(Text)
    master_apical_file: Mapped[str | None] = mapped_column(Text)
    irrigant: Mapped[str | None] = mapped_column(Text)
    obturation_or_medication: Mapped[str | None] = mapped_column(Text)
    extraction_complexity: Mapped[str | None] = mapped_column(Text)
    suture_material: Mapped[str | None] = mapped_column(Text)
    suture_removal_due_date: Mapped[str | None] = mapped_column(Text)
    implant_brand: Mapped[str | None] = mapped_column(Text)
    implant_diameter_mm: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    implant_length_mm: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    insertion_torque_ncm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    shade_guide: Mapped[str | None] = mapped_column(Text)
    cement_type: Mapped[str | None] = mapped_column(Text)
    post_op_bite_precaution: Mapped[bool]
    post_op_extraction_care: Mapped[bool]
    post_op_white_diet: Mapped[bool]
    post_op_notes: Mapped[str | None] = mapped_column(Text)
    captured_at_local: Mapped[datetime | None]
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class DentalLabOrder(Date, Base):
    __tablename__: str = "dental_lab_orders"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    care_plan_id: Mapped[UUID | None]
    appointment_id: Mapped[UUID | None]
    laboratory_name: Mapped[str] = mapped_column(Text)
    work_type: Mapped[str] = mapped_column(Text)
    teeth_fdi: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    material: Mapped[str | None] = mapped_column(Text)
    shade_spec: Mapped[str | None] = mapped_column(Text)
    bite_registration_note: Mapped[str | None] = mapped_column(Text)
    clinical_stage: Mapped[str] = mapped_column(Text, server_default="structure_try_in")
    order_status: Mapped[str] = mapped_column(Text, server_default="ordered")
    sent_date: Mapped[str | None] = mapped_column(Text)
    promised_date: Mapped[str | None] = mapped_column(Text)
    received_date: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class DentalLabOrderHistory(Date, Base):
    __tablename__: str = "dental_lab_order_histories"

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    care_plan_id: Mapped[UUID | None]
    appointment_id: Mapped[UUID | None]
    laboratory_name: Mapped[str] = mapped_column(Text)
    work_type: Mapped[str] = mapped_column(Text)
    teeth_fdi: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    material: Mapped[str | None] = mapped_column(Text)
    shade_spec: Mapped[str | None] = mapped_column(Text)
    bite_registration_note: Mapped[str | None] = mapped_column(Text)
    clinical_stage: Mapped[str] = mapped_column(Text)
    order_status: Mapped[str] = mapped_column(Text)
    sent_date: Mapped[str | None] = mapped_column(Text)
    promised_date: Mapped[str | None] = mapped_column(Text)
    received_date: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class PediatricDentalPreventiveRecord(Date, Base):
    __tablename__: str = "pediatric_dental_preventive_records"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    recorded_at: Mapped[datetime]
    captured_at_local: Mapped[datetime | None]
    caries_risk_level: Mapped[str] = mapped_column(Text)
    fluoride_varnish_applied: Mapped[bool] = mapped_column(server_default="false")
    fluoride_varnish_product: Mapped[str | None] = mapped_column(Text)
    fluoride_next_due_date: Mapped[str | None] = mapped_column(Text)
    sealant_teeth_fdi: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    eruption_stage: Mapped[str] = mapped_column(Text)
    erupting_teeth_fdi: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    exfoliating_teeth_fdi: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    hygiene_guidance_given: Mapped[bool] = mapped_column(server_default="false")
    diet_counseling_given: Mapped[bool] = mapped_column(server_default="false")
    age_guidance_band: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class PediatricDentalPreventiveRecordHistory(Date, Base):
    __tablename__: str = "pediatric_dental_preventive_record_histories"

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID | None]
    recorded_at: Mapped[datetime]
    captured_at_local: Mapped[datetime | None]
    caries_risk_level: Mapped[str] = mapped_column(Text)
    fluoride_varnish_applied: Mapped[bool]
    fluoride_varnish_product: Mapped[str | None] = mapped_column(Text)
    fluoride_next_due_date: Mapped[str | None] = mapped_column(Text)
    sealant_teeth_fdi: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    eruption_stage: Mapped[str] = mapped_column(Text)
    erupting_teeth_fdi: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    exfoliating_teeth_fdi: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    hygiene_guidance_given: Mapped[bool]
    diet_counseling_given: Mapped[bool]
    age_guidance_band: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(primary_key=True)
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]
