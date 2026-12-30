import asyncio
import logging
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import ORJSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException
from starlette.middleware.body_limit import RequestBodyLimitMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from src.api.api import router
from src.api.errors import (
    CorrelationMiddleware,
    database_error,
    http_error,
    validation_error,
)
from src.core.constants import (
    MAX_ATTACHMENT_BODY_BYTES,
    MAX_BODY_BYTES,
    MAX_EVIDENCE_BODY_BYTES,
)
from src.core.db import DAOError
from src.core.db.session import warm_pool
from src.core.services import (
    authentik,
    bcv_rates,
    garage_storage,
    kapso,
    oidc,
    openrouter_client,
    report_storage,
)
from src.core.services.cache import close_cache, get_cache
from src.core.services.pg_notifications import notifications
from src.settings.api_settings import api_settings
from src.settings.db_settings import db_settings

_logger = logging.getLogger(__name__)


def _warmup_static_catalogs() -> None:
    try:
        from src.api.accounts.domain.policies import (
            operation_policies,
            projection_audiences,
        )
        from src.api.analytics.domain.pediatric_vitals import _load_aap2017_bp_dataset
        from src.api.analytics.domain.references import (
            _load_intergrowth21_preterm_dataset,
            _load_who_dataset,
        )
        from src.api.clinical_records.domain.icd10 import load_icd10_catalog

        operation_policies()
        projection_audiences()
        load_icd10_catalog()
        _load_who_dataset()
        _load_intergrowth21_preterm_dataset()
        _load_aap2017_bp_dataset()
    except Exception as exc:  # noqa: BLE001 - best-effort startup warmup
        _logger.warning("Static catalog warmup failed: %s", exc)


@asynccontextmanager
async def listener_lifespan(app: FastAPI) -> AsyncGenerator[None]:
    uri = db_settings.SQLALCHEMY_DATABASE_URI
    cache = get_cache()
    await cache.start()
    warmup_task: asyncio.Task[None] | None = None

    try:
        if uri is not None:
            await notifications.start(uri)
            if api_settings.environment != "test":
                await warm_pool(min(6, db_settings.pool_size))
                warmup_task = asyncio.create_task(
                    asyncio.to_thread(_warmup_static_catalogs)
                )
        yield
    finally:
        if warmup_task is not None:
            warmup_task.cancel()
            with suppress(asyncio.CancelledError):
                await warmup_task
        for close_fn in (
            authentik.close_transports,
            oidc.close_transports,
            bcv_rates.close_transports,
            kapso.close_transports,
            openrouter_client.close_transports,
            garage_storage.close_transports,
            report_storage.close_clients,
        ):
            with suppress(Exception):
                await close_fn()
        await notifications.stop()
        await close_cache()


_UUID_SEGMENT = (
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_UUID7_SEGMENT = (
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-7[0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}"
)
_SUBSCRIPTION_EVIDENCE_PATH = re.compile(
    rf"^/v1/accounts/{_UUID_SEGMENT}/subscription/reports/{_UUID_SEGMENT}/evidence\Z"
)
_AI_CREDITS_EVIDENCE_PATH = re.compile(
    rf"^/v1/accounts/{_UUID7_SEGMENT}/ai-credits/topup-reports/{_UUID7_SEGMENT}/evidence\Z"
)
_REPORT_ATTACHMENT_PATH = re.compile(
    rf"^/v1/accounts/{_UUID_SEGMENT}/patients/{_UUID_SEGMENT}/report-attachments\Z"
)


class PathAwareBodyLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        default_max_bytes: int,
        upload_max_bytes: int,
        attachment_max_bytes: int = MAX_ATTACHMENT_BODY_BYTES,
    ) -> None:
        self._default = RequestBodyLimitMiddleware(app, max_body_size=default_max_bytes)
        self._upload = RequestBodyLimitMiddleware(app, max_body_size=upload_max_bytes)
        self._attachment = RequestBodyLimitMiddleware(
            app, max_body_size=attachment_max_bytes
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] == "http" and scope.get("method") == "POST":
            if _REPORT_ATTACHMENT_PATH.match(path) is not None:
                await self._attachment(scope, receive, send)
                return
            if (
                path == "/v1/patient/billing/reports"
                or _SUBSCRIPTION_EVIDENCE_PATH.match(path) is not None
                or _AI_CREDITS_EVIDENCE_PATH.match(path) is not None
            ):
                await self._upload(scope, receive, send)
                return
        await self._default(scope, receive, send)


app = FastAPI(
    title="Nightingale API",
    version="0.1.0",
    lifespan=listener_lifespan,
    default_response_class=ORJSONResponse,
    openapi_url="/openapi.json" if api_settings.environment != "production" else None,
    docs_url="/docs" if api_settings.environment != "production" else None,
    redoc_url="/redoc" if api_settings.environment != "production" else None,
)
app.include_router(router)
# Starlette 1.9 counts received bytes and enforces Content-Length before parsing.
# https://www.starlette.dev/middleware/#requestbodylimitmiddleware
app.add_middleware(
    PathAwareBodyLimitMiddleware,
    default_max_bytes=MAX_BODY_BYTES,
    upload_max_bytes=MAX_EVIDENCE_BODY_BYTES,
    attachment_max_bytes=MAX_ATTACHMENT_BODY_BYTES,
)
app.add_middleware(GZipMiddleware, minimum_size=2048, compresslevel=1)
app.add_middleware(CorrelationMiddleware)
app.add_exception_handler(RequestValidationError, validation_error)
app.add_exception_handler(SQLAlchemyError, database_error)
app.add_exception_handler(DAOError, database_error)
app.add_exception_handler(HTTPException, http_error)
app.add_middleware(
    CORSMiddleware,
    allow_origins=api_settings.cors_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", include_in_schema=False)
async def welcome():
    return {"message": "Bienvenido a Nightingale API"}
