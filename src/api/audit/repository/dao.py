from datetime import datetime
from uuid import UUID

from sqlalchemy import bindparam, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.audit.domain.audit import AuditQuery
from src.core.db import DAO
from src.core.schema import BaseModel
from src.core.utils.utils import Empty, EmptyType, datetime_now

from .models import AuditEvent


class AuditEventDAO(DAO[AuditEvent, BaseModel, BaseModel]):
    async def get_server_time(self, db: AsyncSession) -> datetime:
        return datetime_now()

    async def stage(
        self, db: AsyncSession, values: dict[str, object], *, flush: bool = False
    ) -> None:
        await self.add(db, self.model(**values), flush=flush)

    async def page(
        self, db: AsyncSession, account_id: UUID, query: AuditQuery
    ) -> tuple[list[AuditEvent], int]:
        statement = select(self.model).where(self.model.account_id == account_id)

        if query.from_ is not None:
            statement = statement.where(self.model.occurred_at >= query.from_)

        if query.until is not None:
            statement = statement.where(self.model.occurred_at < query.until)

        if query.action is not None:
            statement = statement.where(self.model.action == query.action)

        if query.object_type is not None:
            statement = statement.where(self.model.object_type == query.object_type)

        if query.object_id is not None:
            statement = statement.where(
                self.model.object_key
                == bindparam("object_key_filter", str(query.object_id), type_=JSONB)
            )

        ordered = statement.order_by(self.model.occurred_at, self.model.id)
        return await self.paginate(
            db,
            statement,
            ordered=ordered,
            offset=(query.page - 1) * query.shows,
            limit=query.shows,
        )

    async def find_control_by_correlation(
        self,
        db: AsyncSession,
        account_id: UUID,
        action: str,
        correlation_id: UUID,
    ) -> AuditEvent | EmptyType:
        row = await db.scalar(
            select(self.model).where(
                self.model.account_id == account_id,
                self.model.action == action,
                self.model.correlation_id == correlation_id,
                self.model.outcome == "accepted",
            )
        )

        return Empty if row is None else row


dao_events = AuditEventDAO(AuditEvent)
