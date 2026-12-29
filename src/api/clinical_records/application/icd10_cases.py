from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.application.accounts_cases import (
    account_context,
    get_account_context,
)
from src.api.accounts.domain.errors import AccountNotFound, AccountObjectNotFound
from src.api.accounts.domain.policies import clinical_level_allows
from src.api.authorization.application.authorization_cases import authenticate
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.clinical_records.domain.icd10 import (
    Icd10EntryResponse,
    Icd10Query,
    search_icd10_catalog,
)
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import PaginatedResponse

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


_DEFAULT_AUTHENTICATE = authenticate
_DEFAULT_ACCOUNT_CONTEXT = account_context


async def search_icd10(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    query: Icd10Query,
) -> Result[
    PaginatedResponse[Icd10EntryResponse],
    InvalidCredential | AccountNotFound | AccountObjectNotFound | AccessDenied,
]:
    async with transaction(db):
        if (
            authenticate is not _DEFAULT_AUTHENTICATE
            or account_context is not _DEFAULT_ACCOUNT_CONTEXT
        ):
            identity = await authenticate(db, credential)
            if isinstance(identity, Err):
                return identity
            scope = await account_context(
                db, identity.value, account_id, require_device=True
            )
        else:
            scope = await get_account_context(
                db, credential, account_id, require_device=True
            )
        if isinstance(scope, Err):
            return scope

        if scope.value.account.status != "active" or not (
            clinical_level_allows(scope.value, "conditions", "read")
            or clinical_level_allows(scope.value, "encounters", "read")
        ):
            return Err(AccessDenied())

    items, total = search_icd10_catalog(query.q, query.page, query.shows)
    return Ok(PaginatedResponse[Icd10EntryResponse](items=items, total=total))
