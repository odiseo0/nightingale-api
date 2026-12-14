from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import DAO
from src.core.schema import BaseModel

from .models import (
    CarePlan,
    CarePlanAction,
    CarePlanActionHistory,
    CarePlanGoal,
    CarePlanGoalHistory,
    CarePlanHistory,
    CarePlanReview,
    CarePlanReviewHistory,
)


class CarePlanDAO(DAO[CarePlan, BaseModel, BaseModel]):
    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query,
    ) -> tuple[list[CarePlan], int]:
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.patient_id == patient_id
        )

        if query.plan_status is not None:
            statement = statement.where(self.model.plan_status == query.plan_status)

        if query.treatment_phase is not None:
            statement = statement.where(
                self.model.treatment_phase == query.treatment_phase
            )

        if query.clinical_lifecycle_status is not None:
            statement = statement.where(
                self.model.clinical_lifecycle_status
                == query.clinical_lifecycle_status
            )

        if query.alternative_group_id is not None:
            statement = statement.where(
                self.model.alternative_group_id == query.alternative_group_id
            )

        if query.only_overdue_provisionals:
            statement = statement.where(
                self.model.clinical_lifecycle_status == "in_progress_provisional",
                self.model.provisional_due_date.is_not(None),
            )

        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.date_added, self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows)

    async def has_alternative_label_conflict(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        alternative_group_id: UUID,
        alternative_label: str,
        *,
        exclude_id: UUID | None = None,
    ) -> bool:
        statement = select(self.model.id).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
            self.model.alternative_group_id == alternative_group_id,
            self.model.alternative_label == alternative_label,
            self.model.record_status == "valid",
        )
        if exclude_id is not None:
            statement = statement.where(self.model.id != exclude_id)
        return await db.scalar(statement) is not None

    async def has_selected_alternative_conflict(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        alternative_group_id: UUID,
        *,
        exclude_id: UUID | None = None,
    ) -> bool:
        statement = select(self.model.id).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
            self.model.alternative_group_id == alternative_group_id,
            self.model.is_selected_alternative.is_(True),
            self.model.record_status == "valid",
        )
        if exclude_id is not None:
            statement = statement.where(self.model.id != exclude_id)
        return await db.scalar(statement) is not None, total

    async def valid_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[CarePlan]:
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id, self.model.record_status == "valid"
            )
        )

        return list(rows)

    async def has_alternative_label_conflict(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        alternative_group_id: UUID,
        alternative_label: str,
        *,
        exclude_id: UUID | None = None,
    ) -> bool:
        statement = select(self.model.id).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
            self.model.alternative_group_id == alternative_group_id,
            self.model.alternative_label == alternative_label,
            self.model.record_status == "valid",
        )
        if exclude_id is not None:
            statement = statement.where(self.model.id != exclude_id)
        return await db.scalar(statement) is not None

    async def has_selected_alternative_conflict(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        alternative_group_id: UUID,
        *,
        exclude_id: UUID | None = None,
    ) -> bool:
        statement = select(self.model.id).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
            self.model.alternative_group_id == alternative_group_id,
            self.model.is_selected_alternative.is_(True),
            self.model.record_status == "valid",
        )
        if exclude_id is not None:
            statement = statement.where(self.model.id != exclude_id)
        return await db.scalar(statement) is not None


dao_care_plans = CarePlanDAO(CarePlan)
dao_care_plan_histories = DAO(CarePlanHistory)
dao_care_plan_goals = DAO(CarePlanGoal)
dao_care_plan_goal_histories = DAO(CarePlanGoalHistory)
dao_care_plan_actions = DAO(CarePlanAction)
dao_care_plan_action_histories = DAO(CarePlanActionHistory)
dao_care_plan_reviews = DAO(CarePlanReview)
dao_care_plan_review_histories = DAO(CarePlanReviewHistory)
