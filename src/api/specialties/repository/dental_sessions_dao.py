from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import DAO
from src.core.schema import BaseModel

from .models import (
    DentalLabOrder,
    DentalLabOrderHistory,
    DentalSessionNote,
    DentalSessionNoteHistory,
)


class DentalSessionNoteDAO(DAO[DentalSessionNote, BaseModel, BaseModel]):
    async def page(self, db: AsyncSession, account_id: UUID, patient_id: UUID, query):
        statement = select(self.model).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
        )

        if query.branch is not None:
            statement = statement.where(self.model.branch == query.branch)

        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.session_at.desc(), self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows), total

    async def valid_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[DentalSessionNote]:
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id,
                self.model.record_status == "valid",
            )
        )

        return list(rows)


class DentalLabOrderDAO(DAO[DentalLabOrder, BaseModel, BaseModel]):
    async def page(self, db: AsyncSession, account_id: UUID, patient_id: UUID, query):
        statement = select(self.model).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
        )

        if query.order_status is not None:
            statement = statement.where(self.model.order_status == query.order_status)

        if query.clinical_stage is not None:
            statement = statement.where(
                self.model.clinical_stage == query.clinical_stage
            )

        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.date_added.desc(), self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows), total

    async def valid_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[DentalLabOrder]:
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id,
                self.model.record_status == "valid",
            )
        )

        return list(rows)


dao_dental_session_notes = DentalSessionNoteDAO(DentalSessionNote)
dao_dental_session_note_histories = DAO(DentalSessionNoteHistory)
dao_dental_lab_orders = DentalLabOrderDAO(DentalLabOrder)
dao_dental_lab_order_histories = DAO(DentalLabOrderHistory)
