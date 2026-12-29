from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.billing.repository.models import (
    BillingExchangeRate,
    BillingReview,
    ChargeHistory,
    PatientBillingGrant,
    PatientCharge,
    PatientPayment,
    PatientPaymentEvidence,
    PatientPaymentReport,
    PaymentReceipt,
)
from src.core.db import DAO
from src.core.schema import BaseModel
from src.core.utils.utils import Empty, EmptyType, datetime_now


class PatientChargeDAO(DAO[PatientCharge, BaseModel, BaseModel]):
    async def by_id_in_account(
        self, db: AsyncSession, charge_id: UUID, account_id: UUID
    ) -> PatientCharge | EmptyType:
        row = await db.scalar(
            select(PatientCharge).where(
                PatientCharge.id == charge_id,
                PatientCharge.account_id == account_id,
            )
        )

        return Empty if row is None else row

    async def by_id_for_update(
        self, db: AsyncSession, charge_id: UUID, account_id: UUID
    ) -> PatientCharge | EmptyType:
        """Row lock that serializes balance effects on the same charge (§19.6)."""
        row = await db.scalar(
            select(PatientCharge)
            .where(
                PatientCharge.id == charge_id,
                PatientCharge.account_id == account_id,
            )
            .with_for_update()
        )

        return Empty if row is None else row

    async def insert_charge(self, db: AsyncSession, charge: dict) -> None:
        await self.create(db, commit=False, obj_in=charge)

    async def apply_update(
        self,
        db: AsyncSession,
        charge_id: UUID,
        account_id: UUID,
        expected_version: int,
        changes: dict,
    ) -> bool:
        """Optimistic update; False when another writer won the version."""
        result = await db.execute(
            update(PatientCharge)
            .where(
                PatientCharge.id == charge_id,
                PatientCharge.account_id == account_id,
                PatientCharge.version == expected_version,
            )
            .values(**changes, version=expected_version + 1, updated_at=datetime_now())
        )
        assert isinstance(result, CursorResult)

        return result.rowcount == 1

    async def page_list(
        self,
        db: AsyncSession,
        account_id: UUID,
        page: int,
        shows: int,
        patient_id: UUID | None = None,
        status: str | None = None,
        currency: str | None = None,
        issued_from: datetime | None = None,
        issued_until: datetime | None = None,
        appointment_id: UUID | None = None,
    ) -> tuple[list[PatientCharge], int]:
        filters = [PatientCharge.account_id == account_id]
        if patient_id is not None:
            filters.append(PatientCharge.patient_id == patient_id)
        if status is not None:
            filters.append(PatientCharge.status == status)
        if currency is not None:
            filters.append(PatientCharge.currency == currency)
        if issued_from is not None:
            filters.append(PatientCharge.issued_at >= issued_from)
        if issued_until is not None:
            filters.append(PatientCharge.issued_at < issued_until)
        if appointment_id is not None:
            filters.append(PatientCharge.appointment_id == appointment_id)

        statement = select(PatientCharge).where(*filters)
        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(
                PatientCharge.created_at.desc(), PatientCharge.id
            ),
            offset=(page - 1) * shows,
            limit=shows,
        )

    async def for_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[PatientCharge]:
        rows = await db.scalars(
            select(PatientCharge)
            .where(
                PatientCharge.account_id == account_id,
                PatientCharge.status != "draft",
            )
            .order_by(PatientCharge.created_at.desc(), PatientCharge.id)
        )
        return list(rows)

    async def page_by_patient(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        page: int,
        shows: int,
        status: str | None = None,
    ) -> tuple[list[PatientCharge], int]:
        filters = [
            PatientCharge.account_id == account_id,
            PatientCharge.patient_id == patient_id,
        ]
        if status is not None:
            filters.append(PatientCharge.status == status)

        statement = select(PatientCharge).where(*filters)
        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(
                PatientCharge.created_at.desc(), PatientCharge.id
            ),
            offset=(page - 1) * shows,
            limit=shows,
        )

    async def has_active_for_encounter(
        self,
        db: AsyncSession,
        account_id: UUID,
        encounter_id: UUID,
    ) -> bool:
        """Return True when a non-cancelled charge links to encounter_id (D58/O5)."""
        hit = await db.scalar(
            select(PatientCharge.id)
            .where(
                PatientCharge.account_id == account_id,
                PatientCharge.encounter_id == encounter_id,
                PatientCharge.status != "cancelled",
            )
            .limit(1)
        )
        return hit is not None

    async def has_non_draft_for_appointment(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        appointment_id: UUID,
    ) -> bool:
        """Return True when the appointment already has an issued or cancelled charge."""
        hit = await db.scalar(
            select(PatientCharge.id)
            .where(
                PatientCharge.account_id == account_id,
                PatientCharge.patient_id == patient_id,
                PatientCharge.appointment_id == appointment_id,
                PatientCharge.status.in_(("issued", "cancelled")),
            )
            .limit(1)
        )
        return hit is not None


