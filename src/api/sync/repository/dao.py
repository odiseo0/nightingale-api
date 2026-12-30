from collections.abc import Mapping
from datetime import date, datetime, timedelta
from uuid import UUID, uuid7
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import (
    delete,
    func,
    insert,
    inspect,
    literal,
    literal_column,
    select,
    text,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import DAO, is_bound_session
from src.core.db.dao import catch_sqlalchemy_exception
from src.core.schema import BaseModel
from src.core.utils.utils import Empty, EmptyType, datetime_now

from .models import (
    AccountSyncHead,
    ChangeLog,
    OperationReceipt,
    SyncSnapshot,
    SyncSnapshotItem,
    SyncStreamLease,
)


class AccountSyncHeadDAO(DAO[AccountSyncHead, BaseModel, BaseModel]):
    async def local_date(self, db: AsyncSession, zone: str, instant: datetime) -> date:
        return instant.astimezone(ZoneInfo(zone)).date()

    async def window_bounds(
        self, db: AsyncSession, start: date, end: date, zone: str
    ) -> tuple[datetime, datetime]:
        try:
            tz = ZoneInfo(zone)
            return (
                datetime(start.year, start.month, start.day, tzinfo=tz),
                datetime(end.year, end.month, end.day, tzinfo=tz),
            )
        except ZoneInfoNotFoundError:
            pass
        # Fallback to PostgreSQL for any zone unknown to local tzdata.
        row = (
            await db.execute(
                text("""
            SELECT CAST(CAST(:start AS date) AS timestamp) AT TIME ZONE :zone,
                   CAST(CAST(:end AS date) AS timestamp) AT TIME ZONE :zone
        """),
                {"start": start, "end": end, "zone": zone},
            )
        ).one()

        return row[0], row[1]

    async def advance(
        self,
        db: AsyncSession,
        head: AccountSyncHead,
        now: datetime,
        *,
        permission_changed: bool = True,
        commit: bool = True,
    ) -> int:
        next_sequence = head.last_sequence + 1
        next_epoch = head.permission_epoch + int(permission_changed)
        state = inspect(head, raiseerr=False)
        if state is not None and state.persistent:
            head.last_sequence = next_sequence
            head.permission_epoch = next_epoch
            head.date_updated = now
            await self.flush(db)
        else:
            await db.execute(
                update(self.model)
                .where(self.model.account_id == head.account_id)
                .values(
                    last_sequence=next_sequence,
                    permission_epoch=next_epoch,
                    date_updated=now,
                )
            )
            head.last_sequence = next_sequence
            head.permission_epoch = next_epoch
            head.date_updated = now

        if commit:
            await db.commit()

        return next_sequence

    async def get_authorized_sync_context(
        self,
        db: AsyncSession,
        token_id: UUID,
        account_id: UUID,
        *,
        check_commercial: bool,
    ) -> Mapping[str, object] | EmptyType:
        """Read-only fused sync context (never acquires FOR UPDATE on sync head)."""
        commercial_cols = (
            ", sub.status AS subscription_status, sp.ends_at AS subscription_period_ends_at"
            if check_commercial
            else ""
        )
        commercial_joins = (
            """
                LEFT JOIN nightingale.account_subscriptions sub
                    ON sub.account_id = a.id
                LEFT JOIN LATERAL (
                    SELECT p.ends_at
                    FROM nightingale.subscription_periods p
                    WHERE p.subscription_id = sub.id
                    ORDER BY p.sequence DESC
                    LIMIT 1
                ) sp ON true
            """
            if check_commercial
            else ""
        )
        sql = f"""
            WITH auth AS (
                SELECT
                    u.id AS user_id,
                    u.status AS user_status,
                    d.id AS device_id,
                    d.status AS global_device_status,
                    dt.id AS token_id,
                    dt.secret_hash,
                    dt.revoked_at
                FROM nightingale.device_tokens dt
                JOIN nightingale.devices d
                    ON d.id = dt.device_id AND d.user_id = dt.user_id
                JOIN nightingale.app_users u
                    ON u.id = dt.user_id
                WHERE dt.id = :token_id
                  AND u.status = 'active'
                  AND d.status = 'active'
                  AND dt.revoked_at IS NULL
                FOR SHARE OF u, d, dt
            )
            SELECT
                auth.user_id,
                auth.user_status,
                auth.device_id,
                auth.global_device_status,
                auth.token_id,
                auth.secret_hash,
                auth.revoked_at,
                h.account_id AS head_account_id,
                h.last_sequence,
                h.retained_from_sequence,
                h.permission_epoch,
                h.created_at AS head_created_at,
                h.updated_at AS head_updated_at,
                a.id AS account_id,
                a.kind,
                a.owner_user_id,
                a.display_name,
                a.time_zone,
                a.location_name,
                a.location_address,
                a.location_country,
                a.location_state,
                a.location_city,
                a.status AS account_status,
                a.no_show_grace_minutes,
                a.reminders_enabled,
                a.reminder_include_appointment_link,
                a.enabled_specialty_modules,
                a.created_at AS account_created_at,
                a.updated_at AS account_updated_at,
                a.version AS account_version,
                ada.status AS device_access_status,
                m.clinical_profile_access,
                m.conditions_access,
                m.allergies_access,
                m.encounters_access,
                m.notes_access,
                m.measurements_access,
                m.immunizations_access,
                m.antecedents_access,
                m.declared_medications_access,
                m.care_plans_access,
                m.diagnostic_reports_access,
                m.specialty_templates_access,
                m.billing_read_access,
                m.billing_charges_access,
                m.billing_review_access,
                m.clinical_documents_read_access,
                m.clinical_documents_draft_access,
                m.inventory_read_access,
                m.inventory_use_access,
                m.inventory_manage_access
                {commercial_cols}
            FROM auth
            JOIN nightingale.accounts a
                ON a.id = :account_id AND a.kind = 'independent'
            JOIN nightingale.account_memberships m
                ON m.account_id = a.id
               AND m.user_id = auth.user_id
               AND m.status = 'active'
            JOIN nightingale.account_device_accesses ada
                ON ada.account_id = a.id
               AND ada.device_id = auth.device_id
            JOIN nightingale.account_sync_heads h
                ON h.account_id = a.id
            {commercial_joins}
            FOR SHARE OF a, m, ada
        """
        row = (
            (
                await db.execute(
                    text(sql),
                    {"token_id": token_id, "account_id": account_id},
                )
            )
            .mappings()
            .one_or_none()
        )
        return Empty if row is None else row

    async def lock_account(
        self, db: AsyncSession, account_id: UUID
    ) -> AccountSyncHead | EmptyType:
        head = await db.scalar(
            select(self.model)
            .where(self.model.account_id == account_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        return head if head is not None else Empty

    async def get_server_time(self, db: AsyncSession) -> datetime:
        return datetime_now()

    async def get_for_account(
        self,
        db: AsyncSession,
        account_id: UUID,
    ) -> AccountSyncHead | EmptyType:
        return await self.get_by(
            db,
            where={"account_id": account_id},
            execution_options={"populate_existing": True},
        )

    async def create_head(
        self,
        db: AsyncSession,
        account_id: UUID,
        now: datetime,
        *,
        commit: bool = True,
    ) -> AccountSyncHead:
        head = await self.add(
            db,
            self.model(
                account_id=account_id,
                date_added=now,
                date_updated=now,
            ),
        )

        if commit:
            await db.commit()

        return head


class OperationReceiptDAO(DAO[OperationReceipt, BaseModel, BaseModel]):
    async def can_purge(self, db: AsyncSession) -> bool:
        return await db.scalar(
            text(
                "SELECT has_table_privilege(current_user,'nightingale.operation_receipts','UPDATE') "
                "AND has_table_privilege(current_user,'nightingale.change_log','DELETE') "
                "AND has_table_privilege(current_user,'nightingale.sync_snapshots','DELETE')"
            )
        )

    async def purge_expired(self, db: AsyncSession) -> int:
        now = datetime_now()
        keys = (
            select(
                self.model.account_id, self.model.actor_user_id, self.model.operation_id
            )
            .where(
                self.model.result_expires_at <= now,
                self.model.result_json.is_not(None),
                self.model.purged_at.is_(None),
            )
            .order_by(
                self.model.result_expires_at,
                self.model.account_id,
                self.model.actor_user_id,
                self.model.operation_id,
            )
            .limit(500)
            .with_for_update(skip_locked=True)
        )
        statement = (
            update(self.model)
            .where(
                tuple_(
                    self.model.account_id,
                    self.model.actor_user_id,
                    self.model.operation_id,
                ).in_(keys),
            )
            .values(result_json=None, purged_at=now)
            .returning(self.model.operation_id)
        )
        result = await db.scalars(statement)

        return len(result.all())

    async def accepted_ids(
        self,
        db: AsyncSession,
        account_id: UUID,
        actor_user_id: UUID,
        operation_ids: list[UUID],
    ) -> set[UUID]:
        if not operation_ids:
            return set()
        rows = await db.scalars(
            select(self.model.operation_id).where(
                self.model.account_id == account_id,
                self.model.actor_user_id == actor_user_id,
                self.model.operation_id.in_(operation_ids),
                self.model.status == "accepted",
            )
        )
        return set(rows)

    async def record(
        self,
        db: AsyncSession,
        values: dict[str, object],
        *,
        commit: bool = True,
        flush: bool = True,
    ) -> OperationReceipt:
        receipt = await self.add(db, self.model(**values), flush=flush)

        if commit:
            await db.commit()

        return receipt

    async def get_scope(
        self,
        db: AsyncSession,
        account_id: UUID,
        actor_user_id: UUID,
        operation_id: UUID,
    ) -> tuple[str, str | None] | EmptyType:
        row = (
            await db.execute(
                select(self.model.action, self.model.clinical_section).where(
                    self.model.account_id == account_id,
                    self.model.actor_user_id == actor_user_id,
                    self.model.operation_id == operation_id,
                )
            )
        ).one_or_none()

        return Empty if row is None else (row.action, row.clinical_section)

    async def get_attachment_upload_receipt(
        self,
        db: AsyncSession,
        account_id: UUID,
        attachment_id: UUID,
    ) -> OperationReceipt | EmptyType:
        row = await db.scalar(
            select(self.model)
            .where(
                self.model.account_id == account_id,
                self.model.action == literal_column("'UploadReportAttachment'"),
                self.model.entity_type == literal_column("'report_attachment'"),
                self.model.status == literal_column("'accepted'"),
                self.model.entity_key == literal(str(attachment_id), JSONB),
            )
            .order_by(self.model.completed_at.asc(), self.model.operation_id.asc())
            .limit(1)
        )
        return Empty if row is None else row


class ChangeLogDAO(DAO[ChangeLog, BaseModel, BaseModel]):
    async def purge_expired(self, db: AsyncSession) -> int:
        now = datetime_now()
        cutoff = now - timedelta(days=90)
        head = await db.scalar(
            select(AccountSyncHead)
            .join(
                self.model,
                (
                    (self.model.account_id == AccountSyncHead.account_id)
                    & (self.model.sequence == AccountSyncHead.retained_from_sequence)
                    & (self.model.ordinal == 1)
                ),
            )
            .where(self.model.accepted_at <= cutoff)
            .order_by(AccountSyncHead.account_id)
            .limit(1)
            .with_for_update(skip_locked=True, of=AccountSyncHead)
            .execution_options(populate_existing=True)
        )

        if head is None:
            return 0

        groups = (
            await db.execute(
                select(self.model.sequence, func.max(self.model.accepted_at))
                .where(self.model.account_id == head.account_id)
                .group_by(self.model.sequence)
                .order_by(self.model.sequence)
                .limit(100)
            )
        ).all()
        retained_from = head.retained_from_sequence

        for sequence, accepted_at in groups:
            if accepted_at > cutoff:
                break

            retained_from = sequence + 1

        count = retained_from - head.retained_from_sequence
        await db.execute(
            delete(self.model).where(
                self.model.account_id == head.account_id,
                self.model.sequence < retained_from,
            )
        )
        head.retained_from_sequence = retained_from
        head.date_updated = now
        await self.flush(db)

        return count

    async def groups_after(
        self,
        db: AsyncSession,
        account_id: UUID,
        sequence: int,
        through: int,
        *,
        groups: int = 100,
    ) -> tuple[list[ChangeLog], bool]:
        if is_bound_session(db):
            seq_cte = (
                select(self.model.sequence)
                .where(
                    self.model.account_id == account_id,
                    self.model.sequence > sequence,
                    self.model.sequence <= through,
                )
                .distinct()
                .order_by(self.model.sequence)
                .limit(groups + 1)
                .cte("seq_window")
            )
            ranked_cte = (
                select(
                    seq_cte.c.sequence,
                    func.row_number().over(order_by=seq_cte.c.sequence).label("rn"),
                    func.count().over().label("seq_count"),
                )
                .select_from(seq_cte)
                .cte("seq_ranked")
            )
            result = (
                await db.execute(
                    select(self.model, ranked_cte.c.seq_count)
                    .join(ranked_cte, self.model.sequence == ranked_cte.c.sequence)
                    .where(
                        self.model.account_id == account_id,
                        ranked_cte.c.rn <= groups,
                    )
                    .order_by(self.model.sequence, self.model.ordinal)
                )
            ).all()
            if not result:
                return [], False
            rows = [entry[0] for entry in result]
            seq_count = int(result[0][1])
            return rows, seq_count > groups

        sequences = list(
            await db.scalars(
                select(self.model.sequence)
                .where(
                    self.model.account_id == account_id,
                    self.model.sequence > sequence,
                    self.model.sequence <= through,
                )
                .distinct()
                .order_by(self.model.sequence)
                .limit(groups + 1)
            )
        )

        if not sequences:
            return [], False

        rows = list(
            await db.scalars(
                select(self.model)
                .where(
                    self.model.account_id == account_id,
                    self.model.sequence.in_(sequences[:groups]),
                )
                .order_by(self.model.sequence, self.model.ordinal)
            )
        )

        return rows, len(sequences) > groups

    async def append(
        self, db: AsyncSession, values: dict[str, object], *, commit: bool = True
    ) -> None:
        await self.add(db, self.model(**values))

        if commit:
            await db.commit()

    async def append_many(
        self,
        db: AsyncSession,
        rows: list[dict[str, object]],
        *,
        commit: bool = False,
    ) -> None:
        if not rows:
            return

        with catch_sqlalchemy_exception():
            for start in range(0, len(rows), 1000):
                await db.execute(insert(self.model), rows[start : start + 1000])

            if commit:
                await db.commit()

    async def entity_changes_after(
        self,
        db: AsyncSession,
        account_id: UUID,
        entity_type: str,
        sequence: int,
        limit: int,
    ) -> list[ChangeLog]:
        rows = await db.scalars(
            select(self.model)
            .where(
                self.model.account_id == account_id,
                self.model.entity_type == entity_type,
                self.model.sequence > sequence,
            )
            .order_by(self.model.sequence)
            .limit(limit)
        )

        return list(rows)

    async def max_sequence_for_account(self, db: AsyncSession, account_id: UUID) -> int:
        sequence = await db.scalar(
            select(func.max(self.model.sequence)).where(
                self.model.account_id == account_id
            )
        )

        return sequence or 0


class SyncSnapshotDAO(DAO[SyncSnapshot, BaseModel, BaseModel]):
    async def purge_expired(self, db: AsyncSession) -> int:
        expired = (
            select(self.model.id)
            .where(self.model.expires_at <= datetime_now())
            .order_by(self.model.expires_at, self.model.id)
            .limit(100)
            .with_for_update(skip_locked=True)
        )
        removed = await db.scalars(
            delete(self.model)
            .where(self.model.id.in_(expired))
            .returning(self.model.id)
        )

        return len(removed.all())

    async def release(self, db: AsyncSession, snapshot_id: UUID) -> None:
        await db.execute(delete(self.model).where(self.model.id == snapshot_id))

    async def domain_presence(
        self, db: AsyncSession, account_id: UUID
    ) -> dict[str, bool] | None:
        if not hasattr(db, "execute"):
            return None

        row = (
            (
                await db.execute(
                    text("""
                SELECT
                    EXISTS(SELECT 1 FROM nightingale.account_subscriptions WHERE account_id = :aid) AS subscription,
                    EXISTS(SELECT 1 FROM nightingale.appointments WHERE account_id = :aid) AS appointments,
                    EXISTS(SELECT 1 FROM nightingale.account_patients WHERE account_id = :aid) AS patients,
                    EXISTS(SELECT 1 FROM nightingale.contact_people WHERE account_id = :aid) AS contacts,
                    (
                        EXISTS(SELECT 1 FROM nightingale.professional_services WHERE account_id = :aid)
                        OR EXISTS(
                            SELECT 1 FROM nightingale.services s
                            JOIN nightingale.account_professionals ap ON ap.professional_id = s.professional_id
                            WHERE ap.account_id = :aid
                        )
                    ) AS services,
                    (
                        EXISTS(SELECT 1 FROM nightingale.schedule_rules WHERE account_id = :aid)
                        OR EXISTS(SELECT 1 FROM nightingale.schedule_exceptions WHERE account_id = :aid)
                        OR EXISTS(
                            SELECT 1 FROM nightingale.schedule_blocks sb
                            WHERE sb.account_id = :aid
                               OR (
                                   sb.account_id IS NULL
                                   AND sb.professional_id IN (
                                       SELECT professional_id FROM nightingale.account_professionals WHERE account_id = :aid
                                   )
                               )
                        )
                    ) AS schedule,
                    (
                        EXISTS(SELECT 1 FROM nightingale.patient_charges WHERE account_id = :aid)
                        OR EXISTS(SELECT 1 FROM nightingale.patient_payments WHERE account_id = :aid)
                    ) AS billing,
                    EXISTS(SELECT 1 FROM nightingale.clinical_documents WHERE account_id = :aid) AS clinical_documents,
                    (
                        EXISTS(SELECT 1 FROM nightingale.inventory_locations WHERE account_id = :aid)
                        OR EXISTS(SELECT 1 FROM nightingale.inventory_suppliers WHERE account_id = :aid)
                        OR EXISTS(SELECT 1 FROM nightingale.inventory_items WHERE account_id = :aid)
                        OR EXISTS(SELECT 1 FROM nightingale.inventory_restock_orders WHERE account_id = :aid)
                    ) AS inventory,
                    EXISTS(SELECT 1 FROM nightingale.specialty_templates WHERE account_id = :aid) AS specialty_templates,
                    EXISTS(SELECT 1 FROM nightingale.patient_clinical_profiles WHERE account_id = :aid) AS clinical_profiles,
                    EXISTS(SELECT 1 FROM nightingale.patient_conditions WHERE account_id = :aid) AS clinical_conditions,
                    EXISTS(SELECT 1 FROM nightingale.patient_clinical_section_reviews WHERE account_id = :aid) AS clinical_section_reviews,
                    EXISTS(SELECT 1 FROM nightingale.patient_allergy_intolerances WHERE account_id = :aid) AS clinical_allergies,
                    EXISTS(SELECT 1 FROM nightingale.patient_antecedents WHERE account_id = :aid) AS clinical_antecedents,
                    EXISTS(SELECT 1 FROM nightingale.patient_immunizations WHERE account_id = :aid) AS clinical_immunizations,
                    EXISTS(SELECT 1 FROM nightingale.patient_measurements WHERE account_id = :aid) AS clinical_measurements,
                    EXISTS(SELECT 1 FROM nightingale.patient_notes WHERE account_id = :aid) AS clinical_notes,
                    EXISTS(SELECT 1 FROM nightingale.clinical_encounters WHERE account_id = :aid) AS clinical_encounters,
                    EXISTS(SELECT 1 FROM nightingale.clinical_encounter_addenda WHERE account_id = :aid) AS clinical_encounter_addenda,
                    EXISTS(SELECT 1 FROM nightingale.encounter_diagnoses WHERE account_id = :aid) AS encounter_diagnoses,
                    EXISTS(SELECT 1 FROM nightingale.pediatric_development_assessments WHERE account_id = :aid) AS clinical_pediatric_development,
                    EXISTS(SELECT 1 FROM nightingale.pediatric_screenings WHERE account_id = :aid) AS clinical_pediatric_screenings,
                    EXISTS(SELECT 1 FROM nightingale.pediatric_physical_exams WHERE account_id = :aid) AS clinical_pediatric_physical_exams,
                    EXISTS(SELECT 1 FROM nightingale.general_physical_exams WHERE account_id = :aid) AS clinical_general_physical_exams,
                    EXISTS(SELECT 1 FROM nightingale.pediatric_adolescent_assessments WHERE account_id = :aid) AS clinical_pediatric_adolescent,
                    EXISTS(SELECT 1 FROM nightingale.declared_medications WHERE account_id = :aid) AS declared_medications,
                    EXISTS(SELECT 1 FROM nightingale.care_plans WHERE account_id = :aid) AS care_plans,
                    (
                        EXISTS(SELECT 1 FROM nightingale.diagnostic_reports WHERE account_id = :aid)
                        OR EXISTS(SELECT 1 FROM nightingale.report_attachments WHERE account_id = :aid)
                    ) AS diagnostic_reports,
                    EXISTS(SELECT 1 FROM nightingale.specialty_records WHERE account_id = :aid) AS specialty_records,
                    (
                        EXISTS(SELECT 1 FROM nightingale.dental_findings WHERE account_id = :aid)
                        OR EXISTS(SELECT 1 FROM nightingale.dental_treatments WHERE account_id = :aid)
                        OR EXISTS(SELECT 1 FROM nightingale.dental_periodontal_charts WHERE account_id = :aid)
                        OR EXISTS(SELECT 1 FROM nightingale.dental_session_notes WHERE account_id = :aid)
                        OR EXISTS(SELECT 1 FROM nightingale.dental_lab_orders WHERE account_id = :aid)
                        OR EXISTS(SELECT 1 FROM nightingale.pediatric_dental_preventive_records WHERE account_id = :aid)
                    ) AS dental_records
                """),
                    {"aid": account_id},
                )
            )
            .mappings()
            .one()
        )
        return {key: bool(value) for key, value in row.items()}


class SyncSnapshotItemDAO(DAO[SyncSnapshotItem, BaseModel, BaseModel]):
    async def record(
        self, db: AsyncSession, values: dict[str, object], *, commit: bool = True
    ) -> SyncSnapshotItem:
        row = await self.add(db, self.model(**values))

        if commit:
            await db.commit()

        return row

    async def record_many(
        self,
        db: AsyncSession,
        rows: list[dict[str, object]],
        *,
        commit: bool = False,
    ) -> None:
        if not rows:
            return

        with catch_sqlalchemy_exception():
            for start in range(0, len(rows), 1000):
                await db.execute(insert(self.model), rows[start : start + 1000])

            if commit:
                await db.commit()

    async def page(
        self, db: AsyncSession, snapshot_id: UUID, offset: int, shows: int
    ) -> list[SyncSnapshotItem]:
        return list(
            await db.scalars(
                select(self.model)
                .where(self.model.snapshot_id == snapshot_id)
                .order_by(self.model.ordinal)
                .offset(offset)
                .limit(shows)
            )
        )


class SyncStreamLeaseDAO(DAO[SyncStreamLease, BaseModel, BaseModel]):
    async def acquire(
        self,
        db: AsyncSession,
        account_id: UUID,
        user_id: UUID,
        device_id: UUID,
        now: datetime,
    ) -> UUID | None:
        """The caller holds the account head, including while counting slots."""
        await db.execute(
            delete(self.model).where(
                self.model.account_id == account_id,
                self.model.device_id == device_id,
                self.model.expires_at <= now,
            )
        )
        count = await db.scalar(
            select(func.count())
            .select_from(self.model)
            .where(
                self.model.account_id == account_id,
                self.model.device_id == device_id,
            )
        )

        if count is not None and count >= 2:
            return None

        row = await self.add(
            db,
            self.model(
                id=uuid7(),
                account_id=account_id,
                user_id=user_id,
                device_id=device_id,
                expires_at=now + timedelta(seconds=45),
            ),
        )

        return row.id

    async def is_active(
        self, db: AsyncSession, lease_id: UUID, now: datetime
    ) -> bool:
        hit = await db.scalar(
            select(self.model.id).where(
                self.model.id == lease_id, self.model.expires_at > now
            )
        )
        return hit is not None

    async def renew(self, db: AsyncSession, lease_id: UUID, now: datetime) -> bool:
        renewed = await db.scalar(
            update(self.model)
            .where(self.model.id == lease_id, self.model.expires_at > now)
            .values(expires_at=now + timedelta(seconds=45))
            .returning(self.model.id)
        )

        return renewed is not None

    async def release(self, db: AsyncSession, lease_id: UUID) -> None:
        await db.execute(delete(self.model).where(self.model.id == lease_id))

    async def purge_expired(self, db: AsyncSession) -> int:
        expired = (
            select(self.model.id)
            .where(self.model.expires_at <= datetime_now())
            .order_by(self.model.expires_at, self.model.id)
            .limit(100)
            .with_for_update(skip_locked=True)
        )
        rows = await db.scalars(
            delete(self.model)
            .where(self.model.id.in_(expired))
            .returning(self.model.id)
        )

        return len(rows.all())


dao_streams = SyncStreamLeaseDAO(SyncStreamLease)
dao_heads = AccountSyncHeadDAO(AccountSyncHead)
dao_receipts = OperationReceiptDAO(OperationReceipt)
dao_changes = ChangeLogDAO(ChangeLog)
dao_snapshots = SyncSnapshotDAO(SyncSnapshot)
dao_snapshot_items = SyncSnapshotItemDAO(SyncSnapshotItem)
