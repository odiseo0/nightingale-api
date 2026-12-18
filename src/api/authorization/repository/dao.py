from datetime import datetime
from uuid import UUID, uuid7

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.authorization.domain.authorization import ExternalIdentity
from src.core.db import DAO, DAOError
from src.core.db.dao import catch_sqlalchemy_exception
from src.core.schema import BaseModel
from src.core.utils.utils import Empty, EmptyType, datetime_now

from .models import AppUser, Device, DeviceToken


class AppUserDAO(DAO[AppUser, BaseModel, BaseModel]):
    async def lock_identified(self, db: AsyncSession, user_ids: list[UUID]) -> None:
        await db.scalars(
            select(self.model)
            .where(self.model.id.in_(user_ids))
            .order_by(self.model.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def get_identified(
        self, db: AsyncSession, user_ids: list[UUID]
    ) -> list[AppUser]:
        return list(
            (
                await db.scalars(select(self.model).where(self.model.id.in_(user_ids)))
            ).all()
        )

    async def get_server_time(self, db: AsyncSession) -> datetime:
        return datetime_now()

    async def get_or_create(
        self,
        db: AsyncSession,
        identity: ExternalIdentity,
        now: datetime,
        *,
        commit: bool = True,
    ) -> AppUser:
        statement = (
            insert(self.model)
            .values(
                id=uuid7(),
                oidc_issuer=identity.issuer,
                oidc_subject=identity.subject,
                display_name=identity.display_name,
                date_added=now,
                date_updated=now,
            )
            .on_conflict_do_nothing(
                index_elements=[self.model.oidc_issuer, self.model.oidc_subject]
            )
        )

        with catch_sqlalchemy_exception():
            await db.execute(statement)

            if commit:
                await db.commit()

        # Refresh after waiting for the identity lock; cached state can be revoked.
        # https://docs.sqlalchemy.org/en/21/orm/queryguide/api.html#populate-existing
        user = await db.scalar(
            select(self.model)
            .where(
                self.model.oidc_issuer == identity.issuer,
                self.model.oidc_subject == identity.subject,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if user is None:
            raise DAOError("La identidad creada no pudo recuperarse")

        return user


class DeviceDAO(DAO[Device, BaseModel, BaseModel]):
    async def get_identified(
        self, db: AsyncSession, device_ids: list[UUID]
    ) -> list[Device]:
        return list(
            (
                await db.scalars(
                    select(self.model).where(self.model.id.in_(device_ids))
                )
            ).all()
        )

    async def get_owned_for_update(
        self,
        db: AsyncSession,
        device_id: UUID,
        user_id: UUID,
    ) -> Device | EmptyType:
        device = await db.scalar(
            select(self.model)
            .where(self.model.id == device_id, self.model.user_id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        return device if device is not None else Empty


class DeviceTokenDAO(DAO[DeviceToken, BaseModel, BaseModel]):
    async def get_authenticated_for_share(
        self, db: AsyncSession, token_id: UUID
    ) -> tuple[DeviceToken, Device, AppUser] | EmptyType:
        row = (
            await db.execute(
                select(AppUser, Device, self.model)
                .join(Device, Device.user_id == AppUser.id)
                .join(
                    self.model,
                    (self.model.device_id == Device.id)
                    & (self.model.user_id == AppUser.id),
                )
                .where(self.model.id == token_id)
                .with_for_update(read=True, of=[AppUser, Device, self.model])
                .execution_options(populate_existing=True)
            )
        ).one_or_none()

        return (row[2], row[1], row[0]) if row is not None else Empty

    async def revoke_for_device(
        self,
        db: AsyncSession,
        device_id: UUID,
        now: datetime,
        *,
        commit: bool = True,
    ) -> None:
        statement = (
            update(self.model)
            .where(self.model.device_id == device_id, self.model.revoked_at.is_(None))
            .values(revoked_at=now)
        )

        with catch_sqlalchemy_exception():
            await db.execute(statement)

            if commit:
                await db.commit()


dao_users = AppUserDAO(AppUser)
dao_devices = DeviceDAO(Device)
dao_device_tokens = DeviceTokenDAO(DeviceToken)
