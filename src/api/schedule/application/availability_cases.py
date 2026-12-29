from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.api.accounts.application.management_cases import account_professional
from src.api.accounts.domain.accounts import AccountContext
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.schedule.application.schedule_cases import weekly_intervals
from src.api.schedule.domain.schedule import (
    AbsoluteInterval,
    MinuteInterval,
    ScheduleRuleResponse,
)
from src.api.schedule.repository.dao import dao_blocks, dao_exceptions, dao_rules
from src.core import Err, Ok, Result

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.api.schedule.repository.models import ScheduleException


def local_instant(day: date, minute: int, zone: ZoneInfo) -> datetime:
    """Require one UTC instant; never choose an offset for a gap or a fold."""
    local = datetime.combine(day, time()) + timedelta(minutes=minute)
    candidates = set()

    # fold and round-trip validation use the standard library's IANA rules.
    # https://docs.python.org/3.15/library/zoneinfo.html#using-zoneinfo
    for fold in (0, 1):
        candidate = local.replace(tzinfo=zone, fold=fold).astimezone(UTC)

        if candidate.astimezone(zone).replace(tzinfo=None) == local:
            candidates.add(candidate)

    if len(candidates) != 1:
        raise ValueError("La hora local requiere una resolución explícita")

    return candidates.pop()


def free_intervals(
    opened: list[AbsoluteInterval],
    busy: list[AbsoluteInterval],
    start: datetime,
    end: datetime,
    duration_minutes: int,
) -> list[AbsoluteInterval]:
    """Return maximal free ranges; an interval query does not reserve them."""
    merged: list[tuple[datetime, datetime]] = []

    for interval in sorted(opened, key=lambda item: item.starts_at):
        left, right = max(start, interval.starts_at), min(end, interval.ends_at)

        if left >= right:
            continue

        if merged and left <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], right))
        else:
            merged.append((left, right))

    for interval in sorted(busy, key=lambda item: item.starts_at):
        remaining: list[tuple[datetime, datetime]] = []

        for left, right in merged:
            if interval.ends_at <= left or right <= interval.starts_at:
                remaining.append((left, right))
                continue

            if left < interval.starts_at:
                remaining.append((left, interval.starts_at))

            if interval.ends_at < right:
                remaining.append((interval.ends_at, right))

        merged = remaining

    result = []

    for left, right in merged:
        rounded_start = left.replace(second=0, microsecond=0)

        if rounded_start < left:
            rounded_start += timedelta(minutes=1)

        rounded_end = right.replace(second=0, microsecond=0)

        if rounded_end - rounded_start >= timedelta(minutes=duration_minutes):
            result.append(
                AbsoluteInterval(starts_at=rounded_start, ends_at=rounded_end)
            )

    return result


def _compute_available_from_loaded(
    zone: ZoneInfo,
    start: datetime,
    end: datetime,
    duration_minutes: int,
    rules: list[ScheduleRuleResponse],
    exceptions_by_date: dict[date, ScheduleException],
    busy: list[AbsoluteInterval],
    occupied: Sequence[AbsoluteInterval] = (),
) -> list[AbsoluteInterval]:
    day = start.astimezone(zone).date()
    last = (end - timedelta(microseconds=1)).astimezone(zone).date()
    opened: list[AbsoluteInterval] = []

    while day <= last:
        intervals = weekly_intervals(rules, day)
        exception = exceptions_by_date.get(day)
        if exception is not None and exception.status == "active":
            intervals = []
            if (
                exception.kind == "replacement"
                and exception.local_start_minute is not None
                and exception.local_end_minute is not None
            ):
                intervals = [
                    MinuteInterval(
                        local_start_minute=exception.local_start_minute,
                        local_end_minute=exception.local_end_minute,
                    )
                ]

        for interval in intervals:
            opened.append(
                AbsoluteInterval(
                    starts_at=local_instant(day, interval.local_start_minute, zone),
                    ends_at=local_instant(day, interval.local_end_minute, zone),
                )
            )

        if day == last:
            break

        day += timedelta(days=1)

    return free_intervals(opened, busy + list(occupied), start, end, duration_minutes)


