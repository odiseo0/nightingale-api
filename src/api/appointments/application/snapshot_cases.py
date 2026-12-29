from __future__ import annotations

from typing import TYPE_CHECKING

from src.api.accounts.domain.accounts import AccountContext
from src.api.appointments.application.appointments_cases import (
    appointment_response,
    captured_histories,
)
from src.api.appointments.domain.appointments import (
    AppointmentBookingReasonResponse,
    AppointmentQuery,
    AppointmentResponse,
)
from src.api.appointments.repository.dao import dao_appointments
from src.api.sync.domain.downloads import SyncItem, SyncWindow
from src.core.db import is_bound_session

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


_DEFAULT_APPOINTMENT_PAGE = dao_appointments.page


async def snapshot_appointments(
    db: AsyncSession, context: AccountContext, window: SyncWindow
) -> list[SyncItem]:
    items: list[SyncItem] = []
    if (
        is_bound_session(db)
        and dao_appointments.page == _DEFAULT_APPOINTMENT_PAGE
    ):
        rows = await dao_appointments.in_window(
            db, context.account.id, window.starts_at, window.ends_at
        )
        states = [
            AppointmentResponse.model_validate(appointment_response(row))
            for row in rows
        ]
        histories = await captured_histories(db, states)

        for row, state in zip(rows, states, strict=True):
            history = histories[(state.id, state.version)]
            items.append(
                SyncItem(
                    entity_type="appointment",
                    entity_key=row.id,
                    entity_version=row.version,
                    state=state,
                )
            )
            items.append(
                SyncItem(
                    entity_type="appointment_history",
                    entity_key=row.id,
                    entity_version=row.version,
                    state=history,
                )
            )
            if row.booking_reason is not None and (
                context.owner
                or context.clinical_permissions.level("encounters") != "none"
            ):
                items.append(
                    SyncItem(
                        entity_type="appointment_booking_reason",
                        entity_key=row.id,
                        entity_version=row.version,
                        state=AppointmentBookingReasonResponse(
                            appointment_id=row.id,
                            account_id=row.account_id,
                            booking_reason=row.booking_reason,
                            version=row.version,
                        ),
                    )
                )
        return items

    page = 1

    while True:
        query = AppointmentQuery.model_validate(
            {
                "from": window.starts_at,
                "until": window.ends_at,
                "page": page,
                "shows": 500,
            }
        )
        rows, total = await dao_appointments.page(db, context.account.id, query)
        states = [
            AppointmentResponse.model_validate(appointment_response(row))
            for row in rows
        ]
        histories = await captured_histories(db, states)

        for row, state in zip(rows, states, strict=True):
            history = histories[(state.id, state.version)]
            items.append(
                SyncItem(
                    entity_type="appointment",
                    entity_key=row.id,
                    entity_version=row.version,
                    state=state,
                )
            )
            items.append(
                SyncItem(
                    entity_type="appointment_history",
                    entity_key=row.id,
                    entity_version=row.version,
                    state=history,
                )
            )
            if row.booking_reason is not None and (
                context.owner
                or context.clinical_permissions.level("encounters") != "none"
            ):
                items.append(
                    SyncItem(
                        entity_type="appointment_booking_reason",
                        entity_key=row.id,
                        entity_version=row.version,
                        state=AppointmentBookingReasonResponse(
                            appointment_id=row.id,
                            account_id=row.account_id,
                            booking_reason=row.booking_reason,
                            version=row.version,
                        ),
                    )
                )

        if page * query.shows >= total:
            break

        page += 1

    return items
