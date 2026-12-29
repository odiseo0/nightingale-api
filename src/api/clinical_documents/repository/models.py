from datetime import date, datetime
from decimal import Decimal
from typing import ClassVar
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.db.model import Base


class ClinicalDocument(Base):
    __tablename__: str = "clinical_documents"
    __table_args__: ClassVar[dict[str, str]] = {"schema": "nightingale"}

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(nullable=False)
    patient_id: Mapped[UUID] = mapped_column(nullable=False)
    document_type: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    appointment_id: Mapped[UUID | None] = mapped_column(nullable=True)
    encounter_id: Mapped[UUID | None] = mapped_column(nullable=True)
    professional_id: Mapped[UUID | None] = mapped_column(nullable=True)
    draft_author_user_id: Mapped[UUID] = mapped_column(nullable=False)
    issued_by_user_id: Mapped[UUID | None] = mapped_column(nullable=True)
    document_number: Mapped[str | None] = mapped_column(Text, nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    issued_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    issued_time_zone: Mapped[str | None] = mapped_column(Text, nullable=True)
    general_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    safety_netting_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    anticipatory_guidance_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    clinical_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    procedure_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    teeth_fdi: Mapped[list[int] | None] = mapped_column(
        ARRAY(SmallInteger), nullable=True
    )
    specific_risks: Mapped[str | None] = mapped_column(Text, nullable=True)
    alternatives_discussed: Mapped[str | None] = mapped_column(Text, nullable=True)
    header_snapshot_json: Mapped[dict[str, object] | None] = mapped_column(
        JSONB, nullable=True
    )
    professional_snapshot_json: Mapped[dict[str, object] | None] = mapped_column(
        JSONB, nullable=True
    )
    patient_snapshot_json: Mapped[dict[str, object] | None] = mapped_column(
        JSONB, nullable=True
    )
    schedule_profile: Mapped[str | None] = mapped_column(Text, nullable=True)
    guardian_snapshot_json: Mapped[dict[str, object] | None] = mapped_column(
        JSONB, nullable=True
    )
    vaccination_snapshot_json: Mapped[dict[str, object] | None] = mapped_column(
        JSONB, nullable=True
    )
    template_version: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="v1"
    )
    qr_token_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    supersedes_document_id: Mapped[UUID | None] = mapped_column(nullable=True)
    superseded_by_document_id: Mapped[UUID | None] = mapped_column(nullable=True)
    voided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    void_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")


class PrescriptionItem(Base):
    __tablename__: str = "prescription_items"
    __table_args__: ClassVar[dict[str, str]] = {"schema": "nightingale"}

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(nullable=False)
    document_id: Mapped[UUID] = mapped_column(nullable=False)
    document_type: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="prescription"
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    medication_name: Mapped[str] = mapped_column(Text, nullable=False)
    strength: Mapped[str | None] = mapped_column(Text, nullable=True)
    dosage_form: Mapped[str | None] = mapped_column(Text, nullable=True)
    dosage_instructions: Mapped[str] = mapped_column(Text, nullable=False)
    route: Mapped[str | None] = mapped_column(Text, nullable=True)
    frequency: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration: Mapped[str | None] = mapped_column(Text, nullable=True)
    quantity: Mapped[str | None] = mapped_column(Text, nullable=True)
    item_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    weight_kg_basis: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True
    )
    mg_per_kg_basis: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 3), nullable=True
    )
    dose_basis_mode: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="per_day"
    )
    schedule_kind: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="fixed"
    )
    condition_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    bottles_count: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)


class DiagnosticOrderItem(Base):
    __tablename__: str = "diagnostic_order_items"
    __table_args__: ClassVar[dict[str, str]] = {"schema": "nightingale"}

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(nullable=False)
    document_id: Mapped[UUID] = mapped_column(nullable=False)
    document_type: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="diagnostic_order"
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    exam_name: Mapped[str] = mapped_column(Text, nullable=False)
    item_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ClinicalDocumentHistory(Base):
    __tablename__: str = "clinical_document_histories"
    __table_args__: ClassVar[dict[str, str]] = {"schema": "nightingale"}

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(nullable=False)
    document_id: Mapped[UUID] = mapped_column(nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    event_kind: Mapped[str] = mapped_column(Text, nullable=False)
    actor_user_id: Mapped[UUID] = mapped_column(nullable=False)
    operation_id: Mapped[UUID | None] = mapped_column(nullable=True)
    snapshot_json: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )


class ClinicalDocumentSequence(Base):
    __tablename__: str = "clinical_document_sequences"
    __table_args__: ClassVar[dict[str, str]] = {"schema": "nightingale"}

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    document_type: Mapped[str] = mapped_column(Text, primary_key=True)
    sequence_year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_value: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )


class ClinicalDocumentArtifact(Base):
    __tablename__: str = "clinical_document_artifacts"
    __table_args__: ClassVar[dict[str, str]] = {"schema": "nightingale"}

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(nullable=False)
    document_id: Mapped[UUID] = mapped_column(nullable=False)
    copy_kind: Mapped[str] = mapped_column(Text, nullable=False)
    template_version: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="v1"
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    storage_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    sha256: Mapped[str | None] = mapped_column(Text, nullable=True)
    byte_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    last_error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )


class PatientDocumentGrant(Base):
    __tablename__: str = "patient_document_grants"
    __table_args__: ClassVar[dict[str, str]] = {"schema": "nightingale"}

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(nullable=False)
    patient_id: Mapped[UUID] = mapped_column(nullable=False)
    document_id: Mapped[UUID] = mapped_column(nullable=False)
    appointment_id: Mapped[UUID | None] = mapped_column(nullable=True)
    secret_hash: Mapped[str] = mapped_column(Text, nullable=False)
    actions: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by_user_id: Mapped[UUID] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )


class MedicalLeaveDetail(Base):
    __tablename__: str = "medical_leave_details"
    __table_args__: ClassVar[dict[str, str]] = {"schema": "nightingale"}

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    document_id: Mapped[UUID] = mapped_column(primary_key=True)
    document_type: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="medical_leave"
    )
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    rest_days: Mapped[int] = mapped_column(Integer, nullable=False)
    include_diagnosis: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    diagnosis_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendations: Mapped[str | None] = mapped_column(Text, nullable=True)


class MedicalCertificateDetail(Base):
    __tablename__: str = "medical_certificate_details"
    __table_args__: ClassVar[dict[str, str]] = {"schema": "nightingale"}

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    document_id: Mapped[UUID] = mapped_column(primary_key=True)
    document_type: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="medical_certificate"
    )
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    certificate_body: Mapped[str] = mapped_column(Text, nullable=False)
    recipient: Mapped[str | None] = mapped_column(Text, nullable=True)


class SpecialistReferralDetail(Base):
    __tablename__: str = "specialist_referral_details"
    __table_args__: ClassVar[dict[str, str]] = {"schema": "nightingale"}

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    document_id: Mapped[UUID] = mapped_column(primary_key=True)
    document_type: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="specialist_referral"
    )
    target_specialty: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="routine"
    )
    referral_reason: Mapped[str] = mapped_column(Text, nullable=False)
    clinical_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    studies_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_professional_name: Mapped[str | None] = mapped_column(Text, nullable=True)