class ChargeHistoryDAO(DAO[ChargeHistory, BaseModel, BaseModel]):
    async def insert_entry(
        self,
        db: AsyncSession,
        entry_id: UUID,
        charge_id: UUID,
        account_id: UUID,
        action: str,
        charge_version: int,
        actor_id: UUID,
        reason: str | None = None,
        created_at: datetime | None = None,
    ) -> None:
        obj_in = {
            "id": entry_id,
            "charge_id": charge_id,
            "account_id": account_id,
            "action": action,
            "charge_version": charge_version,
            "actor_id": actor_id,
            "reason": reason,
        }
        if created_at is not None:
            obj_in["created_at"] = created_at

        await self.create(db, commit=False, obj_in=obj_in)

    async def of_charge(
        self, db: AsyncSession, charge_id: UUID, account_id: UUID
    ) -> list[ChargeHistory]:
        rows = await db.scalars(
            select(ChargeHistory)
            .where(
                ChargeHistory.charge_id == charge_id,
                ChargeHistory.account_id == account_id,
            )
            .order_by(ChargeHistory.created_at, ChargeHistory.id)
        )

        return list(rows)


class BillingExchangeRateDAO(DAO[BillingExchangeRate, BaseModel, BaseModel]):
    async def by_id_in_account(
        self, db: AsyncSession, rate_id: UUID, account_id: UUID
    ) -> BillingExchangeRate | EmptyType:
        row = await db.scalar(
            select(BillingExchangeRate).where(
                BillingExchangeRate.id == rate_id,
                BillingExchangeRate.account_id == account_id,
            )
        )

        return Empty if row is None else row

    async def by_date(
        self, db: AsyncSession, account_id: UUID, rate_date: date
    ) -> BillingExchangeRate | EmptyType:
        row = await db.scalar(
            select(BillingExchangeRate).where(
                BillingExchangeRate.account_id == account_id,
                BillingExchangeRate.rate_date == rate_date,
            )
        )

        return Empty if row is None else row

    async def applicable(
        self, db: AsyncSession, account_id: UUID, paid_on: date
    ) -> BillingExchangeRate | EmptyType:
        """Rate of the verified payment date or the most recent one before it (D22/D25)."""
        row = await db.scalar(
            select(BillingExchangeRate)
            .where(
                BillingExchangeRate.account_id == account_id,
                BillingExchangeRate.rate_date <= paid_on,
            )
            .order_by(BillingExchangeRate.rate_date.desc())
            .limit(1)
        )

        return Empty if row is None else row

    async def insert_rate(
        self,
        db: AsyncSession,
        rate_id: UUID,
        account_id: UUID,
        rate_date: date,
        rate_ves_per_usd: Decimal,
        source: str,
        registered_by: UUID,
    ) -> None:
        await self.create(
            db,
            commit=False,
            obj_in={
                "id": rate_id,
                "account_id": account_id,
                "rate_date": rate_date,
                "rate_ves_per_usd": rate_ves_per_usd,
                "source": source,
                "registered_by": registered_by,
            },
        )

    async def page_rates(
        self,
        db: AsyncSession,
        account_id: UUID,
        page: int,
        shows: int,
        date_from: date | None = None,
        date_until: date | None = None,
    ) -> tuple[list[BillingExchangeRate], int]:
        filters = [BillingExchangeRate.account_id == account_id]
        if date_from is not None:
            filters.append(BillingExchangeRate.rate_date >= date_from)
        if date_until is not None:
            filters.append(BillingExchangeRate.rate_date <= date_until)

        statement = select(BillingExchangeRate).where(*filters)
        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(BillingExchangeRate.rate_date.desc()),
            offset=(page - 1) * shows,
            limit=shows,
        )

    async def dates_in_range(
        self,
        db: AsyncSession,
        account_id: UUID,
        date_from: date | None = None,
        date_until: date | None = None,
    ) -> list[date]:
        filters = [BillingExchangeRate.account_id == account_id]
        if date_from is not None:
            filters.append(BillingExchangeRate.rate_date >= date_from)
        if date_until is not None:
            filters.append(BillingExchangeRate.rate_date <= date_until)
        rows = await db.scalars(select(BillingExchangeRate.rate_date).where(*filters))
        return list(rows)


