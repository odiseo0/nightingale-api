from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, Literal

from ..engine import caracas_utc, iso_utc

if TYPE_CHECKING:
    from ..engine import SeedContext


def build_level_3(ctx: SeedContext) -> None:
    """Level 3: Appointments across past, busy current day, reschedule, and future."""
    d = ctx.dates

    def book(
        key: str,
        *,
        day: date,
        hour: int,
        minute: int,
        duration: int,
        service_key: str,
        patient_key: str,
        actor: Literal["owner", "assistant"] = "owner",
        responsible_key: str | None = None,
        booking_reason: str | None = None,
        confirm: bool = False,
        outcome: Literal["completed", "no_show", "cancelled"] | None = None,
        outcome_reason: str | None = None,
        reschedule_to: tuple[date, int, int] | None = None,
    ) -> None:
        apt_id = ctx.entity_id(key)
        starts = caracas_utc(day, hour, minute, ctx.tz_name)
        ends = starts + timedelta(minutes=duration)

        payload: dict[str, Any] = {
            "patientId": str(ctx.entity_id(patient_key)),
            "professionalId": str(ctx.professional_id),
            "serviceId": str(ctx.entity_id(service_key)),
            "startsAt": iso_utc(starts),
            "endsAt": iso_utc(ends),
        }
        if responsible_key is not None:
            payload["responsibleContactId"] = str(ctx.entity_id(responsible_key))
        if booking_reason is not None and actor == "owner":
            payload["bookingReason"] = booking_reason

        ctx.add_op(
            level=3,
            actor=actor,
            action="CreateAppointment",
            entity_key=apt_id,
            payload=payload,
            expected_version=0,
            op_key=f"l3:create_{key}",
        )
        version = 1

        if confirm:
            ctx.add_op(
                level=3,
                actor=actor,
                action="ConfirmAppointment",
                entity_key=apt_id,
                payload={},
                expected_version=version,
                op_key=f"l3:confirm_{key}",
            )
            version += 1

        if reschedule_to is not None:
            new_day, new_hour, new_minute = reschedule_to
            new_starts = caracas_utc(new_day, new_hour, new_minute, ctx.tz_name)
            new_ends = new_starts + timedelta(minutes=duration)
            ctx.add_op(
                level=3,
                actor=actor,
                action="RescheduleAppointment",
                entity_key=apt_id,
                payload={
                    "startsAt": iso_utc(new_starts),
                    "endsAt": iso_utc(new_ends),
                },
                expected_version=version,
                op_key=f"l3:reschedule_{key}",
            )
            version += 1

        if outcome == "completed":
            ctx.add_op(
                level=3,
                actor="owner",
                action="CompleteAppointment",
                entity_key=apt_id,
                payload={"changeReason": outcome_reason or "Consulta atendida"},
                expected_version=version,
                op_key=f"l3:complete_{key}",
            )
        elif outcome == "no_show":
            ctx.add_op(
                level=3,
                actor=actor,
                action="MarkAppointmentNoShow",
                entity_key=apt_id,
                payload={"changeReason": outcome_reason or "Paciente no asistió"},
                expected_version=version,
                op_key=f"l3:noshow_{key}",
            )
        elif outcome == "cancelled":
            ctx.add_op(
                level=3,
                actor=actor,
                action="CancelAppointment",
                entity_key=apt_id,
                payload={"changeReason": outcome_reason or "Cancelada por el paciente"},
                expected_version=version,
                op_key=f"l3:cancel_{key}",
            )

    # --- Past appointments (completed, no_show, cancelled) ---
    book(
        "apt:past_1",
        day=d.past_week,
        hour=9,
        minute=0,
        duration=30,
        service_key="svc:general",
        patient_key="pat:maria",
        booking_reason="Cefalea tensional de 3 días de evolución",
        confirm=True,
        outcome="completed",
        outcome_reason="Atención completada sin complicaciones",
    )
    book(
        "apt:past_2",
        day=d.past_week,
        hour=10,
        minute=0,
        duration=45,
        service_key="svc:preventive",
        patient_key="pat:jose",
        booking_reason="Chequeo anual y control metabólico",
        confirm=True,
        outcome="completed",
        outcome_reason="Chequeo anual completado",
    )
    book(
        "apt:past_3",
        day=d.past_week,
        hour=15,
        minute=0,
        duration=20,
        service_key="svc:followup",
        patient_key="pat:carlos",
        outcome="no_show",
        outcome_reason="No asistió ni respondió recordatorio",
    )
    book(
        "apt:past_4",
        day=d.past_two,
        hour=8,
        minute=30,
        duration=30,
        service_key="svc:general",
        patient_key="pat:rosaura",
        booking_reason="Control de presión arterial",
        outcome="completed",
        outcome_reason="Control ambulatorio completado",
    )
    book(
        "apt:past_5",
        day=d.past_two,
        hour=14,
        minute=0,
        duration=30,
        service_key="svc:general",
        patient_key="pat:valentina_long",
        actor="assistant",
        outcome="cancelled",
        outcome_reason="Solicitó cancelar por viaje laboral",
    )
    book(
        "apt:past_6",
        day=d.yesterday,
        hour=9,
        minute=30,
        duration=30,
        service_key="svc:general",
        patient_key="pat:ana_minor",
        responsible_key="cnt:mother_perez",
        booking_reason="Control pediátrico general",
        outcome="completed",
        outcome_reason="Evaluación completada",
    )
    book(
        "apt:past_7",
        day=d.yesterday,
        hour=16,
        minute=0,
        duration=15,
        service_key="svc:triage",
        patient_key="pat:andres_leap",
        actor="assistant",
        outcome="no_show",
        outcome_reason="Ausencia sin aviso previo",
    )

    # --- Dense working day (8 active appointments + 1 cancelled & re-booked slot) ---
    book(
        "apt:busy_1",
        day=d.busy_day,
        hour=8,
        minute=0,
        duration=30,
        service_key="svc:general",
        patient_key="pat:maria",
        booking_reason="Control de seguimiento post-tratamiento",
        confirm=True,
    )
    book(
        "apt:busy_2",
        day=d.busy_day,
        hour=8,
        minute=30,
        duration=30,
        service_key="svc:general",
        patient_key="pat:jose",
        actor="assistant",
        confirm=True,
    )
    book(
        "apt:busy_3",
        day=d.busy_day,
        hour=9,
        minute=0,
        duration=20,
        service_key="svc:followup",
        patient_key="pat:ana_minor",
        responsible_key="cnt:mother_perez",
        booking_reason="Revisión de resultados de laboratorio",
        confirm=True,
    )
    book(
        "apt:busy_4",
        day=d.busy_day,
        hour=9,
        minute=20,
        duration=15,
        service_key="svc:triage",
        patient_key="pat:andres_leap",
        actor="assistant",
    )
    book(
        "apt:busy_5",
        day=d.busy_day,
        hour=9,
        minute=35,
        duration=45,
        service_key="svc:preventive",
        patient_key="pat:rosaura",
        booking_reason="Evaluación cardiovascular integral",
        confirm=True,
    )
    book(
        "apt:busy_6_cancelled",
        day=d.busy_day,
        hour=11,
        minute=0,
        duration=30,
        service_key="svc:general",
        patient_key="pat:carlos",
        booking_reason="Malestar general",
        outcome="cancelled",
        outcome_reason="Liberó el turno por cambio de horario",
    )
    book(
        "apt:busy_6_rebooked",
        day=d.busy_day,
        hour=11,
        minute=0,
        duration=30,
        service_key="svc:general",
        patient_key="pat:miguel_asst",
        actor="assistant",
    )
    book(
        "apt:busy_7",
        day=d.busy_day,
        hour=14,
        minute=0,
        duration=30,
        service_key="svc:general",
        patient_key="pat:valentina_long",
        booking_reason="Dolor lumbar mecánico",
    )
    book(
        "apt:busy_8",
        day=d.busy_day,
        hour=15,
        minute=0,
        duration=45,
        service_key="svc:preventive",
        patient_key="pat:diego_minor",
        responsible_key="cnt:mother_perez",
        actor="assistant",
        confirm=True,
    )

    # --- Next day (outside 10:00-11:00 admin block) ---
    book(
        "apt:next_1",
        day=d.admin_block_day,
        hour=8,
        minute=30,
        duration=30,
        service_key="svc:general",
        patient_key="pat:carlos",
        booking_reason="Control clínico general",
        confirm=True,
    )
    book(
        "apt:next_2",
        day=d.admin_block_day,
        hour=11,
        minute=15,
        duration=20,
        service_key="svc:followup",
        patient_key="pat:sofia_minor",
        responsible_key="cnt:guardian_torres",
        actor="assistant",
    )

    # --- Rescheduled lifecycle (confirmed -> rescheduled -> scheduled) ---
    book(
        "apt:rescheduled_1",
        day=d.future_day_1,
        hour=9,
        minute=0,
        duration=30,
        service_key="svc:general",
        patient_key="pat:maria",
        booking_reason="Evaluación de rutina",
        confirm=True,
        reschedule_to=(d.future_day_1, 15, 0),
    )

    # --- Exception day (inside replacement 09:00-14:00) & next week ---
    book(
        "apt:exception_1",
        day=d.exception_day,
        hour=12,
        minute=30,
        duration=30,
        service_key="svc:general",
        patient_key="pat:jose",
        booking_reason="Control en horario especial",
        confirm=True,
    )
    book(
        "apt:future_week_1",
        day=d.next_week,
        hour=9,
        minute=0,
        duration=45,
        service_key="svc:preventive",
        patient_key="pat:valentina_long",
        booking_reason="Chequeo preventivo anual",
    )
