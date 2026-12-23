from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import DAO
from src.core.schema import BaseModel

from .models import (
    PediatricDentalPreventiveRecord,
    PediatricDentalPreventiveRecordHistory,
)


class PediatricDentalPreventiveDAO(
    DAO[PediatricDentalPreventiveRecord, BaseModel, BaseModel]
):
    async def page(self, db: AsyncSession, account_id: UUID, patient_id: UUID, query):
        statement = select(self.model).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
        )

        if query.caries_risk_level is not None:
            statement = statement.where(
                self.model.caries_risk_level == query.caries_risk_level
            )

        if query.eruption_stage is not None:
            statement = statement.where(
                self.model.eruption_stage == query.eruption_stage
            )

        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        total = await self.count(db, statement)
        # Parity rule #9 (AUD-41): match Rust (recorded_at DESC, record_id DESC).
        rows = await db.scalars(
            statement.order_by(self.model.recorded_at.desc(), self.model.id.desc())
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows), total

    async def valid_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[PediatricDentalPreventiveRecord]:
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id,
                self.model.record_status == "valid",
            )
        )

        return list(rows)


dao_pediatric_dental_preventive = PediatricDentalPreventiveDAO(
    PediatricDentalPreventiveRecord
)
dao_pediatric_dental_preventive_histories = DAO(
    PediatricDentalPreventiveRecordHistory
)
