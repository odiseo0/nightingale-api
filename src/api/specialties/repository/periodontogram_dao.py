from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import DAO
from src.core.schema import BaseModel

from .models import (
    DentalPeriodontalChart,
    DentalPeriodontalChartHistory,
    DentalPeriodontalSite,
    DentalPeriodontalTooth,
)


class DentalPeriodontalChartDAO(DAO[DentalPeriodontalChart, BaseModel, BaseModel]):
    async def page(self, db: AsyncSession, account_id: UUID, patient_id: UUID, query):
        statement = select(self.model).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
        )

        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.charted_at.desc(), self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows), total

    async def valid_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[DentalPeriodontalChart]:
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id,
                self.model.record_status == "valid",
            )
        )

        return list(rows)


class DentalPeriodontalToothDAO(DAO[DentalPeriodontalTooth, BaseModel, BaseModel]):
    async def for_chart_version(
        self,
        db: AsyncSession,
        account_id: UUID,
        chart_id: UUID,
        chart_version: int,
    ) -> list[DentalPeriodontalTooth]:
        rows = await db.scalars(
            select(self.model)
            .where(
                self.model.account_id == account_id,
                self.model.chart_id == chart_id,
                self.model.chart_version == chart_version,
            )
            .order_by(self.model.tooth_fdi)
        )

        return list(rows)

    async def for_chart_versions(
        self,
        db: AsyncSession,
        account_id: UUID,
        versions: Sequence[tuple[UUID, int]],
    ) -> dict[tuple[UUID, int], list[DentalPeriodontalTooth]]:
        if not versions:
            return {}

        rows = await db.scalars(
            select(self.model)
            .where(
                self.model.account_id == account_id,
                tuple_(self.model.chart_id, self.model.chart_version).in_(versions),
            )
            .order_by(
                self.model.chart_id, self.model.chart_version, self.model.tooth_fdi
            )
        )
        grouped: dict[tuple[UUID, int], list[DentalPeriodontalTooth]] = {}
        for row in rows:
            grouped.setdefault((row.chart_id, row.chart_version), []).append(row)

        return grouped


class DentalPeriodontalSiteDAO(DAO[DentalPeriodontalSite, BaseModel, BaseModel]):
    async def for_tooth_ids(
        self, db: AsyncSession, tooth_ids: list[UUID]
    ) -> list[DentalPeriodontalSite]:
        if not tooth_ids:
            return []

        rows = await db.scalars(
            select(self.model).where(self.model.tooth_record_id.in_(tooth_ids))
        )

        return list(rows)


dao_periodontal_charts = DentalPeriodontalChartDAO(DentalPeriodontalChart)
dao_periodontal_chart_histories = DAO(DentalPeriodontalChartHistory)
dao_periodontal_teeth = DentalPeriodontalToothDAO(DentalPeriodontalTooth)
dao_periodontal_sites = DentalPeriodontalSiteDAO(DentalPeriodontalSite)
