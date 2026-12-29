from datetime import datetime
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.appointments.domain.appointments import AppointmentQuery
from src.core.db import DAO
from src.core.db.dao import catch_sqlalchemy_exception
from src.core.schema import BaseModel
from src.core.utils.utils import datetime_now

from .models import Appointment, AppointmentHistory


class AppointmentDAO(DAO[Appointment, BaseModel, BaseModel]):
    async def server_time(self, db: AsyncSession) -> datetime:
        return datetime_now()

    async def revise(
        self,
        db: AsyncSession,
        row: Appointment,
        values: dict[str, object],
        now: datetime,
    ) -> Appointment:
        return await self.update(
            db,
            row.id,
            {**values, "version": row.version + 1, "date_updated": now},
            commit=False,
        )

    async def has_live_overlap(
        self,
        db: AsyncSession,
        professional_id: UUID,
        start: datetime,
        end: datetime,
        account_id: UUID | None,
    ) -> bool:
        statement = select(self.model.id).where(
            self.model.professional_id == professional_id,
            self.model.status.in_(("scheduled", "confirmed")),
            self.model.starts_at < end,
            start < self.model.ends_at,
        )

        if account_id is not None:
            statement = statement.where(self.model.account_id == account_id)

        return await db.scalar(statement.limit(1)) is not None

    async def occupancy(
        self,
        db: AsyncSession,
        professional_id: UUID,
        start: datetime,
        end: datetime,
        excluding: UUID | None = None,
    ) -> list[Appointment]:
        statement = select(self.model).where(
            self.model.professional_id == professional_id,
            self.model.status != "cancelled",
            self.model.starts_at < end,
            start < self.model.ends_at,
        )

        if excluding is not None:
            statement = statement.where(self.model.id != excluding)

        return list(
            (
                await db.scalars(statement.execution_options(populate_existing=True))
            ).all()
        )

    async def commitments(
        self, db: AsyncSession, account_id: UUID
    ) -> list[Appointment]:
        statement = select(self.model).where(
            self.model.status.in_(("scheduled", "confirmed")),
            self.model.account_id == account_id,
        )

        return list(
            (
                await db.scalars(
                    statement.order_by(self.model.id).execution_options(
                        populate_existing=True
                    )
                )
            ).all()
        )

    async def page(
        self, db: AsyncSession, account_id: UUID, query: AppointmentQuery
    ) -> tuple[list[Appointment], int]:
        statement = select(self.model).where(
            self.model.account_id == account_id,
            self.model.starts_at < query.until,
            query.from_ < self.model.ends_at,
        )

        for name in (
            "professional_id",
            "service_id",
            "patient_id",
            "status",
            "arrival_status",
        ):
            value = getattr(query, name)

            if value is not None:
                statement = statement.where(getattr(self.model, name) == value)

        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(self.model.starts_at, self.model.id),
            offset=(query.page - 1) * query.shows,
            limit=query.shows,
        )

    async def in_window(
        self,
        db: AsyncSession,
        account_id: UUID,
        starts_at: datetime,
        ends_at: datetime,
    ) -> list[Appointment]:
        rows = await db.scalars(
            select(self.model)
            .where(
                self.model.account_id == account_id,
                self.model.starts_at < ends_at,
                starts_at < self.model.ends_at,
            )
            .order_by(self.model.starts_at, self.model.id)
        )
        return list(rows.all())


class AppointmentHistoryDAO(DAO[AppointmentHistory, BaseModel, BaseModel]):
    async def for_appointments(
        self,
        db: AsyncSession,
        account_id: UUID,
        appointment_ids: list[UUID],
    ) -> list[AppointmentHistory]:
        if not appointment_ids:
            return []

        rows = await db.scalars(
            select(self.model)
            .where(
                self.model.account_id == account_id,
                self.model.appointment_id.in_(appointment_ids),
            )
            .order_by(self.model.appointment_id, self.model.version)
        )

        return list(rows.all())

    async def append(
        self, db: AsyncSession, values: dict[str, object]
    ) -> AppointmentHistory:
        with catch_sqlalchemy_exception():
            return (
                await db.scalars(
                    insert(self.model).values(**values).returning(self.model)
                )
            ).one()


dao_appointments = AppointmentDAO(Appointment)
dao_histories = AppointmentHistoryDAO(AppointmentHistory)
