from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.api.clinical_records.domain.pediatric_development import (
    PediatricDevelopmentAssessmentResponse,
    PediatricQuery,
    PediatricScreeningResponse,
)
from src.core.db import DAO
from src.core.schema import BaseModel

from .models import (
    PediatricDevelopmentAssessment,
    PediatricDevelopmentAssessmentHistory,
    PediatricScreening,
    PediatricScreeningHistory,
)


class PediatricDevelopmentDAO(
    DAO[
        PediatricDevelopmentAssessment,
        BaseModel,
        PediatricDevelopmentAssessmentResponse,
    ]
):
    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query: PediatricQuery,
    ) -> tuple[list[PediatricDevelopmentAssessment], int]:
        where: dict[str, object] = {
            "account_id": account_id,
            "patient_id": patient_id,
        }
        if not query.include_invalidated:
            where["record_status"] = "valid"
        return await self.get_multi(
            db,
            where=where,
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("assessed_at", True), ("id", False)],
        )

    async def valid_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[PediatricDevelopmentAssessment]:
        rows, _ = await self.get_multi(
            db,
            where={"account_id": account_id, "record_status": "valid"},
            ordering=[("patient_id", False), ("assessed_at", False), ("id", False)],
            shows=None,
        )
        return rows


class PediatricScreeningDAO(
    DAO[PediatricScreening, BaseModel, PediatricScreeningResponse]
):
    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query: PediatricQuery,
    ) -> tuple[list[PediatricScreening], int]:
        where: dict[str, object] = {
            "account_id": account_id,
            "patient_id": patient_id,
        }
        if not query.include_invalidated:
            where["record_status"] = "valid"
        return await self.get_multi(
            db,
            where=where,
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("screened_at", True), ("id", False)],
        )

    async def valid_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[PediatricScreening]:
        rows, _ = await self.get_multi(
            db,
            where={"account_id": account_id, "record_status": "valid"},
            ordering=[("patient_id", False), ("screened_at", False), ("id", False)],
            shows=None,
        )
        return rows


dao_pediatric_development = PediatricDevelopmentDAO(PediatricDevelopmentAssessment)
dao_pediatric_development_histories = DAO(PediatricDevelopmentAssessmentHistory)
dao_pediatric_screenings = PediatricScreeningDAO(PediatricScreening)
dao_pediatric_screening_histories = DAO(PediatricScreeningHistory)
