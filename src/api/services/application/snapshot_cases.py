from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import AccountContext, ProfessionalResponse
from src.api.services.application.offers_cases import offer_response
from src.api.services.domain.offers import (
    ServiceOfferPriceResponse,
    ServiceOfferResponse,
)
from src.api.services.domain.services import ServicePriceResponse, ServiceResponse
from src.api.services.repository.dao import (
    dao_offer_prices,
    dao_offers,
    dao_service_prices,
    dao_services,
)
from src.api.sync.domain.downloads import SyncItem
from src.core.db import DAOError
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def snapshot_services(
    db: AsyncSession,
    context: AccountContext,
    professionals: list[ProfessionalResponse],
    required_services: set[UUID],
) -> list[SyncItem]:
    items: list[SyncItem] = []
    offers, _ = await dao_offers.get_multi(
        db,
        where={"account_id": context.account.id},
        ordering=[("professional_id", False), ("service_id", False)],
        shows=None,
    )
    offer_services = await dao_services.by_ids(
        db, list({row.service_id for row in offers})
    )

    included_offers: set[tuple[UUID, UUID]] = set()
    for row in offers:
        service = offer_services.get(row.service_id)

        if service is None:
            raise DAOError("La oferta no tiene servicio")

        if (
            row.status != "active" or service.status != "active"
        ) and row.service_id not in required_services:
            continue

        included_offers.add((row.professional_id, row.service_id))
        state = ServiceOfferResponse.model_validate(offer_response(row, service))
        items.append(
            SyncItem(
                entity_type="service_offer",
                entity_key={
                    "professionalId": row.professional_id,
                    "serviceId": row.service_id,
                },
                entity_version=row.version,
                state=state,
            )
        )

    if context.owner:
        own = [row.id for row in professionals if row.user_id == context.actor.user_id]
        services, _ = await dao_services.get_multi(
            db, where={"professional_id": own}, ordering=[("id", False)], shows=None
        )
        items.extend(
            SyncItem(
                entity_type="service",
                entity_key=row.id,
                entity_version=row.version,
                state=ServiceResponse.model_validate(row),
            )
            for row in services
        )
        items.extend(
            SyncItem(
                entity_type="service_price",
                entity_key=row.service_id,
                entity_version=row.version,
                state=ServicePriceResponse.model_validate(row),
            )
            for row in await dao_service_prices.of_services(db, own)
        )

    items.extend(
        SyncItem(
            entity_type="service_offer_price",
            entity_key={
                "professionalId": row.professional_id,
                "serviceId": row.service_id,
            },
            entity_version=row.version,
            state=ServiceOfferPriceResponse.model_validate(row),
        )
        for row in await dao_offer_prices.of_account(db, context.account.id)
        if (row.professional_id, row.service_id) in included_offers
    )

    return items
