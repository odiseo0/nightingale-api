from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.ai_credits.repository.models import (
    AiCreditBalance,
    AiCreditLedger,
    AiCreditTopupEvidence,
    AiCreditTopupReport,
)
from src.core.db import DAO
from src.core.db.dao import catch_sqlalchemy_exception
from src.core.schema import BaseModel
from src.core.utils.utils import Empty, EmptyType


class AiCreditBalanceDAO(DAO[AiCreditBalance, BaseModel, BaseModel]):
    async def by_account(
        self, db: AsyncSession, account_id: UUID, *, for_update: bool = False
    ) -> AiCreditBalance | EmptyType:
        stmt = select(AiCreditBalance).where(AiCreditBalance.account_id == account_id)
        if for_update:
            stmt = stmt.with_for_update()
        row = await db.scalar(stmt.execution_options(populate_existing=True))
        return Empty if row is None else row

    async def ensure_and_lock(
        self, db: AsyncSession, account_id: UUID, now: datetime
    ) -> AiCreditBalance:
        """Atomically create the balance row if missing and acquire FOR UPDATE."""
        insert_stmt = (
            pg_insert(AiCreditBalance)
            .values(
                account_id=account_id,
                balance_micro_usd=0,
                reserved_micro_usd=0,
                total_credited_micro_usd=0,
                total_billed_micro_usd=0,
                version=1,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(index_elements=[AiCreditBalance.account_id])
        )
        with catch_sqlalchemy_exception():
            await db.execute(insert_stmt)
        stmt = (
            select(AiCreditBalance)
            .where(AiCreditBalance.account_id == account_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return (await db.execute(stmt)).scalar_one()

    async def update_balances(
        self,
        db: AsyncSession,
        account_id: UUID,
        *,
        balance_micro_usd: int,
        reserved_micro_usd: int,
        total_credited_micro_usd: int,
        total_billed_micro_usd: int,
        version: int,
        updated_at: datetime,
    ) -> AiCreditBalance:
        stmt = (
            update(AiCreditBalance)
            .where(AiCreditBalance.account_id == account_id)
            .values(
                balance_micro_usd=balance_micro_usd,
                reserved_micro_usd=reserved_micro_usd,
                total_credited_micro_usd=total_credited_micro_usd,
                total_billed_micro_usd=total_billed_micro_usd,
                version=version,
                updated_at=func.greatest(
                    updated_at,
                    AiCreditBalance.updated_at,
                    AiCreditBalance.created_at,
                ),
            )
            .returning(AiCreditBalance)
            .execution_options(populate_existing=True)
        )
        with catch_sqlalchemy_exception():
            return (await db.execute(stmt)).scalar_one()

    async def aggregate_totals(self, db: AsyncSession) -> tuple[int, int, int, int]:
        row = (
            await db.execute(
                select(
                    func.coalesce(func.sum(AiCreditBalance.balance_micro_usd), 0),
                    func.coalesce(func.sum(AiCreditBalance.reserved_micro_usd), 0),
                    func.coalesce(
                        func.sum(AiCreditBalance.total_credited_micro_usd), 0
                    ),
                    func.coalesce(func.sum(AiCreditBalance.total_billed_micro_usd), 0),
                )
            )
        ).one()
        return int(row[0]), int(row[1]), int(row[2]), int(row[3])


class AiCreditTopupReportDAO(DAO[AiCreditTopupReport, BaseModel, BaseModel]):
    async def insert_report(
        self, db: AsyncSession, values: dict[str, object]
    ) -> AiCreditTopupReport:
        return await self.create(db, commit=False, obj_in=values)

    async def for_account(
        self, db: AsyncSession, report_id: UUID, account_id: UUID, *, lock: bool = False
    ) -> AiCreditTopupReport | EmptyType:
        stmt = select(AiCreditTopupReport).where(
            AiCreditTopupReport.id == report_id,
            AiCreditTopupReport.account_id == account_id,
        )
        if lock:
            stmt = stmt.with_for_update()
        row = await db.scalar(stmt.execution_options(populate_existing=True))
        return Empty if row is None else row

    async def by_id_for_update(
        self, db: AsyncSession, report_id: UUID
    ) -> AiCreditTopupReport | EmptyType:
        stmt = (
            select(AiCreditTopupReport)
            .where(AiCreditTopupReport.id == report_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        row = await db.scalar(stmt)
        return Empty if row is None else row

    async def by_ids(
        self, db: AsyncSession, report_ids: list[UUID]
    ) -> dict[UUID, AiCreditTopupReport]:
        if not report_ids:
            return {}
        rows = await db.scalars(
            select(AiCreditTopupReport).where(AiCreditTopupReport.id.in_(report_ids))
        )
        return {row.id: row for row in rows}

    async def page_for_account(
        self,
        db: AsyncSession,
        account_id: UUID,
        status: str | None,
        page: int,
        shows: int,
    ) -> tuple[list[AiCreditTopupReport], int]:
        stmt = select(AiCreditTopupReport).where(
            AiCreditTopupReport.account_id == account_id
        )
        if status is not None:
            stmt = stmt.where(AiCreditTopupReport.status == status)
        total = await self.count(db, stmt)
        rows = await db.scalars(
            stmt.order_by(
                AiCreditTopupReport.created_at.desc(), AiCreditTopupReport.id.desc()
            )
            .offset((page - 1) * shows)
            .limit(shows)
        )
        return list(rows), total

    async def page_for_operator(
        self,
        db: AsyncSession,
        status: str | None,
        account_id: UUID | None,
        page: int,
        shows: int,
    ) -> tuple[list[AiCreditTopupReport], int]:
        stmt = select(AiCreditTopupReport)
        if status is not None:
            stmt = stmt.where(AiCreditTopupReport.status == status)
        if account_id is not None:
            stmt = stmt.where(AiCreditTopupReport.account_id == account_id)
        total = await self.count(db, stmt)
        rows = await db.scalars(
            stmt.order_by(AiCreditTopupReport.created_at, AiCreditTopupReport.id)
            .offset((page - 1) * shows)
            .limit(shows)
        )
        return list(rows), total

    async def mark_approved(
        self,
        db: AsyncSession,
        report_id: UUID,
        *,
        expected_version: int,
        review_operation_id: UUID,
        operator_id: UUID,
        verified_paid_on: date,
        verified_amount: Decimal,
        reviewed_at: datetime,
    ) -> bool:
        stmt = (
            update(AiCreditTopupReport)
            .where(
                AiCreditTopupReport.id == report_id,
                AiCreditTopupReport.status == "pending",
                AiCreditTopupReport.version == expected_version,
            )
            .values(
                status="approved",
                review_operation_id=review_operation_id,
                reviewed_by_operator_id=operator_id,
                reviewed_at=reviewed_at,
                verified_paid_on=verified_paid_on,
                verified_amount=verified_amount,
                rejection_reason=None,
                version=expected_version + 1,
                updated_at=func.greatest(
                    reviewed_at,
                    AiCreditTopupReport.updated_at,
                    AiCreditTopupReport.created_at,
                ),
            )
        )
        with catch_sqlalchemy_exception():
            result = await db.execute(stmt)
        assert isinstance(result, CursorResult)
        return result.rowcount == 1

    async def mark_rejected(
        self,
        db: AsyncSession,
        report_id: UUID,
        *,
        expected_version: int,
        review_operation_id: UUID,
        operator_id: UUID,
        reason: str,
        reviewed_at: datetime,
    ) -> bool:
        stmt = (
            update(AiCreditTopupReport)
            .where(
                AiCreditTopupReport.id == report_id,
                AiCreditTopupReport.status == "pending",
                AiCreditTopupReport.version == expected_version,
            )
            .values(
                status="rejected",
                review_operation_id=review_operation_id,
                reviewed_by_operator_id=operator_id,
                reviewed_at=reviewed_at,
                verified_paid_on=None,
                verified_amount=None,
                rejection_reason=reason,
                version=expected_version + 1,
                updated_at=func.greatest(
                    reviewed_at,
                    AiCreditTopupReport.updated_at,
                    AiCreditTopupReport.created_at,
                ),
            )
        )
        with catch_sqlalchemy_exception():
            result = await db.execute(stmt)
        assert isinstance(result, CursorResult)
        return result.rowcount == 1

    async def aggregate_approved_financials(
        self, db: AsyncSession
    ) -> list[tuple[str, int, Decimal, Decimal]]:
        zero = Decimal("0.00")
        rows = await db.execute(
            select(
                AiCreditTopupReport.payment_currency,
                func.count(),
                func.coalesce(func.sum(AiCreditTopupReport.verified_amount), zero),
                func.coalesce(
                    func.sum(
                        func.round(
                            AiCreditTopupReport.credit_usd
                            * AiCreditTopupReport.bcv_rate_ves,
                            2,
                        )
                    ),
                    zero,
                ),
            )
            .where(AiCreditTopupReport.status == "approved")
            .group_by(AiCreditTopupReport.payment_currency)
        )
        return [(str(r[0]), int(r[1]), r[2], r[3]) for r in rows.all()]

    async def count_pending(self, db: AsyncSession) -> int:
        count = await db.scalar(
            select(func.count())
            .select_from(AiCreditTopupReport)
            .where(AiCreditTopupReport.status == "pending")
        )
        return int(count or 0)


class AiCreditTopupEvidenceDAO(DAO[AiCreditTopupEvidence, BaseModel, BaseModel]):
    async def by_report(
        self, db: AsyncSession, report_id: UUID
    ) -> AiCreditTopupEvidence | EmptyType:
        row = await db.scalar(
            select(AiCreditTopupEvidence).where(
                AiCreditTopupEvidence.report_id == report_id
            )
        )
        return Empty if row is None else row

    async def by_reports(
        self, db: AsyncSession, report_ids: list[UUID]
    ) -> dict[UUID, AiCreditTopupEvidence]:
        if not report_ids:
            return {}
        rows = await db.scalars(
            select(AiCreditTopupEvidence).where(
                AiCreditTopupEvidence.report_id.in_(report_ids)
            )
        )
        return {row.report_id: row for row in rows}


class AiCreditLedgerDAO(DAO[AiCreditLedger, BaseModel, BaseModel]):
    async def insert_entry(
        self, db: AsyncSession, values: dict[str, object]
    ) -> AiCreditLedger:
        return await self.create(db, commit=False, obj_in=values)

    async def by_id(
        self, db: AsyncSession, entry_id: UUID, *, for_update: bool = False
    ) -> AiCreditLedger | EmptyType:
        stmt = select(AiCreditLedger).where(AiCreditLedger.id == entry_id)
        if for_update:
            stmt = stmt.with_for_update()
        row = await db.scalar(stmt.execution_options(populate_existing=True))
        return Empty if row is None else row

    async def by_request_id(
        self, db: AsyncSession, request_id: UUID, *, for_update: bool = False
    ) -> AiCreditLedger | EmptyType:
        stmt = select(AiCreditLedger).where(AiCreditLedger.request_id == request_id)
        if for_update:
            stmt = stmt.with_for_update()
        row = await db.scalar(stmt.execution_options(populate_existing=True))
        return Empty if row is None else row

    async def expired_pending_for_account(
        self, db: AsyncSession, account_id: UUID, now: datetime
    ) -> list[AiCreditLedger]:
        stmt = (
            select(AiCreditLedger)
            .where(
                AiCreditLedger.account_id == account_id,
                AiCreditLedger.entry_kind == "usage",
                AiCreditLedger.status == "pending",
                AiCreditLedger.expires_at <= now,
            )
            .order_by(AiCreditLedger.expires_at, AiCreditLedger.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        rows = await db.scalars(stmt)
        return list(rows)

    async def has_expired_pending(
        self, db: AsyncSession, account_id: UUID, now: datetime
    ) -> bool:
        row_id = await db.scalar(
            select(AiCreditLedger.id)
            .where(
                AiCreditLedger.account_id == account_id,
                AiCreditLedger.entry_kind == "usage",
                AiCreditLedger.status == "pending",
                AiCreditLedger.expires_at <= now,
            )
            .limit(1)
        )
        return row_id is not None

    async def accounts_with_expired_pending(
        self, db: AsyncSession, now: datetime, *, limit: int = 100
    ) -> list[UUID]:
        rows = await db.scalars(
            select(AiCreditLedger.account_id)
            .where(
                AiCreditLedger.entry_kind == "usage",
                AiCreditLedger.status == "pending",
                AiCreditLedger.expires_at <= now,
            )
            .group_by(AiCreditLedger.account_id)
            .order_by(func.min(AiCreditLedger.expires_at), AiCreditLedger.account_id)
            .limit(limit)
        )
        return list(rows)

    async def finalize_pending_release(
        self,
        db: AsyncSession,
        entry_id: UUID,
        *,
        status: str,
        balance_after_micro_usd: int,
        settled_at: datetime,
    ) -> bool:
        stmt = (
            update(AiCreditLedger)
            .where(
                AiCreditLedger.id == entry_id,
                AiCreditLedger.status == "pending",
            )
            .values(
                status=status,
                balance_after_micro_usd=balance_after_micro_usd,
                settled_at=func.greatest(settled_at, AiCreditLedger.created_at),
                updated_at=func.greatest(
                    settled_at,
                    AiCreditLedger.updated_at,
                    AiCreditLedger.created_at,
                ),
            )
        )
        with catch_sqlalchemy_exception():
            result = await db.execute(stmt)
        assert isinstance(result, CursorResult)
        return result.rowcount == 1

    async def finalize_pending_settlement(
        self,
        db: AsyncSession,
        entry_id: UUID,
        *,
        openrouter_generation_id: str | None,
        prompt_tokens: int,
        completion_tokens: int,
        provider_cost_micro_usd: int,
        billed_micro_usd: int,
        margin_micro_usd: int,
        uncollected_micro_usd: int,
        balance_after_micro_usd: int,
        settled_at: datetime,
    ) -> bool:
        stmt = (
            update(AiCreditLedger)
            .where(
                AiCreditLedger.id == entry_id,
                AiCreditLedger.status == "pending",
            )
            .values(
                status="settled",
                openrouter_generation_id=openrouter_generation_id,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                provider_cost_micro_usd=provider_cost_micro_usd,
                billed_micro_usd=billed_micro_usd,
                margin_micro_usd=margin_micro_usd,
                uncollected_micro_usd=uncollected_micro_usd,
                balance_after_micro_usd=balance_after_micro_usd,
                settled_at=func.greatest(settled_at, AiCreditLedger.created_at),
                updated_at=func.greatest(
                    settled_at,
                    AiCreditLedger.updated_at,
                    AiCreditLedger.created_at,
                ),
            )
        )
        with catch_sqlalchemy_exception():
            result = await db.execute(stmt)
        assert isinstance(result, CursorResult)
        return result.rowcount == 1

    async def finalize_late_settlement(
        self,
        db: AsyncSession,
        entry_id: UUID,
        *,
        openrouter_generation_id: str | None,
        prompt_tokens: int,
        completion_tokens: int,
        provider_cost_micro_usd: int,
        billed_micro_usd: int,
        margin_micro_usd: int,
        uncollected_micro_usd: int,
        balance_after_micro_usd: int,
        settled_at: datetime,
    ) -> bool:
        """Recover a usage entry that expired mid-flight before upstream returned 200."""
        stmt = (
            update(AiCreditLedger)
            .where(
                AiCreditLedger.id == entry_id,
                AiCreditLedger.status == "expired",
            )
            .values(
                status="settled",
                openrouter_generation_id=openrouter_generation_id,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                provider_cost_micro_usd=provider_cost_micro_usd,
                billed_micro_usd=billed_micro_usd,
                margin_micro_usd=margin_micro_usd,
                uncollected_micro_usd=uncollected_micro_usd,
                balance_after_micro_usd=balance_after_micro_usd,
                settled_at=func.greatest(settled_at, AiCreditLedger.created_at),
                updated_at=func.greatest(
                    settled_at,
                    AiCreditLedger.updated_at,
                    AiCreditLedger.created_at,
                ),
            )
        )
        with catch_sqlalchemy_exception():
            result = await db.execute(stmt)
        assert isinstance(result, CursorResult)
        return result.rowcount == 1

    async def page_for_account(
        self,
        db: AsyncSession,
        account_id: UUID,
        *,
        entry_kind: str | None,
        status: str | None,
        page: int,
        shows: int,
    ) -> tuple[list[AiCreditLedger], int]:
        stmt = select(AiCreditLedger).where(AiCreditLedger.account_id == account_id)
        if entry_kind is not None:
            stmt = stmt.where(AiCreditLedger.entry_kind == entry_kind)
        if status is not None:
            stmt = stmt.where(AiCreditLedger.status == status)
        total = await self.count(db, stmt)
        rows = await db.scalars(
            stmt.order_by(AiCreditLedger.created_at.desc(), AiCreditLedger.id.desc())
            .offset((page - 1) * shows)
            .limit(shows)
        )
        return list(rows), total

    async def aggregate_settled_usage(self, db: AsyncSession) -> tuple[int, int, int, int]:
        row = (
            await db.execute(
                select(
                    func.coalesce(func.sum(AiCreditLedger.provider_cost_micro_usd), 0),
                    func.coalesce(func.sum(AiCreditLedger.billed_micro_usd), 0),
                    func.coalesce(func.sum(AiCreditLedger.margin_micro_usd), 0),
                    func.coalesce(func.sum(AiCreditLedger.uncollected_micro_usd), 0),
                ).where(
                    AiCreditLedger.entry_kind == "usage",
                    AiCreditLedger.status == "settled",
                )
            )
        ).one()
        return int(row[0]), int(row[1]), int(row[2]), int(row[3])

    async def usage_breakdown_by_model(
        self, db: AsyncSession
    ) -> list[tuple[str, str, str, int, int, int, int, int, int, int]]:
        rows = await db.execute(
            select(
                AiCreditLedger.provider_preference,
                AiCreditLedger.task_kind,
                AiCreditLedger.model_slug,
                func.count(),
                func.coalesce(func.sum(AiCreditLedger.prompt_tokens), 0),
                func.coalesce(func.sum(AiCreditLedger.completion_tokens), 0),
                func.coalesce(func.sum(AiCreditLedger.provider_cost_micro_usd), 0),
                func.coalesce(func.sum(AiCreditLedger.billed_micro_usd), 0),
                func.coalesce(func.sum(AiCreditLedger.margin_micro_usd), 0),
                func.coalesce(func.sum(AiCreditLedger.uncollected_micro_usd), 0),
            )
            .where(
                AiCreditLedger.entry_kind == "usage",
                AiCreditLedger.status == "settled",
            )
            .group_by(
                AiCreditLedger.provider_preference,
                AiCreditLedger.task_kind,
                AiCreditLedger.model_slug,
            )
            .order_by(
                AiCreditLedger.provider_preference,
                AiCreditLedger.task_kind,
                AiCreditLedger.model_slug,
            )
        )
        return [
            (
                str(r[0]),
                str(r[1]),
                str(r[2]),
                int(r[3]),
                int(r[4]),
                int(r[5]),
                int(r[6]),
                int(r[7]),
                int(r[8]),
                int(r[9]),
            )
            for r in rows.all()
        ]


dao_ai_credit_balances = AiCreditBalanceDAO(AiCreditBalance)
dao_ai_credit_topup_reports = AiCreditTopupReportDAO(AiCreditTopupReport)
dao_ai_credit_topup_evidences = AiCreditTopupEvidenceDAO(AiCreditTopupEvidence)
dao_ai_credit_ledger = AiCreditLedgerDAO(AiCreditLedger)
