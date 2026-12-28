from datetime import UTC, datetime, timedelta
from typing import Literal, Self

from pydantic import (
    UUID7,
    AwareDatetime,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from src.api.accounts.domain.accounts import SpecialtyModule
from src.api.schedule.domain.schedule import AbsoluteInterval
from src.core.schema import AdministrativeResponse, BaseModel, PageQuery


class AppointmentInterval(AbsoluteInterval):
    @model_validator(mode="after")
    def whole_minutes(self) -> Self:
        start, end = self.starts_at.astimezone(UTC), self.ends_at.astimezone(UTC)

        if (
            start.second
            or start.microsecond
            or end.second
            or end.microsecond
            or not timedelta(minutes=1) <= end - start <= timedelta(minutes=1440)
        ):
            raise ValueError("La cita requiere entre 1 y 1440 minutos, sin segundos")

        return self


class CreateAppointmentPayload(AppointmentInterval):
    patient_id: UUID7
    professional_id: UUID7
    service_id: UUID7
    responsible_contact_id: UUID7 | None = None
    booking_reason: str | None = Field(default=None, min_length=1, max_length=240)


class AppointmentBookingReasonResponse(BaseModel):
    appointment_id: UUID7
    account_id: UUID7
    booking_reason: str | None = Field(default=None, min_length=1, max_length=240)
    version: int = Field(ge=1)


class EmptyAppointmentPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AppointmentReasonPayload(BaseModel):
    change_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid")


ArrivalStatus = Literal["not_arrived", "waiting", "in_consultation", "checked_out"]


class AppointmentState(AppointmentInterval):
    responsible_contact_id: UUID7 | None
    status: Literal["scheduled", "confirmed", "cancelled", "completed", "no_show"]
    confirmed_at: AwareDatetime | None
    arrival_status: ArrivalStatus = "not_arrived"
    arrived_at: AwareDatetime | None = None
    consultation_started_at: AwareDatetime | None = None
    checked_out_at: AwareDatetime | None = None
    version: int = Field(ge=1)
    service_name_snapshot: str = Field(min_length=1)
    offered_duration_minutes_snapshot: int = Field(ge=1, le=1440)
    professional_name_snapshot: str = Field(min_length=1)
    location_name_snapshot: str = Field(min_length=1)
    location_address_snapshot: str = Field(min_length=1)
    location_country_snapshot: str = Field(min_length=2, max_length=2)
    location_state_snapshot: str = Field(min_length=1)
    location_city_snapshot: str = Field(min_length=1)
    time_zone_snapshot: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid_confirmation(self) -> Self:
        if (self.status == "scheduled" and self.confirmed_at is not None) or (
            self.status == "confirmed" and self.confirmed_at is None
        ):
            raise ValueError("La confirmación no corresponde al estado")

        return self

    @model_validator(mode="after")
    def valid_arrival(self) -> Self:
        if self.arrival_status == "not_arrived":
            if (
                self.arrived_at is not None
                or self.consultation_started_at is not None
                or self.checked_out_at is not None
            ):
                raise ValueError(
                    "Los tiempos operativos deben ser nulos cuando el paciente no ha llegado"
                )
        elif self.arrival_status == "waiting":
            if (
                self.arrived_at is None
                or self.consultation_started_at is not None
                or self.checked_out_at is not None
            ):
                raise ValueError(
                    "El estado waiting requiere arrivedAt y prohíbe tiempos de consulta o salida"
                )
        elif self.arrival_status == "in_consultation":
            if (
                self.consultation_started_at is None
                or self.checked_out_at is not None
                or (
                    self.arrived_at is not None
                    and self.arrived_at > self.consultation_started_at
                )
            ):
                raise ValueError(
                    "El estado in_consultation requiere consultationStartedAt coherente y checkedOutAt nulo"
                )
        elif self.arrival_status == "checked_out" and (
            self.consultation_started_at is None
            or self.checked_out_at is None
            or self.consultation_started_at > self.checked_out_at
            or (
                self.arrived_at is not None
                and self.arrived_at > self.consultation_started_at
            )
        ):
            raise ValueError(
                "El estado checked_out requiere tiempos de inicio y salida coherentes"
            )

        if (
            self.status in ("cancelled", "no_show")
            and self.arrival_status != "not_arrived"
        ):
            raise ValueError(
                "Una cita cancelada o con inasistencia debe tener arrivalStatus not_arrived"
            )

        if self.status == "completed" and self.arrival_status == "waiting":
            raise ValueError(
                "Una cita completada no puede permanecer en arrivalStatus waiting"
            )

        return self

    @field_serializer(
        "confirmed_at",
        "arrived_at",
        "consultation_started_at",
        "checked_out_at",
        when_used="json",
    )
    def optional_utc_instant(self, value: datetime | None) -> str | None:
        return (
            None
            if value is None
            else value.astimezone(UTC).isoformat().replace("+00:00", "Z")
        )


class AppointmentResponse(AdministrativeResponse, AppointmentState):
    id: UUID7
    account_id: UUID7
    patient_id: UUID7
    professional_id: UUID7
    service_id: UUID7
    created_at: AwareDatetime
    updated_at: AwareDatetime


class AppointmentHistoryResponse(AppointmentState):
    appointment_id: UUID7
    account_id: UUID7
    action: Literal[
        "created",
        "confirmed",
        "rescheduled",
        "cancelled",
        "completed",
        "no_show",
        "checked_in",
        "consultation_started",
        "checked_out",
    ]
    actor_kind: Literal["staff", "patient", "contact"]
    actor_user_id: UUID7 | None
    actor_contact_person_id: UUID7 | None
    change_reason: str | None
    changed_at: AwareDatetime

    @field_serializer("changed_at", when_used="json")
    def changed_instant(self, value: datetime) -> str:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class AppointmentHistoryProjection(AbsoluteInterval):
    appointment_id: UUID7
    account_id: UUID7
    version: int
    items: list[AppointmentHistoryResponse]


class AppointmentQuery(PageQuery):
    professional_id: UUID7 | None = None
    patient_id: UUID7 | None = None
    service_id: UUID7 | None = None
    status: (
        Literal["scheduled", "confirmed", "cancelled", "completed", "no_show"] | None
    ) = None
    arrival_status: ArrivalStatus | None = None
    from_: AwareDatetime = Field(alias="from")
    until: AwareDatetime

    @field_validator("from_", "until", mode="before")
    @classmethod
    def explicit_instant(cls, value: object) -> str | datetime:
        return AbsoluteInterval.explicit_instant(value)

    @model_validator(mode="after")
    def bounded_instants(self) -> Self:
        if not timedelta(0) < self.until - self.from_ <= timedelta(days=366):
            raise ValueError("El rango debe ser positivo y no superar 366 días")

        return self


class AppointmentHistoryQuery(PageQuery):
    after_version: int | None = Field(default=None, ge=0)


class IncompatibleSchedule(Exception):
    """Revert the proposed schedule while retaining the outer operation receipt."""


RecommendedClinicalModule = Literal[
    "pediatric_dentistry",
    "pediatrics",
    "dentistry",
    "general",
]


class AppointmentClinicalContextResponse(BaseModel):
    appointment_id: UUID7
    patient_id: UUID7
    service_id: UUID7
    service_name: str
    enabled_specialty_modules: list[SpecialtyModule] = Field(default_factory=list)
    recommended_module: RecommendedClinicalModule
    is_pediatric_patient: bool | None = None

    model_config = ConfigDict(extra="forbid", validate_default=True)


def resolve_recommended_clinical_module(
    enabled_modules: list[SpecialtyModule],
    is_pediatric: bool | None,
) -> RecommendedClinicalModule:
    has_ped_dent = "pediatric_dentistry" in enabled_modules or (
        "pediatrics" in enabled_modules and "dentistry" in enabled_modules
    )
    if has_ped_dent:
        if is_pediatric is True:
            return "pediatric_dentistry"
        return "dentistry" if "dentistry" in enabled_modules else "pediatric_dentistry"
    if "pediatrics" in enabled_modules and is_pediatric is not False:
        return "pediatrics"
    if "dentistry" in enabled_modules:
        return "dentistry"
    return "general"
