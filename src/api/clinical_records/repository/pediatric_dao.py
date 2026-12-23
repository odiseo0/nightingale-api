from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.api.clinical_records.domain.pediatric_adolescent import (
    PediatricAdolescentAssessmentResponse,
)
from src.api.clinical_records.domain.pediatric_development import (
    PediatricDevelopmentAssessmentResponse,
    PediatricQuery,
    PediatricScreeningResponse,
)
from src.api.clinical_records.domain.pediatric_physical_exam import (
    PediatricPhysicalExamResponse,
)
from src.core.db import DAO
from src.core.schema import BaseModel
from src.core.utils.utils import EmptyType

from .models import (
    PediatricAdolescentAssessment,
    PediatricAdolescentAssessmentHistory,
    PediatricDevelopmentAssessment,
    PediatricDevelopmentAssessmentHistory,
    PediatricPhysicalExam,
    PediatricPhysicalExamHistory,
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
            ordering=None,
            shows=None,
            include_total=False,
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
            ordering=None,
            shows=None,
            include_total=False,
        )
        return rows


class PediatricPhysicalExamDAO(
    DAO[PediatricPhysicalExam, BaseModel, PediatricPhysicalExamResponse]
):
    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query: PediatricQuery,
    ) -> tuple[list[PediatricPhysicalExam], int]:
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
            ordering=[("examined_at", True), ("id", False)],
        )

    async def active_for_encounter(
        self, db: AsyncSession, account_id: UUID, encounter_id: UUID
    ) -> PediatricPhysicalExam | EmptyType:
        return await self.get_by(
            db,
            where={
                "account_id": account_id,
                "encounter_id": encounter_id,
                "record_status": "valid",
            },
            execution_options={"populate_existing": True},
        )

    async def valid_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[PediatricPhysicalExam]:
        rows, _ = await self.get_multi(
            db,
            where={"account_id": account_id, "record_status": "valid"},
            ordering=None,
            shows=None,
            include_total=False,
        )
        return rows


class PediatricAdolescentDAO(
    DAO[
        PediatricAdolescentAssessment,
        BaseModel,
        PediatricAdolescentAssessmentResponse,
    ]
):
    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query: PediatricQuery,
        *,
        include_confidential: bool = False,
    ) -> tuple[list[PediatricAdolescentAssessment], int]:
        where: dict[str, object] = {
            "account_id": account_id,
            "patient_id": patient_id,
        }
        if not query.include_invalidated:
            where["record_status"] = "valid"
        if not include_confidential:
            where["is_confidential"] = False
        return await self.get_multi(
            db,
            where=where,
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("assessed_at", True), ("id", False)],
        )

    async def valid_snapshot(
        self,
        db: AsyncSession,
        account_id: UUID,
        *,
        include_confidential: bool = False,
    ) -> list[PediatricAdolescentAssessment]:
        where: dict[str, object] = {
            "account_id": account_id,
            "record_status": "valid",
        }
        if not include_confidential:
            where["is_confidential"] = False
        rows, _ = await self.get_multi(
            db,
            where=where,
            ordering=None,
            shows=None,
            include_total=False,
        )
        return rows


dao_pediatric_development = PediatricDevelopmentDAO(PediatricDevelopmentAssessment)
dao_pediatric_development_histories = DAO(PediatricDevelopmentAssessmentHistory)
dao_pediatric_screenings = PediatricScreeningDAO(PediatricScreening)
dao_pediatric_screening_histories = DAO(PediatricScreeningHistory)
dao_pediatric_physical_exams = PediatricPhysicalExamDAO(PediatricPhysicalExam)
dao_pediatric_physical_exam_histories = DAO(PediatricPhysicalExamHistory)
dao_pediatric_adolescent = PediatricAdolescentDAO(PediatricAdolescentAssessment)
dao_pediatric_adolescent_histories = DAO(PediatricAdolescentAssessmentHistory)
