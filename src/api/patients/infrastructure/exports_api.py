from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import AccountNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.errors import no_query_parameters, request_correlation_id
from src.api.patients.application.export_cases import prepare_patients_csv_export
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError

router = APIRouter(
    prefix="/v1/accounts/{account_id}/exports",
    tags=["exports"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get(
    "/patients.csv",
    operation_id="exportAccountPatientsCsv",
    response_class=StreamingResponse,
    response_model=None,
    dependencies=[Depends(no_query_parameters)],
    responses={200: {"content": {"text/csv": {}}}},
)
async def export_patients_csv(
    account_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    correlation_id: Annotated[UUID7, Depends(request_correlation_id)],
) -> StreamingResponse:
    result = await prepare_patients_csv_export(
        db,
        authorization.credentials if authorization else None,
        account_id,
        correlation_id,
    )

    match result:
        case Ok(stream):
            return StreamingResponse(
                stream,
                media_type="text/csv; charset=utf-8",
                headers={
                    "Content-Disposition": f'attachment; filename="patients-{account_id}.csv"'
                },
            )
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)