class PatientBillingGrantDAO(DAO[PatientBillingGrant, BaseModel, BaseModel]):
    async def by_token_hash(
        self, db: AsyncSession, token_hash: str
    ) -> PatientBillingGrant | EmptyType:
        row = await db.scalar(
            select(PatientBillingGrant).where(
                PatientBillingGrant.token_hash == token_hash
            )
        )

        return Empty if row is None else row

    async def insert_grant(self, db: AsyncSession, grant: dict) -> None:
        await self.create(db, commit=False, obj_in=grant)

    async def revoke(
        self, db: AsyncSession, grant_id: UUID, account_id: UUID, revoked_at: datetime
    ) -> bool:
        result = await db.execute(
            update(PatientBillingGrant)
            .where(
                PatientBillingGrant.id == grant_id,
                PatientBillingGrant.account_id == account_id,
                PatientBillingGrant.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
        )
        assert isinstance(result, CursorResult)

        return result.rowcount == 1

    async def revoke_by_appointment(
        self,
        db: AsyncSession,
        appointment_id: UUID,
        account_id: UUID,
        revoked_at: datetime,
    ) -> int:
        """Cancelling the appointment revokes its anchored grants (D28)."""
        result = await db.execute(
            update(PatientBillingGrant)
            .where(
                PatientBillingGrant.appointment_id == appointment_id,
                PatientBillingGrant.account_id == account_id,
                PatientBillingGrant.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
        )
        assert isinstance(result, CursorResult)

        return result.rowcount

    async def page_grants(
        self,
        db: AsyncSession,
        account_id: UUID,
        page: int,
        shows: int,
        patient_id: UUID | None = None,
        charge_id: UUID | None = None,
        status: str | None = None,
        now: datetime | None = None,
    ) -> tuple[list[PatientBillingGrant], int]:
        filters = [PatientBillingGrant.account_id == account_id]
        if patient_id is not None:
            filters.append(PatientBillingGrant.patient_id == patient_id)
        if charge_id is not None:
            filters.append(PatientBillingGrant.charge_id == charge_id)
        if status is not None:
            ref = now or datetime_now()
            if status == "revoked":
                filters.append(PatientBillingGrant.revoked_at.is_not(None))
            elif status == "expired":
                filters.append(PatientBillingGrant.revoked_at.is_(None))
                filters.append(PatientBillingGrant.expires_at <= ref)
            elif status == "active":
                filters.append(PatientBillingGrant.revoked_at.is_(None))
                filters.append(PatientBillingGrant.expires_at > ref)

        statement = select(PatientBillingGrant).where(*filters)
        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(
                PatientBillingGrant.created_at.desc(), PatientBillingGrant.id
            ),
            offset=(page - 1) * shows,
            limit=shows,
        )


class PatientPaymentReportDAO(DAO[PatientPaymentReport, BaseModel, BaseModel]):
    async def by_id_in_account(
        self, db: AsyncSession, report_id: UUID, account_id: UUID
    ) -> PatientPaymentReport | EmptyType:
        row = await db.scalar(
            select(PatientPaymentReport).where(
                PatientPaymentReport.id == report_id,
                PatientPaymentReport.account_id == account_id,
            )
        )

        return Empty if row is None else row

    async def by_id_for_update(
        self, db: AsyncSession, report_id: UUID, account_id: UUID
    ) -> PatientPaymentReport | EmptyType:
        """Row lock that serializes concurrent reviewers of the same report (§20.7)."""
        row = await db.scalar(
            select(PatientPaymentReport)
            .where(
                PatientPaymentReport.id == report_id,
                PatientPaymentReport.account_id == account_id,
            )
            .with_for_update()
        )

        return Empty if row is None else row

    async def insert_report(self, db: AsyncSession, report: dict) -> None:
        await self.create(db, commit=False, obj_in=report)

    async def apply_status(
        self,
        db: AsyncSession,
        report_id: UUID,
        account_id: UUID,
        expected_version: int,
        status: str,
    ) -> bool:
        result = await db.execute(
            update(PatientPaymentReport)
            .where(
                PatientPaymentReport.id == report_id,
                PatientPaymentReport.account_id == account_id,
                PatientPaymentReport.version == expected_version,
                PatientPaymentReport.status == "pending",
            )
            .values(
                status=status, version=expected_version + 1, updated_at=datetime_now()
            )
        )
        assert isinstance(result, CursorResult)

        return result.rowcount == 1

    async def page_inbox(
        self,
        db: AsyncSession,
        account_id: UUID,
        page: int,
        shows: int,
        status: str | None = None,
        charge_id: UUID | None = None,
        patient_id: UUID | None = None,
        created_from: datetime | None = None,
        created_until: datetime | None = None,
    ) -> tuple[list[PatientPaymentReport], int]:
        filters = [PatientPaymentReport.account_id == account_id]
        if status is not None:
            filters.append(PatientPaymentReport.status == status)
        if charge_id is not None:
            filters.append(PatientPaymentReport.charge_id == charge_id)
        if patient_id is not None:
            filters.append(PatientPaymentReport.patient_id == patient_id)
        if created_from is not None:
            filters.append(PatientPaymentReport.created_at >= created_from)
        if created_until is not None:
            filters.append(PatientPaymentReport.created_at < created_until)

        statement = select(PatientPaymentReport).where(*filters)
        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(
                PatientPaymentReport.created_at, PatientPaymentReport.id
            ),
            offset=(page - 1) * shows,
            limit=shows,
        )

    async def matching_reference(
        self,
        db: AsyncSession,
        account_id: UUID,
        reference_last4: str,
        exclude_report_id: UUID,
        limit: int = 25,
    ) -> list[PatientPaymentReport]:
        """Find reports across the entire account sharing the same last 4 digits."""
        rows = await db.scalars(
            select(PatientPaymentReport)
            .where(
                PatientPaymentReport.account_id == account_id,
                PatientPaymentReport.declared_reference_last4 == reference_last4,
                PatientPaymentReport.id != exclude_report_id,
            )
            .order_by(
                PatientPaymentReport.created_at.desc(), PatientPaymentReport.id.desc()
            )
            .limit(limit)
        )

        return list(rows)

    async def latest_by_charges(
        self, db: AsyncSession, account_id: UUID, charge_ids: Sequence[UUID]
    ) -> dict[UUID, PatientPaymentReport]:
        if not charge_ids:
            return {}

        rows = await db.scalars(
            select(PatientPaymentReport)
            .where(
                PatientPaymentReport.account_id == account_id,
                PatientPaymentReport.charge_id.in_(charge_ids),
            )
            .ext(distinct_on(PatientPaymentReport.charge_id))
            .order_by(
                PatientPaymentReport.charge_id,
                PatientPaymentReport.created_at.desc(),
                PatientPaymentReport.id.desc(),
            )
        )

        return {row.charge_id: row for row in rows}

    async def chain_of(
        self, db: AsyncSession, report_id: UUID, account_id: UUID
    ) -> list[PatientPaymentReport]:
        """Resubmissions linked to a decided report, oldest first (§10.4)."""
        rows = await db.scalars(
            select(PatientPaymentReport)
            .where(
                PatientPaymentReport.previous_report_id == report_id,
                PatientPaymentReport.account_id == account_id,
            )
            .order_by(PatientPaymentReport.created_at, PatientPaymentReport.id)
        )

        return list(rows)

    async def of_patient_grant(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        *,
        charge_id: UUID | None = None,
        grant_id: UUID | None = None,
        charge_ids: Sequence[UUID] | None = None,
        limit: int = 100,
    ) -> list[PatientPaymentReport]:
        """Grant-scoped report listing filtered in SQL before limiting."""
        from sqlalchemy import or_

        filters = [
            PatientPaymentReport.account_id == account_id,
            PatientPaymentReport.patient_id == patient_id,
        ]
        if charge_id is not None:
            filters.append(PatientPaymentReport.charge_id == charge_id)
        else:
            clauses = []
            if grant_id is not None:
                clauses.append(PatientPaymentReport.grant_id == grant_id)
            if charge_ids:
                clauses.append(PatientPaymentReport.charge_id.in_(charge_ids))
            if not clauses:
                return []
            filters.append(or_(*clauses))

        rows = await db.scalars(
            select(PatientPaymentReport)
            .where(*filters)
            .order_by(
                PatientPaymentReport.created_at.desc(),
                PatientPaymentReport.id.desc(),
            )
            .limit(limit)
        )
        return list(rows)


