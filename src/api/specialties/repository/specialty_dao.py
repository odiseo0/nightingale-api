from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import DAO
from src.core.schema import BaseModel

from .models import (
    DentalFinding,
    DentalFindingHistory,
    DentalTreatment,
    DentalTreatmentHistory,
)


class DentalFindingDAO(DAO[DentalFinding, BaseModel, BaseModel]):
    async def page(self, db: AsyncSession, account_id: UUID, patient_id: UUID, query):
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.patient_id == patient_id
        )

        if query.layer is not None:
            statement = statement.where(self.model.layer == query.layer)

        if query.tooth_fdi is not None:
            statement = statement.where(self.model.tooth_fdi == query.tooth_fdi)

        if query.finding_kind is not None:
            statement = statement.where(self.model.finding_kind == query.finding_kind)

        if query.finding_status is not None:
            statement = statement.where(
                self.model.finding_status == query.finding_status
            )

        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.tooth_fdi, self.model.surface, self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows), total

    async def valid_snapshot(self, db, account_id: UUID) -> list[DentalFinding]:
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id, self.model.record_status == "valid"
            )
        )

        return list(rows)

    async def has_active_duplicate(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        tooth_fdi: int,
        surface: str | None,
        finding_kind: str,
        layer: str = "active_finding",
        exclude_id: UUID | None = None,
    ) -> bool:
        statement = select(self.model.id).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
            self.model.layer == layer,
            self.model.tooth_fdi == tooth_fdi,
            self.model.finding_kind == finding_kind,
            self.model.finding_status == "active",
            self.model.record_status == "valid",
            self.model.surface.is_(None)
            if surface is None
            else self.model.surface == surface,
        )
        if exclude_id is not None:
            statement = statement.where(self.model.id != exclude_id)

        return await db.scalar(statement) is not None


class DentalTreatmentDAO(DAO[DentalTreatment, BaseModel, BaseModel]):
    async def for_finding(self, db, account_id: UUID, finding_id: UUID):
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id,
                self.model.finding_id == finding_id,
                self.model.record_status == "valid",
            )
        )

        return list(rows)

    async def valid_snapshot(self, db, account_id: UUID) -> list[DentalTreatment]:
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id, self.model.record_status == "valid"
            )
        )

        return list(rows)


dao_dental_findings = DentalFindingDAO(DentalFinding)
dao_dental_finding_histories = DAO(DentalFindingHistory)
dao_dental_treatments = DentalTreatmentDAO(DentalTreatment)
dao_dental_treatment_histories = DAO(DentalTreatmentHistory)