async def available_schedule(
    db: AsyncSession,
    context: AccountContext,
    professional_id: UUID,
    start: datetime,
    end: datetime,
    duration_minutes: int,
    *,
    occupied: tuple[AbsoluteInterval, ...] = (),
) -> Result[
    list[AbsoluteInterval], AccessDenied | AccountObjectNotFound | AccountRuleError
]:
    """T22 must read real occupancy under the professional lock for acceptance."""
    scope = await account_professional(db, context, professional_id)
    if isinstance(scope, Err):
        return scope
    if context.account.status != "active":
        return Err(AccessDenied())
    if (
        start.tzinfo is None
        or start.utcoffset() is None
        or end.tzinfo is None
        or end.utcoffset() is None
    ):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    try:
        zone = ZoneInfo(context.account.time_zone)
        start_day = start.astimezone(zone).date()
        last_day = (end - timedelta(microseconds=1)).astimezone(zone).date()
    except ValueError, OverflowError, ZoneInfoNotFoundError:
        return Err(AccountRuleError("VALIDATION_ERROR"))

    rule_rows = await dao_rules.for_professional(
        db, context.account.id, professional_id
    )
    rules = [ScheduleRuleResponse.model_validate(row) for row in rule_rows]
    exceptions_by_date = await dao_exceptions.for_date_range(
        db, context.account.id, professional_id, start_day, last_day
    )
    block_rows = await dao_blocks.overlapping(
        db, context.account.id, professional_id, start, end
    )
    busy = [
        AbsoluteInterval(starts_at=row.starts_at, ends_at=row.ends_at)
        for row in block_rows
    ]

    try:
        result = _compute_available_from_loaded(
            zone, start, end, duration_minutes, rules, exceptions_by_date, busy, occupied
        )
    except ValueError, OverflowError:
        return Err(AccountRuleError("VALIDATION_ERROR"))

    return Ok(result)


async def check_commitments_available(
    db: AsyncSession,
    context: AccountContext,
    professional_id: UUID,
    commitments: Sequence[tuple[datetime, datetime]],
) -> Result[bool, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    """Validate many appointment intervals for one professional in 4 queries total."""
    if not commitments:
        return Ok(True)

    scope = await account_professional(db, context, professional_id)
    if isinstance(scope, Err):
        return scope
    if context.account.status != "active":
        return Err(AccessDenied())

    if any(
        dt.tzinfo is None or dt.utcoffset() is None
        for pair in commitments
        for dt in pair
    ):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    min_start = min(start for start, _ in commitments)
    max_end = max(end for _, end in commitments)

    try:
        zone = ZoneInfo(context.account.time_zone)
        min_day = min_start.astimezone(zone).date()
        max_day = (max_end - timedelta(microseconds=1)).astimezone(zone).date()
    except ValueError, OverflowError, ZoneInfoNotFoundError:
        return Err(AccountRuleError("VALIDATION_ERROR"))

    rule_rows = await dao_rules.for_professional(
        db, context.account.id, professional_id
    )
    rules = [ScheduleRuleResponse.model_validate(row) for row in rule_rows]
    exceptions_by_date = await dao_exceptions.for_date_range(
        db, context.account.id, professional_id, min_day, max_day
    )
    block_rows = await dao_blocks.overlapping(
        db, context.account.id, professional_id, min_start, max_end
    )
    busy = [
        AbsoluteInterval(starts_at=row.starts_at, ends_at=row.ends_at)
        for row in block_rows
    ]

    try:
        for start, end in commitments:
            duration = int((end - start).total_seconds() // 60)
            if not _compute_available_from_loaded(
                zone, start, end, duration, rules, exceptions_by_date, busy
            ):
                return Ok(False)
    except ValueError, OverflowError:
        return Err(AccountRuleError("VALIDATION_ERROR"))

    return Ok(True)