class PatientPaymentEvidenceDAO(DAO[PatientPaymentEvidence, BaseModel, BaseModel]):
    async def by_report(
        self, db: AsyncSession, report_id: UUID
    ) -> PatientPaymentEvidence | EmptyType:
        row = await db.scalar(
            select(PatientPaymentEvidence).where(
                PatientPaymentEvidence.report_id == report_id
            )
        )

        return Empty if row is None else row

    async def by_reports(
        self, db: AsyncSession, report_ids: Sequence[UUID]
    ) -> dict[UUID, PatientPaymentEvidence]:
        if not report_ids:
            return {}
        rows = await db.scalars(
            select(PatientPaymentEvidence).where(
                PatientPaymentEvidence.report_id.in_(report_ids)
            )
        )
        return {row.report_id: row for row in rows}

    async def insert_evidence(self, db: AsyncSession, evidence: dict) -> None:
        await self.create(db, commit=False, obj_in=evidence)


class BillingReviewDAO(DAO[BillingReview, BaseModel, BaseModel]):
    async def by_id_in_account(
        self, db: AsyncSession, review_id: UUID, account_id: UUID
    ) -> BillingReview | EmptyType:
        row = await db.scalar(
            select(BillingReview).where(
                BillingReview.id == review_id,
                BillingReview.account_id == account_id,
            )
        )

        return Empty if row is None else row

    async def by_report(
        self, db: AsyncSession, report_id: UUID
    ) -> BillingReview | EmptyType:
        row = await db.scalar(
            select(BillingReview).where(BillingReview.report_id == report_id)
        )

        return Empty if row is None else row

    async def insert_review(self, db: AsyncSession, review: dict) -> None:
        await self.create(db, commit=False, obj_in=review)


