from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, Literal

from ..engine import caracas_utc, iso_utc

if TYPE_CHECKING:
    from ..engine import SeedContext


def build_pediatrics_level_3(ctx: SeedContext) -> None:
    """Level 3 (Pediatrics): Pediatric appointments across past, busy day, reschedule, and future."""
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
            op_key=f"l3:ped:create_{key}",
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
                op_key=f"l3:ped:confirm_{key}",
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
                op_key=f"l3:ped:reschedule_{key}",
            )
            version += 1

        if outcome == "completed":
            ctx.add_op(
                level=3,
                actor="owner",
                action="CompleteAppointment",
                entity_key=apt_id,
                payload={
                    "changeReason": outcome_reason or "Consulta pediátrica atendida"
                },
                expected_version=version,
                op_key=f"l3:ped:complete_{key}",
            )
        elif outcome == "no_show":
            ctx.add_op(
                level=3,
                actor=actor,
                action="MarkAppointmentNoShow",
                entity_key=apt_id,
                payload={"changeReason": outcome_reason or "Paciente no asistió"},
                expected_version=version,
                op_key=f"l3:ped:noshow_{key}",
            )
        elif outcome == "cancelled":
            ctx.add_op(
                level=3,
                actor=actor,
                action="CancelAppointment",
                entity_key=apt_id,
                payload={
                    "changeReason": outcome_reason or "Cancelada por representante"
                },
                expected_version=version,
                op_key=f"l3:ped:cancel_{key}",
            )

    # --- Past appointments (7) ---
    book(
        "apt:ped_past_1",
        day=d.past_week,
        hour=9,
        minute=0,
        duration=45,
        service_key="svc:neonatal",
        patient_key="pat:neonate_mateo",
        responsible_key="cnt:mama_quintero",
        booking_reason="Primera evaluación neonatal tras el alta",
        confirm=True,
        outcome="completed",
        outcome_reason="Control neonatal completado sin hallazgos patológicos",
    )
    book(
        "apt:ped_past_2",
        day=d.past_week,
        hour=10,
        minute=0,
        duration=30,
        service_key="svc:well_child",
        patient_key="pat:infant_lucia",
        responsible_key="cnt:papa_mendoza",
        booking_reason="Control de los 6 meses y alimentación complementaria",
        confirm=True,
        outcome="completed",
        outcome_reason="Control de lactante completado",
    )
    book(
        "apt:ped_past_3",
        day=d.past_week,
        hour=15,
        minute=0,
        duration=15,
        service_key="svc:vaccination",
        patient_key="pat:toddler_valeria",
        responsible_key="cnt:tutora_castro",
        actor="assistant",
        outcome="no_show",
        outcome_reason="No asistió a cita de vacunación",
    )
    book(
        "apt:ped_past_4",
        day=d.past_two,
        hour=8,
        minute=30,
        duration=30,
        service_key="svc:pediatric_consult",
        patient_key="pat:school_santiago",
        responsible_key="cnt:mama_sanchez",
        booking_reason="Tos seca nocturna de 4 días",
        outcome="completed",
        outcome_reason="Evaluación respiratoria completada",
    )
    book(
        "apt:ped_past_5",
        day=d.past_two,
        hour=14,
        minute=0,
        duration=30,
        service_key="svc:well_child",
        patient_key="pat:teen_sebastian",
        responsible_key="cnt:mama_rivas",
        actor="assistant",
        outcome="cancelled",
        outcome_reason="Reprogramación solicitada por actividades escolares",
    )
    book(
        "apt:ped_past_6",
        day=d.yesterday,
        hour=9,
        minute=30,
        duration=30,
        service_key="svc:well_child",
        patient_key="pat:twin_emma",
        responsible_key="cnt:mama_sanchez",
        booking_reason="Control de crecimiento y desarrollo",
        outcome="completed",
        outcome_reason="Atención completada",
    )
    book(
        "apt:ped_past_7",
        day=d.yesterday,
        hour=16,
        minute=0,
        duration=15,
        service_key="svc:vaccination",
        patient_key="pat:preschool_isabella",
        responsible_key="cnt:papa_mendoza",
        actor="assistant",
        outcome="no_show",
        outcome_reason="Ausencia sin aviso",
    )

    # --- Dense working day (8 active + 1 cancelled & re-booked) ---
    book(
        "apt:ped_busy_1",
        day=d.busy_day,
        hour=8,
        minute=0,
        duration=45,
        service_key="svc:neonatal",
        patient_key="pat:neonate_mateo",
        responsible_key="cnt:mama_quintero",
        booking_reason="Control de peso y lactancia (recién nacido)",
        confirm=True,
    )
    book(
        "apt:ped_busy_2",
        day=d.busy_day,
        hour=8,
        minute=45,
        duration=30,
        service_key="svc:well_child",
        patient_key="pat:infant_lucia",
        responsible_key="cnt:papa_mendoza",
        actor="assistant",
        confirm=True,
    )
    book(
        "apt:ped_busy_3",
        day=d.busy_day,
        hour=9,
        minute=15,
        duration=30,
        service_key="svc:well_child",
        patient_key="pat:twin_emma",
        responsible_key="cnt:mama_sanchez",
        booking_reason="Control de niño sano — gemela A",
        confirm=True,
    )
    book(
        "apt:ped_busy_4",
        day=d.busy_day,
        hour=9,
        minute=45,
        duration=30,
        service_key="svc:well_child",
        patient_key="pat:twin_lucas",
        responsible_key="cnt:mama_sanchez",
        actor="assistant",
        confirm=True,
    )
    book(
        "apt:ped_busy_5",
        day=d.busy_day,
        hour=10,
        minute=15,
        duration=15,
        service_key="svc:vaccination",
        patient_key="pat:toddler_valeria",
        responsible_key="cnt:tutora_castro",
        actor="assistant",
    )
    book(
        "apt:ped_busy_6_cancelled",
        day=d.busy_day,
        hour=11,
        minute=0,
        duration=30,
        service_key="svc:pediatric_consult",
        patient_key="pat:school_santiago",
        responsible_key="cnt:mama_sanchez",
        booking_reason="Cuadro febril",
        outcome="cancelled",
        outcome_reason="Representante canceló por mejoría clínica",
    )
    book(
        "apt:ped_busy_6_rebooked",
        day=d.busy_day,
        hour=11,
        minute=0,
        duration=30,
        service_key="svc:pediatric_consult",
        patient_key="pat:assistant_gabriel",
        responsible_key="cnt:mama_quintero",
        actor="assistant",
    )
    book(
        "apt:ped_busy_7",
        day=d.busy_day,
        hour=14,
        minute=0,
        duration=30,
        service_key="svc:pediatric_consult",
        patient_key="pat:teen_sebastian",
        responsible_key="cnt:mama_rivas",
        booking_reason="Control del adolescente y crecimiento",
    )
    book(
        "apt:ped_busy_8",
        day=d.busy_day,
        hour=15,
        minute=0,
        duration=30,
        service_key="svc:well_child",
        patient_key="pat:preschool_isabella",
        responsible_key="cnt:papa_mendoza",
        actor="assistant",
        confirm=True,
    )

    # --- Upcoming (admin_block_day, future_day_1, exception_day, next_week) ---
    book(
        "apt:ped_next_1",
        day=d.admin_block_day,
        hour=8,
        minute=30,
        duration=30,
        service_key="svc:well_child",
        patient_key="pat:teen_camila_leap",
        responsible_key="cnt:mama_rivas",
        booking_reason="Control anual de adolescente",
        confirm=True,
    )
    book(
        "apt:ped_next_2",
        day=d.admin_block_day,
        hour=11,
        minute=15,
        duration=15,
        service_key="svc:vaccination",
        patient_key="pat:infant_lucia",
        responsible_key="cnt:papa_mendoza",
        actor="assistant",
    )
    book(
        "apt:ped_rescheduled_1",
        day=d.future_day_1,
        hour=9,
        minute=0,
        duration=30,
        service_key="svc:well_child",
        patient_key="pat:toddler_valeria",
        responsible_key="cnt:tutora_castro",
        booking_reason="Control de desarrollo psicomotor",
        confirm=True,
        reschedule_to=(d.future_day_1, 15, 0),
    )
    book(
        "apt:ped_exception_1",
        day=d.exception_day,
        hour=12,
        minute=30,
        duration=15,
        service_key="svc:vaccination",
        patient_key="pat:twin_lucas",
        responsible_key="cnt:mama_sanchez",
        booking_reason="Jornada especial de vacunación",
        confirm=True,
    )
    book(
        "apt:ped_future_week_1",
        day=d.next_week,
        hour=9,
        minute=0,
        duration=45,
        service_key="svc:neonatal",
        patient_key="pat:neonate_mateo",
        responsible_key="cnt:mama_quintero",
        booking_reason="Control del primer mes de vida",
    )
