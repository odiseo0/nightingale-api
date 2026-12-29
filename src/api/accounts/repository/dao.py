from collections.abc import Mapping
from datetime import datetime
from uuid import UUID

from sqlalchemy import Row, case, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import DAO, DAOError
from src.core.schema import BaseModel
from src.core.utils.utils import Empty, EmptyType, datetime_now

from .models import (
    Account,
    AccountDeviceAccess,
    AccountInvitation,
    AccountMembership,
    AccountProfessional,
    Professional,
)


class AccountDAO(DAO[Account, BaseModel, BaseModel]):
    async def revise(
        self,
        db: AsyncSession,
        account_id: UUID,
        changes: dict[str, object],
    ) -> Account:
        account = await self.get_for_update(
            db, account_id, execution_options={"populate_existing": True}
        )

        if account is Empty:
            raise DAOError("La cuenta que se va a actualizar no existe")

        return await self.update(
            db,
            account_id,
            {**changes, "version": account.version + 1},
            commit=False,
        )

    async def can_bootstrap(self, db: AsyncSession) -> bool:
        return await db.scalar(
            text("SELECT has_schema_privilege(current_user,'nightingale','CREATE')")
        )

    async def get_server_time(self, db: AsyncSession) -> datetime:
        return datetime_now()

    async def is_known_time_zone(self, db: AsyncSession, name: str) -> bool:
        # Use the same catalog as the account constraint; no OS tzdata is needed.
        # https://www.postgresql.org/docs/18/view-pg-timezone-names.html
        return await db.scalar(
            text("SELECT EXISTS(SELECT FROM pg_timezone_names WHERE name=:name)"),
            {"name": name},
        )

    async def get_visible(
        self,
        db: AsyncSession,
        user_id: UUID,
        *,
        offset: int = 0,
        shows: int = 100,
    ) -> tuple[list[Account], int]:
        page_cte = (
            select(self.model.id, func.count().over().label("_total_count"))
            .join(AccountMembership, AccountMembership.account_id == self.model.id)
            .where(
                AccountMembership.user_id == user_id,
                AccountMembership.status == "active",
                self.model.kind == "independent",
                or_(self.model.status == "active", self.model.owner_user_id == user_id),
            )
            .order_by(self.model.id)
            .offset(offset)
            .limit(shows)
            .cte("visible_accounts_page")
        )
        rows = (
            await db.execute(
                select(self.model, page_cte.c._total_count)
                .join(page_cte, page_cte.c.id == self.model.id)
                .join(
                    AccountMembership,
                    (AccountMembership.account_id == self.model.id)
                    & (AccountMembership.user_id == user_id),
                )
                .where(
                    AccountMembership.status == "active",
                    self.model.kind == "independent",
                    or_(
                        self.model.status == "active",
                        self.model.owner_user_id == user_id,
                    ),
                )
                .order_by(self.model.id)
                .with_for_update(read=True, of=[self.model, AccountMembership])
                .execution_options(populate_existing=True)
            )
        ).all()
        if rows:
            return [row[0] for row in rows], int(rows[0][1])
        if offset > 0:
            statement = (
                select(self.model)
                .join(AccountMembership, AccountMembership.account_id == self.model.id)
                .where(
                    AccountMembership.user_id == user_id,
                    AccountMembership.status == "active",
                    self.model.kind == "independent",
                    or_(
                        self.model.status == "active",
                        self.model.owner_user_id == user_id,
                    ),
                )
            )
            return [], await self.count(db, statement)
        return [], 0

    async def get_for_member(
        self,
        db: AsyncSession,
        user_id: UUID,
        account_id: UUID,
    ) -> tuple[Account, AccountMembership] | EmptyType:
        row = (
            await db.execute(
                select(self.model, AccountMembership)
                .join(AccountMembership, AccountMembership.account_id == self.model.id)
                .where(
                    self.model.id == account_id,
                    self.model.kind == "independent",
                    AccountMembership.user_id == user_id,
                    AccountMembership.status == "active",
                )
                .with_for_update(read=True, of=[self.model, AccountMembership])
                .execution_options(populate_existing=True)
            )
        ).one_or_none()

        return (row[0], row[1]) if row is not None else Empty

    async def get_authenticated_context(
        self,
        db: AsyncSession,
        token_id: UUID,
        account_id: UUID,
        *,
        require_device: bool,
    ) -> Mapping[str, object] | EmptyType:
        if require_device:
            sql = """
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
                FOR SHARE OF a, m, ada
            """
        else:
            sql = """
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
                ),
                dev_access AS (
                    SELECT ada.status
                    FROM nightingale.account_device_accesses ada
                    WHERE ada.account_id = :account_id
                      AND ada.device_id = (SELECT device_id FROM auth)
                    FOR SHARE OF ada
                )
                SELECT
                    auth.user_id,
                    auth.user_status,
                    auth.device_id,
                    auth.global_device_status,
                    auth.token_id,
                    auth.secret_hash,
                    auth.revoked_at,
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
                    (SELECT status FROM dev_access) AS device_access_status,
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
                FROM auth
                JOIN nightingale.accounts a
                    ON a.id = :account_id AND a.kind = 'independent'
                JOIN nightingale.account_memberships m
                    ON m.account_id = a.id
                   AND m.user_id = auth.user_id
                   AND m.status = 'active'
                FOR SHARE OF a, m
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

    async def get_me_user_and_accounts(
        self,
        db: AsyncSession,
        token_id: UUID,
        *,
        offset: int = 0,
        shows: int = 100,
    ) -> tuple[Mapping[str, object], list[Mapping[str, object]], int] | EmptyType:
        sql = """
            WITH auth AS (
                SELECT
                    u.id AS user_id,
                    u.oidc_issuer,
                    u.oidc_subject,
                    u.display_name AS user_display_name,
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
            ),
            visible AS (
                SELECT
                    a.id AS account_id,
                    count(*) OVER() AS total_count
                FROM auth
                JOIN nightingale.account_memberships m
                    ON m.user_id = auth.user_id AND m.status = 'active'
                JOIN nightingale.accounts a
                    ON a.id = m.account_id
                   AND a.kind = 'independent'
                   AND (a.status = 'active' OR a.owner_user_id = auth.user_id)
                ORDER BY a.id
                OFFSET :offset
                LIMIT :shows
            ),
            visible_locked AS (
                SELECT
                    a.id AS account_id,
                    a.display_name AS account_display_name,
                    a.status AS account_status,
                    a.owner_user_id,
                    v.total_count
                FROM auth
                JOIN visible v ON true
                JOIN nightingale.accounts a
                    ON a.id = v.account_id
                   AND a.kind = 'independent'
                   AND (a.status = 'active' OR a.owner_user_id = auth.user_id)
                JOIN nightingale.account_memberships m
                    ON m.account_id = a.id
                   AND m.user_id = auth.user_id
                   AND m.status = 'active'
                ORDER BY a.id
                FOR SHARE OF a, m
            )
            SELECT
                auth.user_id,
                auth.oidc_issuer,
                auth.oidc_subject,
                auth.user_display_name,
                auth.user_status,
                auth.device_id,
                auth.global_device_status,
                auth.token_id,
                auth.secret_hash,
                auth.revoked_at,
                v.account_id,
                v.account_display_name,
                v.account_status,
                v.owner_user_id,
                v.total_count
            FROM auth
            LEFT JOIN visible_locked v ON true
            ORDER BY v.account_id
        """
        rows = (
            (
                await db.execute(
                    text(sql),
                    {"token_id": token_id, "offset": offset, "shows": shows},
                )
            )
            .mappings()
            .all()
        )
        if not rows:
            return Empty
        first = rows[0]
        accounts = [row for row in rows if row["account_id"] is not None]
        if accounts:
            total = int(accounts[0]["total_count"])
        elif offset > 0:
            user_id = first["user_id"]
            statement = (
                select(self.model)
                .join(AccountMembership, AccountMembership.account_id == self.model.id)
                .where(
                    AccountMembership.user_id == user_id,
                    AccountMembership.status == "active",
                    self.model.kind == "independent",
                    or_(
                        self.model.status == "active",
                        self.model.owner_user_id == user_id,
                    ),
                )
            )
            total = await self.count(db, statement)
        else:
            total = 0
        return first, accounts, total

    async def get_for_member_with_device(
        self,
        db: AsyncSession,
        user_id: UUID,
        account_id: UUID,
        device_id: UUID,
    ) -> tuple[Account, AccountMembership, AccountDeviceAccess] | EmptyType:
        row = (
            await db.execute(
                select(self.model, AccountMembership, AccountDeviceAccess)
                .join(AccountMembership, AccountMembership.account_id == self.model.id)
                .join(
                    AccountDeviceAccess,
                    AccountDeviceAccess.account_id == self.model.id,
                )
                .where(
                    self.model.id == account_id,
                    self.model.kind == "independent",
                    AccountMembership.user_id == user_id,
                    AccountMembership.status == "active",
                    AccountDeviceAccess.device_id == device_id,
                )
                .with_for_update(
                    read=True,
                    of=[self.model, AccountMembership, AccountDeviceAccess],
                )
                .execution_options(populate_existing=True)
            )
        ).one_or_none()

        return (row[0], row[1], row[2]) if row is not None else Empty


class AccountMembershipDAO(DAO[AccountMembership, BaseModel, BaseModel]):
    async def count_active(self, db: AsyncSession, account_id: UUID) -> int:
        return await self.count(
            db,
            select(self.model).where(
                self.model.account_id == account_id, self.model.status == "active"
            ),
        )

    async def page(
        self, db: AsyncSession, account_id: UUID, offset: int, shows: int
    ) -> tuple[list[AccountMembership], int]:
        statement = select(self.model).where(self.model.account_id == account_id)
        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(self.model.user_id),
            offset=offset,
            limit=shows,
        )

    async def set_status(
        self,
        db: AsyncSession,
        row: AccountMembership,
        status: str,
        now: datetime,
        *,
        commit: bool = True,
    ) -> AccountMembership:
        row.status = status
        row.version += 1
        row.date_updated = now

        await self.flush(db)

        if commit:
            await db.commit()

        return row

    async def set_clinical_permissions(
        self,
        db: AsyncSession,
        row: AccountMembership,
        permissions: dict[str, str],
        now: datetime,
    ) -> AccountMembership:
        for name, value in permissions.items():
            setattr(row, name, value)

        row.version += 1
        row.date_updated = now
        await self.flush(db)

        return row

    async def set_billing_permissions(
        self,
        db: AsyncSession,
        row: AccountMembership,
        permissions: dict[str, str],
        now: datetime,
    ) -> AccountMembership:
        for name, value in permissions.items():
            setattr(row, name, value)

        row.version += 1
        row.date_updated = now
        await self.flush(db)

        return row

    async def set_clinical_document_permissions(
        self,
        db: AsyncSession,
        row: AccountMembership,
        permissions: dict[str, str],
        now: datetime,
    ) -> AccountMembership:
        for name, value in permissions.items():
            setattr(row, name, value)

        row.version += 1
        row.date_updated = now
        await self.flush(db)

        return row

    async def set_inventory_permissions(
        self,
        db: AsyncSession,
        row: AccountMembership,
        permissions: dict[str, str],
        now: datetime,
    ) -> AccountMembership:
        for name, value in permissions.items():
            setattr(row, name, value)

        row.version += 1
        row.date_updated = now
        await self.flush(db)

        return row

    async def set_permissions(
        self,
        db: AsyncSession,
        row: AccountMembership,
        permissions: dict[str, str],
        now: datetime,
    ) -> AccountMembership:
        for name, value in permissions.items():
            setattr(row, name, value)

        row.version += 1
        row.date_updated = now
        await self.flush(db)

        return row

    async def create_membership(
        self,
        db: AsyncSession,
        account_id: UUID,
        user_id: UUID,
        now: datetime,
        *,
        commit: bool = True,
    ) -> AccountMembership:
        membership = await self.add(
            db,
            self.model(
                account_id=account_id,
                user_id=user_id,
                date_added=now,
                date_updated=now,
            ),
        )

        if commit:
            await db.commit()

        return membership

    async def active_counts_by_account(self, db: AsyncSession) -> dict[UUID, int]:
        rows = await db.execute(
            select(self.model.account_id, func.count())
            .where(self.model.status == "active")
            .group_by(self.model.account_id)
        )
        return {account_id: int(count) for account_id, count in rows.all()}


class ProfessionalDAO(DAO[Professional, BaseModel, BaseModel]):
    async def for_account(
        self, db: AsyncSession, account_id: UUID, professional_id: UUID
    ) -> Row[Professional, str, str] | None:
        return (
            await db.execute(
                select(self.model, AccountProfessional.status, AccountMembership.status)
                .join(
                    AccountProfessional,
                    AccountProfessional.professional_id == self.model.id,
                )
                .join(
                    AccountMembership,
                    (AccountMembership.account_id == AccountProfessional.account_id)
                    & (AccountMembership.user_id == self.model.user_id),
                )
                .where(
                    AccountProfessional.account_id == account_id,
                    self.model.id == professional_id,
                )
                .execution_options(populate_existing=True)
            )
        ).one_or_none()

    async def catalog_accounts(
        self, db: AsyncSession, user_id: UUID, source_account_id: UUID
    ) -> list[UUID]:
        professional_id = (
            select(AccountProfessional.professional_id)
            .where(
                AccountProfessional.account_id == source_account_id,
                AccountProfessional.user_id == user_id,
            )
            .scalar_subquery()
        )
        return list(
            (
                await db.scalars(
                    select(AccountProfessional.account_id)
                    .join(Account, Account.id == AccountProfessional.account_id)
                    .where(
                        AccountProfessional.professional_id == professional_id,
                        Account.owner_user_id == user_id,
                    )
                    .order_by(AccountProfessional.account_id)
                )
            ).all()
        )

    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        offset: int,
        shows: int,
        status: str | None = None,
    ) -> tuple[list[Professional], int]:
        statement = (
            select(self.model)
            .join(
                AccountProfessional,
                AccountProfessional.professional_id == self.model.id,
            )
            .where(AccountProfessional.account_id == account_id)
        )

        if status is not None:
            statement = statement.where(self.model.status == status)

        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(self.model.id),
            offset=offset,
            limit=shows,
        )

    async def lock_for_account(self, db: AsyncSession, account_id: UUID) -> None:
        await db.scalars(
            select(self.model)
            .join(
                AccountProfessional,
                AccountProfessional.professional_id == self.model.id,
            )
            .where(AccountProfessional.account_id == account_id)
            .order_by(self.model.id)
            .with_for_update(of=self.model)
            .execution_options(populate_existing=True)
        )

    async def revise(
        self,
        db: AsyncSession,
        professional_id: UUID,
        changes: dict[str, object],
    ) -> Professional:
        professional = await self.get_for_update(
            db, professional_id, execution_options={"populate_existing": True}
        )

        if professional is Empty:
            raise DAOError("El profesional que se va a actualizar no existe")

        return await self.update(
            db,
            professional_id,
            {
                **changes,
                "version": professional.version + 1,
            },
            commit=False,
        )

    async def rename(
        self, db: AsyncSession, professional_id: UUID, public_name: str
    ) -> Professional:
        return await self.revise(db, professional_id, {"public_name": public_name})


class AccountProfessionalDAO(DAO[AccountProfessional, BaseModel, BaseModel]):
    async def link(
        self,
        db: AsyncSession,
        account_id: UUID,
        professional_id: UUID,
        user_id: UUID,
        now: datetime,
        *,
        commit: bool = True,
    ) -> AccountProfessional:
        link = await self.add(
            db,
            self.model(
                account_id=account_id,
                professional_id=professional_id,
                user_id=user_id,
                date_added=now,
                date_updated=now,
            ),
        )

        if commit:
            await db.commit()

        return link


class AccountDeviceAccessDAO(DAO[AccountDeviceAccess, BaseModel, BaseModel]):
    async def page(
        self, db: AsyncSession, account_id: UUID, offset: int, shows: int
    ) -> tuple[list[AccountDeviceAccess], int]:
        statement = select(self.model).where(self.model.account_id == account_id)
        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(self.model.device_id),
            offset=offset,
            limit=shows,
        )

    async def set_status(
        self,
        db: AsyncSession,
        row: AccountDeviceAccess,
        status: str,
        user_id: UUID,
    ) -> AccountDeviceAccess:
        row.status = status
        row.changed_by_user_id = user_id
        row.version += 1

        await self.flush(db)

        return row

    async def register(
        self,
        db: AsyncSession,
        account_id: UUID,
        device_id: UUID,
        user_id: UUID,
        now: datetime,
        *,
        commit: bool = True,
    ) -> AccountDeviceAccess:
        access = await self.add(
            db,
            self.model(
                account_id=account_id,
                device_id=device_id,
                user_id=user_id,
                created_by_user_id=user_id,
                changed_by_user_id=user_id,
                date_added=now,
                date_updated=now,
            ),
        )

        if commit:
            await db.commit()

        return access


class AccountInvitationDAO(DAO[AccountInvitation, BaseModel, BaseModel]):
    async def get_by_token_hash(
        self,
        db: AsyncSession,
        token_hash: bytes,
        *,
        for_update: bool = False,
    ) -> AccountInvitation | EmptyType:
        return await self.get_by(
            db,
            where={"redeem_token_hash": token_hash},
            for_update=for_update,
            execution_options={"populate_existing": True},
        )

    async def resolve(
        self,
        db: AsyncSession,
        row: AccountInvitation,
        now: datetime,
        *,
        accepted_operation_id: UUID | None = None,
        invitee_user_id: UUID | None = None,
        commit: bool = True,
    ) -> AccountInvitation:
        row.status = "accepted" if accepted_operation_id is not None else "revoked"
        row.accepted_at = now if accepted_operation_id is not None else None
        row.accepted_operation_id = accepted_operation_id
        if (
            accepted_operation_id is not None
            and row.invitee_user_id is None
            and invitee_user_id is not None
        ):
            row.invitee_user_id = invitee_user_id
        row.date_updated = now
        row.version += 1

        await self.flush(db)

        if commit:
            await db.commit()

        return row

    async def page(
        self,
        db: AsyncSession,
        now: datetime,
        *,
        account_id: UUID | None = None,
        user_id: UUID | None = None,
        status: str | None = None,
        offset: int = 0,
        shows: int = 100,
    ) -> tuple[list[AccountInvitation], int]:
        effective_status = case(
            (
                (self.model.status == "pending") & (self.model.expires_at <= now),
                "expired",
            ),
            else_=self.model.status,
        )
        statement = select(self.model)

        if account_id is not None:
            statement = statement.where(self.model.account_id == account_id)

        if user_id is not None:
            statement = statement.where(self.model.invitee_user_id == user_id)

        if status is not None:
            statement = statement.where(effective_status == status)

        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(self.model.id),
            offset=offset,
            limit=shows,
        )


dao_accounts = AccountDAO(Account)
dao_memberships = AccountMembershipDAO(AccountMembership)
dao_professionals = ProfessionalDAO(Professional)
dao_account_professionals = AccountProfessionalDAO(AccountProfessional)
dao_account_devices = AccountDeviceAccessDAO(AccountDeviceAccess)
dao_invitations = AccountInvitationDAO(AccountInvitation)
