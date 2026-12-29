from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import AccountContext
from src.api.care_plans.application.plan_cases import (
    action_response,
    goal_response,
    plan_response,
    review_response,
)
from src.api.care_plans.domain.goals import (
    CarePlanActionResponse,
    CarePlanGoalResponse,
    CarePlanReviewResponse,
)
from src.api.care_plans.domain.plans import CarePlanResponse
from src.api.care_plans.repository.dao import (
    dao_care_plan_actions,
    dao_care_plan_goals,
    dao_care_plan_reviews,
    dao_care_plans,
)
from src.api.sync.domain.downloads import SyncItem

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def snapshot_care_plans(
    db: AsyncSession, context: AccountContext
) -> list[SyncItem]:
    account_id = context.account.id
    plans = await dao_care_plans.valid_snapshot(db, account_id)
    if not plans:
        return []

    plan_ids = [plan.id for plan in plans]
    goals_by_plan = await dao_care_plan_goals.valid_for_plans(db, account_id, plan_ids)
    actions_by_plan = await dao_care_plan_actions.valid_for_plans(
        db, account_id, plan_ids
    )
    reviews_by_plan = await dao_care_plan_reviews.valid_for_plans(
        db, account_id, plan_ids
    )
    items: list[SyncItem] = []

    for plan in plans:
        state = plan_response(plan)
        items.append(
            SyncItem(
                entity_type="care_plan",
                entity_key=plan.id,
                entity_version=plan.version,
                state=state,
            )
        )
        for goal in goals_by_plan.get(plan.id, ()):
            items.append(
                SyncItem(
                    entity_type="care_plan_goal",
                    entity_key=goal.id,
                    entity_version=goal.version,
                    state=goal_response(goal),
                )
            )
        for action in actions_by_plan.get(plan.id, ()):
            items.append(
                SyncItem(
                    entity_type="care_plan_action",
                    entity_key=action.id,
                    entity_version=action.version,
                    state=action_response(action),
                )
            )
        for review in reviews_by_plan.get(plan.id, ()):
            items.append(
                SyncItem(
                    entity_type="care_plan_review",
                    entity_key=review.id,
                    entity_version=review.version,
                    state=review_response(review),
                )
            )

    return items


async def export_patient_care_plans(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    *,
    include_entered_in_error: bool = False,
) -> tuple[
    list[CarePlanResponse],
    list[CarePlanGoalResponse],
    list[CarePlanActionResponse],
    list[CarePlanReviewResponse],
]:
    where: dict[str, object] = {"account_id": account_id, "patient_id": patient_id}
    if not include_entered_in_error:
        where["record_status"] = "valid"
    plans, _ = await dao_care_plans.get_multi(
        db, where=where, ordering=[("id", False)], shows=None, include_total=False
    )
    if not plans:
        return [], [], [], []
    plan_ids = [plan.id for plan in plans]
    child_where: dict[str, object] = {"account_id": account_id, "plan_id": plan_ids}
    if not include_entered_in_error:
        child_where["record_status"] = "valid"
    goals, _ = await dao_care_plan_goals.get_multi(
        db, where=child_where, ordering=[("id", False)], shows=None, include_total=False
    )
    actions, _ = await dao_care_plan_actions.get_multi(
        db, where=child_where, ordering=[("id", False)], shows=None, include_total=False
    )
    reviews, _ = await dao_care_plan_reviews.get_multi(
        db, where=child_where, ordering=[("id", False)], shows=None, include_total=False
    )
    return (
        [plan_response(row) for row in plans],
        [goal_response(row) for row in goals],
        [action_response(row) for row in actions],
        [review_response(row) for row in reviews],
    )
