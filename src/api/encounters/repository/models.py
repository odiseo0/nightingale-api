from datetime import datetime
from uuid import UUID

from sqlalchemy import Text
from sqlalchemy.orm import Mapped, mapped_column

from src.core.db.model import Base, CreatedDate, Date


class ClinicalEncounter(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    appointment_id: Mapped[UUID | None]
    attending_professional_id: Mapped[UUID]
    assistant_user_id: Mapped[UUID | None]
    occurred_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]
    captured_at_local: Mapped[datetime | None]
    reason: Mapped[str | None] = mapped_column(Text)
    reason_source_type: Mapped[str] = mapped_column(Text, server_default="unknown")
    history_present_illness: Mapped[str | None] = mapped_column(Text)
    findings: Mapped[str | None] = mapped_column(Text)
    assessment: Mapped[str | None] = mapped_column(Text)
    indications: Mapped[str | None] = mapped_column(Text)
    encounter_kind: Mapped[str | None] = mapped_column(Text)
    informant_contact_id: Mapped[UUID | None]
    ice_ideas: Mapped[str | None] = mapped_column(Text)
    ice_concerns: Mapped[str | None] = mapped_column(Text)
    ice_expectations: Mapped[str | None] = mapped_column(Text)
    why_now_note: Mapped[str | None] = mapped_column(Text)
    socrates_summary: Mapped[str | None] = mapped_column(Text)
    is_adolescent_confidential: Mapped[bool] = mapped_column(server_default="false")
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    clinical_lock_status: Mapped[str] = mapped_column(Text, server_default="open")
    closed_at: Mapped[datetime | None]
    closed_by_user_id: Mapped[UUID | None]
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class ClinicalEncounterHistory(Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    appointment_id: Mapped[UUID | None]
    attending_professional_id: Mapped[UUID]
    assistant_user_id: Mapped[UUID | None]
    occurred_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]
    captured_at_local: Mapped[datetime | None]
    reason: Mapped[str | None] = mapped_column(Text)
    reason_source_type: Mapped[str] = mapped_column(Text)
    history_present_illness: Mapped[str | None] = mapped_column(Text)
    findings: Mapped[str | None] = mapped_column(Text)
    assessment: Mapped[str | None] = mapped_column(Text)
    indications: Mapped[str | None] = mapped_column(Text)
    encounter_kind: Mapped[str | None] = mapped_column(Text)
    informant_contact_id: Mapped[UUID | None]
    ice_ideas: Mapped[str | None] = mapped_column(Text)
    ice_concerns: Mapped[str | None] = mapped_column(Text)
    ice_expectations: Mapped[str | None] = mapped_column(Text)
    why_now_note: Mapped[str | None] = mapped_column(Text)
    socrates_summary: Mapped[str | None] = mapped_column(Text)
    is_adolescent_confidential: Mapped[bool]
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    clinical_lock_status: Mapped[str] = mapped_column(Text)
    closed_at: Mapped[datetime | None]
    closed_by_user_id: Mapped[UUID | None]
    version: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class ClinicalEncounterAddendum(CreatedDate, Base):
    __tablename__ = "clinical_encounter_addenda"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID]
    body: Mapped[str] = mapped_column(Text)
    captured_at_local: Mapped[datetime | None]
    is_adolescent_confidential: Mapped[bool] = mapped_column(server_default="false")
    author_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class EncounterDiagnosis(Date, Base):
    __tablename__ = "encounter_diagnoses"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID]
    condition_id: Mapped[UUID | None]
    icd10_code: Mapped[str | None] = mapped_column(Text)
    icd10_display: Mapped[str | None] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text)
    diagnosis_role: Mapped[str] = mapped_column(Text, server_default="primary")
    is_adolescent_confidential: Mapped[bool] = mapped_column(server_default="false")
    record_status: Mapped[str] = mapped_column(Text, server_default="valid")
    correction_reason: Mapped[str | None] = mapped_column(Text)
    clinical_lock_status: Mapped[str] = mapped_column(Text, server_default="open")
    closed_at: Mapped[datetime | None]
    closed_by_user_id: Mapped[UUID | None]
    created_by_user_id: Mapped[UUID]
    updated_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class EncounterDiagnosisHistory(Base):
    __tablename__ = "encounter_diagnosis_histories"

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID]
    condition_id: Mapped[UUID | None]
    icd10_code: Mapped[str | None] = mapped_column(Text)
    icd10_display: Mapped[str | None] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text)
    diagnosis_role: Mapped[str] = mapped_column(Text)
    is_adolescent_confidential: Mapped[bool]
    record_status: Mapped[str] = mapped_column(Text)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    clinical_lock_status: Mapped[str] = mapped_column(Text)
    closed_at: Mapped[datetime | None]
    closed_by_user_id: Mapped[UUID | None]
    version: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    changed_at: Mapped[datetime]


class ClinicalEncounterAddendum(CreatedDate, Base):
    __tablename__ = "clinical_encounter_addenda"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    patient_id: Mapped[UUID]
    encounter_id: Mapped[UUID]
    body: Mapped[str] = mapped_column(Text)
    captured_at_local: Mapped[datetime | None]
    is_adolescent_confidential: Mapped[bool] = mapped_column(server_default="false")
    author_user_id: Mapped[UUID]
    operation_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")
