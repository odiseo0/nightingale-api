from datetime import datetime
from uuid import UUID

from sqlalchemy import LargeBinary, Text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from src.core.db.model import Base, Date


class Account(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    owner_user_id: Mapped[UUID]
    display_name: Mapped[str] = mapped_column(Text)
    time_zone: Mapped[str] = mapped_column(Text)
    location_name: Mapped[str] = mapped_column(Text)
    location_address: Mapped[str] = mapped_column(Text)
    location_country: Mapped[str] = mapped_column(Text, server_default="VE")
    location_state: Mapped[str] = mapped_column(Text)
    location_city: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="active")
    no_show_grace_minutes: Mapped[int] = mapped_column(server_default="15")
    reminders_enabled: Mapped[bool] = mapped_column(server_default="true")
    reminder_include_appointment_link: Mapped[bool] = mapped_column(
        server_default="true"
    )
    enabled_specialty_modules: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default="{}"
    )
    version: Mapped[int] = mapped_column(server_default="1")


class AccountMembership(Date, Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(Text, server_default="active")
    version: Mapped[int] = mapped_column(server_default="1")
    clinical_profile_access: Mapped[str] = mapped_column(
        Text, server_default="read_write"
    )
    conditions_access: Mapped[str] = mapped_column(Text, server_default="read_write")
    allergies_access: Mapped[str] = mapped_column(Text, server_default="read_write")
    encounters_access: Mapped[str] = mapped_column(Text, server_default="read_write")
    notes_access: Mapped[str] = mapped_column(Text, server_default="read_write")
    measurements_access: Mapped[str] = mapped_column(Text, server_default="read_write")
    immunizations_access: Mapped[str] = mapped_column(Text, server_default="read_write")
    antecedents_access: Mapped[str] = mapped_column(Text, server_default="read_write")
    declared_medications_access: Mapped[str] = mapped_column(
        Text, server_default="read_write"
    )
    care_plans_access: Mapped[str] = mapped_column(Text, server_default="read_write")
    diagnostic_reports_access: Mapped[str] = mapped_column(
        Text, server_default="read_write"
    )
    specialty_templates_access: Mapped[str] = mapped_column(
        Text, server_default="read_write"
    )
    billing_read_access: Mapped[str] = mapped_column(Text, server_default="none")
    billing_charges_access: Mapped[str] = mapped_column(Text, server_default="none")
    billing_review_access: Mapped[str] = mapped_column(Text, server_default="none")
    clinical_documents_read_access: Mapped[str] = mapped_column(
        Text, server_default="none"
    )
    clinical_documents_draft_access: Mapped[str] = mapped_column(
        Text, server_default="none"
    )
    inventory_read_access: Mapped[str] = mapped_column(Text, server_default="none")
    inventory_use_access: Mapped[str] = mapped_column(Text, server_default="none")
    inventory_manage_access: Mapped[str] = mapped_column(Text, server_default="none")


class Professional(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    public_name: Mapped[str] = mapped_column(Text)
    license_mpps: Mapped[str | None] = mapped_column(Text)
    medical_board_number: Mapped[str | None] = mapped_column(Text)
    specialty_title: Mapped[str | None] = mapped_column(Text)
    professional_subtitle: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="active")
    version: Mapped[int] = mapped_column(server_default="1")


class AccountProfessional(Date, Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    professional_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    status: Mapped[str] = mapped_column(Text, server_default="active")
    version: Mapped[int] = mapped_column(server_default="1")


class AccountDeviceAccess(Date, Base):
    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    device_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    status: Mapped[str] = mapped_column(Text, server_default="active")
    created_by_user_id: Mapped[UUID]
    changed_by_user_id: Mapped[UUID]
    version: Mapped[int] = mapped_column(server_default="1")


class AccountInvitation(Date, Base):
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID]
    invitee_user_id: Mapped[UUID | None]
    redeem_token_hash: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    created_by_user_id: Mapped[UUID]
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    expires_at: Mapped[datetime]
    accepted_at: Mapped[datetime | None]
    accepted_operation_id: Mapped[UUID | None]
    version: Mapped[int] = mapped_column(server_default="1")
