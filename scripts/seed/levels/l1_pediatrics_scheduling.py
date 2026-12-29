from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from ..engine import caracas_utc, iso_utc

if TYPE_CHECKING:
    from ..engine import SeedContext


def build_pediatrics_level_1(ctx: SeedContext) -> None:
    """Level 1 (Pediatrics): Pediatric services, offers, weekly schedule, exception, and blocks."""
    services = [
        ("svc:well_child", "Control de niño sano", 30, True),
        ("svc:pediatric_consult", "Consulta pediátrica general", 30, True),
        ("svc:neonatal", "Control neonatal / recién nacido", 45, True),
        ("svc:vaccination", "Vacunación y evaluación breve", 15, True),
        (
            "svc:school_cert_inactive",
            "Evaluación deportiva escolar (descontinuado)",
            20,
            False,
        ),
    ]

    for key, name, duration, active in services:
        svc_id = ctx.entity_id(key)
        ctx.add_op(
            level=1,
            actor="owner",
            action="CreateService",
            entity_key=svc_id,
            payload={
                "professionalId": str(ctx.professional_id),
                "name": name,
                "defaultDurationMinutes": duration,
            },
            expected_version=0,
            op_key=f"l1:ped:create_{key}",
        )
        offer_key = {"professionalId": ctx.professional_id, "serviceId": svc_id}
        ctx.add_op(
            level=1,
            actor="owner",
            action="OfferService",
            entity_key=offer_key,
            payload={},
            expected_version=0,
            op_key=f"l1:ped:offer_{key}",
        )
        if not active:
            ctx.add_op(
                level=1,
                actor="owner",
                action="SetServiceOfferStatus",
                entity_key=offer_key,
                payload={"status": "inactive"},
                expected_version=1,
                op_key=f"l1:ped:deactivate_offer_{key}",
            )
            ctx.add_op(
                level=1,
                actor="owner",
                action="SetServiceStatus",
                entity_key=svc_id,
                payload={"status": "inactive"},
                expected_version=1,
                op_key=f"l1:ped:deactivate_{key}",
            )

    valid_from = (ctx.base_date - timedelta(days=45)).isoformat()
    for iso_weekday in range(1, 6):
        ctx.add_op(
            level=1,
            actor="owner",
            action="CreateScheduleRule",
            entity_key=ctx.entity_id(f"rule:ped_w{iso_weekday}_am"),
            payload={
                "professionalId": str(ctx.professional_id),
                "isoWeekday": iso_weekday,
                "localStartMinute": 480,
                "localEndMinute": 720,
                "validFrom": valid_from,
            },
            expected_version=0,
            op_key=f"l1:ped:rule_w{iso_weekday}_am",
        )
        ctx.add_op(
            level=1,
            actor="owner",
            action="CreateScheduleRule",
            entity_key=ctx.entity_id(f"rule:ped_w{iso_weekday}_pm"),
            payload={
                "professionalId": str(ctx.professional_id),
                "isoWeekday": iso_weekday,
                "localStartMinute": 840,
                "localEndMinute": 1050,
                "validFrom": valid_from,
            },
            expected_version=0,
            op_key=f"l1:ped:rule_w{iso_weekday}_pm",
        )

    ctx.add_op(
        level=1,
        actor="owner",
        action="CreateScheduleRule",
        entity_key=ctx.entity_id("rule:ped_w6_am"),
        payload={
            "professionalId": str(ctx.professional_id),
            "isoWeekday": 6,
            "localStartMinute": 480,
            "localEndMinute": 720,
            "validFrom": valid_from,
        },
        expected_version=0,
        op_key="l1:ped:rule_w6_am",
    )

    ctx.add_op(
        level=1,
        actor="owner",
        action="CreateScheduleException",
        entity_key=ctx.entity_id("exc:ped_continuous_day"),
        payload={
            "professionalId": str(ctx.professional_id),
            "localDate": ctx.dates.exception_day.isoformat(),
            "kind": "replacement",
            "localStartMinute": 540,
            "localEndMinute": 840,
        },
        expected_version=0,
        op_key="l1:ped:exception_continuous_day",
    )

    ctx.add_op(
        level=1,
        actor="owner",
        action="CreateScheduleBlock",
        entity_key=ctx.entity_id("blk:ped_admin"),
        payload={
            "professionalId": str(ctx.professional_id),
            "accountId": str(ctx.account_id),
            "startsAt": iso_utc(
                caracas_utc(ctx.dates.admin_block_day, 10, 0, ctx.tz_name)
            ),
            "endsAt": iso_utc(
                caracas_utc(ctx.dates.admin_block_day, 11, 0, ctx.tz_name)
            ),
            "reasonCode": "administrative",
        },
        expected_version=0,
        op_key="l1:ped:block_admin",
    )

    ctx.add_op(
        level=1,
        actor="owner",
        action="CreateScheduleBlock",
        entity_key=ctx.entity_id("blk:ped_vacation"),
        payload={
            "professionalId": str(ctx.professional_id),
            "accountId": None,
            "startsAt": iso_utc(caracas_utc(ctx.dates.vacation_day, 8, 0, ctx.tz_name)),
            "endsAt": iso_utc(caracas_utc(ctx.dates.vacation_day, 18, 0, ctx.tz_name)),
            "reasonCode": "vacation",
        },
        expected_version=0,
        op_key="l1:ped:block_vacation",
    )
