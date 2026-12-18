from collections.abc import Sequence
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.care_plans.domain.plans import is_provisional_overdue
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
        *,
        today: date | None = None,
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

        if query.only_overdue_provisionals and today is not None:
            candidates = list(
                await db.scalars(
                    statement.order_by(self.model.date_added, self.model.id)
                )
            )
            overdue = [
                row
                for row in candidates
                if is_provisional_overdue(
                    row.clinical_lifecycle_status,
                    row.provisional_due_date,
                    today,
                )
            ]
            start = (query.page - 1) * query.shows
            return overdue[start : start + query.shows], len(overdue)

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.date_added, self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows), total

    async def valid_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[CarePlan]:
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id, self.model.record_status == "valid"
            )
        )

        return list(rows)

    async def valid_provisionals_for_patient(
        self, db: AsyncSession, account_id: UUID, patient_id: UUID
    ) -> list[CarePlan]:
        rows = await db.scalars(
            select(self.model)
            .where(
                self.model.account_id == account_id,
                self.model.patient_id == patient_id,
                self.model.record_status == "valid",
                self.model.plan_status == "active",
                self.model.clinical_lifecycle_status == "in_progress_provisional",
                self.model.provisional_due_date.is_not(None),
            )
            .order_by(self.model.date_added, self.model.id)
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


class CarePlanGoalDAO(DAO[CarePlanGoal, BaseModel, BaseModel]):
    async def valid_for_plans(
        self, db: AsyncSession, account_id: UUID, plan_ids: Sequence[UUID]
    ) -> dict[UUID, list[CarePlanGoal]]:
        if not plan_ids:
            return {}

        rows = await db.scalars(
            select(self.model)
            .where(
                self.model.account_id == account_id,
                self.model.plan_id.in_(plan_ids),
                self.model.record_status == "valid",
            )
            .order_by(self.model.plan_id, self.model.date_added, self.model.id)
        )
        grouped: dict[UUID, list[CarePlanGoal]] = {}
        for row in rows:
            grouped.setdefault(row.plan_id, []).append(row)

        return grouped


class CarePlanActionDAO(DAO[CarePlanAction, BaseModel, BaseModel]):
    async def valid_for_plans(
        self, db: AsyncSession, account_id: UUID, plan_ids: Sequence[UUID]
    ) -> dict[UUID, list[CarePlanAction]]:
        if not plan_ids:
            return {}

        rows = await db.scalars(
            select(self.model)
            .where(
                self.model.account_id == account_id,
                self.model.plan_id.in_(plan_ids),
                self.model.record_status == "valid",
            )
            .order_by(self.model.plan_id, self.model.date_added, self.model.id)
        )
        grouped: dict[UUID, list[CarePlanAction]] = {}
        for row in rows:
            grouped.setdefault(row.plan_id, []).append(row)

        return grouped


class CarePlanReviewDAO(DAO[CarePlanReview, BaseModel, BaseModel]):
    async def valid_for_plans(
        self, db: AsyncSession, account_id: UUID, plan_ids: Sequence[UUID]
    ) -> dict[UUID, list[CarePlanReview]]:
        if not plan_ids:
            return {}

        rows = await db.scalars(
            select(self.model)
            .where(
                self.model.account_id == account_id,
                self.model.plan_id.in_(plan_ids),
                self.model.record_status == "valid",
            )
            .order_by(self.model.plan_id, self.model.date_added, self.model.id)
        )
        grouped: dict[UUID, list[CarePlanReview]] = {}
        for row in rows:
            grouped.setdefault(row.plan_id, []).append(row)

        return grouped


dao_care_plans = CarePlanDAO(CarePlan)
dao_care_plan_histories = DAO(CarePlanHistory)
dao_care_plan_goals = CarePlanGoalDAO(CarePlanGoal)
dao_care_plan_goal_histories = DAO(CarePlanGoalHistory)
dao_care_plan_actions = CarePlanActionDAO(CarePlanAction)
dao_care_plan_action_histories = DAO(CarePlanActionHistory)
dao_care_plan_reviews = CarePlanReviewDAO(CarePlanReview)
dao_care_plan_review_histories = DAO(CarePlanReviewHistory)