class PatientPaymentDAO(DAO[PatientPayment, BaseModel, BaseModel]):
    async def by_id_in_account(
        self, db: AsyncSession, payment_id: UUID, account_id: UUID
    ) -> PatientPayment | EmptyType:
        row = await db.scalar(
            select(PatientPayment)
            .where(
                PatientPayment.id == payment_id,
                PatientPayment.account_id == account_id,
            )
            .execution_options(populate_existing=True)
        )

        return Empty if row is None else row

    async def insert_payment(self, db: AsyncSession, payment: dict) -> None:
        await self.create(db, commit=False, obj_in=payment)

    async def active_amounts_of(
        self, db: AsyncSession, charge_id: UUID, account_id: UUID
    ) -> list[Decimal]:
        """Active applied amounts; annulled payments stop summing (§13.5)."""
        rows = await db.scalars(
            select(PatientPayment.amount).where(
                PatientPayment.charge_id == charge_id,
                PatientPayment.account_id == account_id,
                PatientPayment.status == "active",
            )
        )

        return list(rows)

    async def active_amounts_by_charges(
        self, db: AsyncSession, charge_ids: Sequence[UUID], account_id: UUID
    ) -> dict[UUID, list[Decimal]]:
        if not charge_ids:
            return {}

        rows = (
            await db.execute(
                select(PatientPayment.charge_id, PatientPayment.amount).where(
                    PatientPayment.charge_id.in_(charge_ids),
                    PatientPayment.account_id == account_id,
                    PatientPayment.status == "active",
                )
            )
        ).all()
        grouped: dict[UUID, list[Decimal]] = {}
        for charge_id, amount in rows:
            grouped.setdefault(charge_id, []).append(amount)

        return grouped

    async def annul(
        self,
        db: AsyncSession,
        payment_id: UUID,
        account_id: UUID,
        expected_version: int,
        annulled_at: datetime,
        annulled_by: UUID,
        reason: str,
    ) -> bool:
        result = await db.execute(
            update(PatientPayment)
            .where(
                PatientPayment.id == payment_id,
                PatientPayment.account_id == account_id,
                PatientPayment.version == expected_version,
                PatientPayment.status == "active",
            )
            .values(
                status="annulled",
                annulled_at=annulled_at,
                annulled_by=annulled_by,
                annulment_reason=reason,
                version=expected_version + 1,
                updated_at=datetime_now(),
            )
        )
        assert isinstance(result, CursorResult)

        return result.rowcount == 1

    async def all_for_account(
        self, db: AsyncSession, account_id: UUID
    ) -> list[PatientPayment]:
        rows = await db.scalars(
            select(PatientPayment)
            .where(PatientPayment.account_id == account_id)
            .order_by(PatientPayment.created_at, PatientPayment.id)
        )

        return list(rows)

    async def of_charge(
        self, db: AsyncSession, charge_id: UUID, account_id: UUID
    ) -> list[PatientPayment]:
        rows = await db.scalars(
            select(PatientPayment)
            .where(
                PatientPayment.charge_id == charge_id,
                PatientPayment.account_id == account_id,
            )
            .order_by(PatientPayment.created_at, PatientPayment.id)
        )

        return list(rows)

    async def page_payments(
        self,
        db: AsyncSession,
        account_id: UUID,
        page: int,
        shows: int,
        charge_id: UUID | None = None,
        patient_id: UUID | None = None,
        status: str | None = None,
        origin: str | None = None,
        paid_from: date | None = None,
        paid_until: date | None = None,
    ) -> tuple[list[PatientPayment], int]:
        filters = [PatientPayment.account_id == account_id]
        if charge_id is not None:
            filters.append(PatientPayment.charge_id == charge_id)
        if patient_id is not None:
            filters.append(PatientPayment.patient_id == patient_id)
        if status is not None:
            filters.append(PatientPayment.status == status)
        if origin is not None:
            filters.append(PatientPayment.origin == origin)
        if paid_from is not None:
            filters.append(PatientPayment.paid_on >= paid_from)
        if paid_until is not None:
            filters.append(PatientPayment.paid_on <= paid_until)

        statement = select(PatientPayment).where(*filters)
        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(
                PatientPayment.created_at.desc(), PatientPayment.id
            ),
            offset=(page - 1) * shows,
            limit=shows,
        )


class PaymentReceiptDAO(DAO[PaymentReceipt, BaseModel, BaseModel]):
    async def by_payment(
        self, db: AsyncSession, payment_id: UUID
    ) -> PaymentReceipt | EmptyType:
        row = await db.scalar(
            select(PaymentReceipt).where(PaymentReceipt.payment_id == payment_id)
        )

        return Empty if row is None else row

    async def insert_receipt(self, db: AsyncSession, receipt: dict) -> None:
        await self.create(db, commit=False, obj_in=receipt)


dao_charges = PatientChargeDAO(PatientCharge)
dao_charge_histories = ChargeHistoryDAO(ChargeHistory)
dao_exchange_rates = BillingExchangeRateDAO(BillingExchangeRate)
dao_grants = PatientBillingGrantDAO(PatientBillingGrant)
dao_reports = PatientPaymentReportDAO(PatientPaymentReport)
dao_evidence = PatientPaymentEvidenceDAO(PatientPaymentEvidence)
dao_reviews = BillingReviewDAO(BillingReview)
dao_payments = PatientPaymentDAO(PatientPayment)
dao_receipts = PaymentReceiptDAO(PaymentReceipt)


class BillingMetricsDAO(DAO[PatientCharge, BaseModel, BaseModel]):
    async def panel(
        self,
        db: AsyncSession,
        account_id: UUID,
        since: datetime,
        until: datetime,
        *,
        patient_id: UUID | None = None,
        service_ids: Sequence[UUID] | None = None,
        currency: str | None = None,
    ) -> dict:
        """Bounded aggregates of the D28 panel; every total declares its currency
        and never revalues history.

        - charged: issued (non-cancelled) charges with issued_at in [since, until)
        - outstanding, partially_paid, paid_charges: derived per-charge from those
          same issued charges minus their active applied payments (never subtracting
          payments from other windows)
        - collected: active payments with created_at (approval/registration) in [since, until)
        - annulments: annulled payments with annulled_at in [since, until)
        - pending_review: currently pending reports matching the optional filters
        """
        if service_ids is not None and len(service_ids) == 0:
            return {
                "charged": {},
                "collected": {},
                "annulments": {},
                "pending_review": 0,
                "partially_paid": 0,
                "paid_charges": 0,
                "outstanding": {},
            }

        charge_filters = [
            PatientCharge.account_id == account_id,
            PatientCharge.status == "issued",
            PatientCharge.issued_at >= since,
            PatientCharge.issued_at < until,
        ]
        if patient_id is not None:
            charge_filters.append(PatientCharge.patient_id == patient_id)
        if service_ids is not None:
            charge_filters.append(PatientCharge.service_id.in_(service_ids))
        if currency is not None:
            charge_filters.append(PatientCharge.currency == currency)

        charge_cte = (
            select(
                PatientCharge.id,
                PatientCharge.currency,
                PatientCharge.amount,
                func.coalesce(func.sum(PatientPayment.amount), Decimal("0.00")).label(
                    "paid"
                ),
            )
            .outerjoin(
                PatientPayment,
                (PatientPayment.charge_id == PatientCharge.id)
                & (PatientPayment.account_id == PatientCharge.account_id)
                & (PatientPayment.status == "active"),
            )
            .where(*charge_filters)
            .group_by(PatientCharge.id, PatientCharge.currency, PatientCharge.amount)
            .cte("billing_panel_charges")
        )
        remaining_expr = func.greatest(
            charge_cte.c.amount - charge_cte.c.paid, Decimal("0.00")
        )
        panel_charge_stmt = (
            select(
                charge_cte.c.currency,
                func.coalesce(func.sum(charge_cte.c.amount), Decimal("0.00")),
                func.coalesce(func.sum(remaining_expr), Decimal("0.00")),
                func.count().filter(remaining_expr == 0),
                func.count().filter((remaining_expr > 0) & (charge_cte.c.paid > 0)),
            )
            .select_from(charge_cte)
            .group_by(charge_cte.c.currency)
        )
        charged: dict[str, Decimal] = {}
        outstanding: dict[str, Decimal] = {}
        partially_paid = paid_charges = 0

        for cur, total_amt, rem_amt, paid_cnt, partial_cnt in (
            await db.execute(panel_charge_stmt)
        ).all():
            charged[cur] = total_amt
            outstanding[cur] = rem_amt
            paid_charges += int(paid_cnt)
            partially_paid += int(partial_cnt)

        collected_filters = [
            PatientPayment.account_id == account_id,
            PatientPayment.status == "active",
            PatientPayment.created_at >= since,
            PatientPayment.created_at < until,
        ]
        annulment_filters = [
            PatientPayment.account_id == account_id,
            PatientPayment.status == "annulled",
            PatientPayment.annulled_at >= since,
            PatientPayment.annulled_at < until,
        ]
        if patient_id is not None:
            collected_filters.append(PatientPayment.patient_id == patient_id)
            annulment_filters.append(PatientPayment.patient_id == patient_id)
        if currency is not None:
            collected_filters.append(PatientPayment.currency == currency)
            annulment_filters.append(PatientPayment.currency == currency)

        collected_stmt = select(
            PatientPayment.currency,
            func.coalesce(func.sum(PatientPayment.amount), 0),
        )
        annulments_stmt = select(
            PatientPayment.currency,
            func.coalesce(func.sum(PatientPayment.amount), 0),
        )
        if service_ids is not None:
            collected_stmt = collected_stmt.join(
                PatientCharge,
                (PatientCharge.id == PatientPayment.charge_id)
                & (PatientCharge.account_id == PatientPayment.account_id),
            )
            annulments_stmt = annulments_stmt.join(
                PatientCharge,
                (PatientCharge.id == PatientPayment.charge_id)
                & (PatientCharge.account_id == PatientPayment.account_id),
            )
            collected_filters.append(PatientCharge.service_id.in_(service_ids))
            annulment_filters.append(PatientCharge.service_id.in_(service_ids))

        collected_rows = (
            await db.execute(
                collected_stmt.where(*collected_filters).group_by(
                    PatientPayment.currency
                )
            )
        ).all()
        annulment_rows = (
            await db.execute(
                annulments_stmt.where(*annulment_filters).group_by(
                    PatientPayment.currency
                )
            )
        ).all()

        pending_filters = [
            PatientPaymentReport.account_id == account_id,
            PatientPaymentReport.status == "pending",
        ]
        if patient_id is not None:
            pending_filters.append(PatientPaymentReport.patient_id == patient_id)
        pending_stmt = select(func.count()).select_from(PatientPaymentReport)
        if service_ids is not None or currency is not None:
            pending_stmt = pending_stmt.join(
                PatientCharge,
                (PatientCharge.id == PatientPaymentReport.charge_id)
                & (PatientCharge.account_id == PatientPaymentReport.account_id),
            )
            if service_ids is not None:
                pending_filters.append(PatientCharge.service_id.in_(service_ids))
            if currency is not None:
                pending_filters.append(PatientCharge.currency == currency)
        pending = await db.scalar(pending_stmt.where(*pending_filters))

        return {
            "charged": charged,
            "collected": {row[0]: row[1] for row in collected_rows},
            "annulments": {row[0]: row[1] for row in annulment_rows},
            "pending_review": pending or 0,
            "partially_paid": partially_paid,
            "paid_charges": paid_charges,
            "outstanding": outstanding,
        }


dao_metrics = BillingMetricsDAO(PatientCharge)
