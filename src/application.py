import asyncio
import logging
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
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
from src.api.subscriptions.application.quote_cases import sync_official_bcv_rate_once
from src.core.constants import MAX_BODY_BYTES, MAX_EVIDENCE_BODY_BYTES
from src.core.db import DAOError
from src.core.db.session import async_session_factory, warm_pool
from src.core.services.cache import close_cache, get_cache
from src.core.services.pg_notifications import notifications
from src.settings.api_settings import api_settings
from src.settings.db_settings import db_settings

_logger = logging.getLogger(__name__)


async def _bcv_sync_loop() -> None:
    while True:
        try:
            inserted = await sync_official_bcv_rate_once(
                async_session_factory,
                bcv_url=api_settings.bcv_primary_url,
                fallback_url=api_settings.bcv_fallback_url,
                history_url=api_settings.bcv_history_url,
                ca_bundle=api_settings.bcv_ca_bundle,
            )
            if inserted:
                _logger.info("Synchronized official BCV exchange rate")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - keep daemon loop alive on transient failures
            _logger.warning("Automatic BCV sync iteration failed: %s", exc)
        await asyncio.sleep(api_settings.bcv_sync_interval_seconds)


@asynccontextmanager
async def listener_lifespan(app: FastAPI) -> AsyncGenerator[None]:
    uri = db_settings.SQLALCHEMY_DATABASE_URI
    cache = get_cache()
    await cache.start()
    bcv_task: asyncio.Task[None] | None = None

    try:
        if uri is not None:
            await notifications.start(uri)
            if api_settings.environment != "test":
                await warm_pool(4)
                if api_settings.bcv_sync_enabled:
                    bcv_task = asyncio.create_task(_bcv_sync_loop())
        yield
    finally:
        if bcv_task is not None:
            bcv_task.cancel()
            with suppress(asyncio.CancelledError):
                await bcv_task
        await notifications.stop()
        await close_cache()


_SUBSCRIPTION_EVIDENCE_PATH = re.compile(
    r"^/v1/accounts/[0-9a-fA-F-]+/subscription/reports/[0-9a-fA-F-]+/evidence$"
)


class PathAwareBodyLimitMiddleware:
    def __init__(
        self, app: ASGIApp, default_max_bytes: int, upload_max_bytes: int
    ) -> None:
        self._default = RequestBodyLimitMiddleware(app, max_body_size=default_max_bytes)
        self._upload = RequestBodyLimitMiddleware(app, max_body_size=upload_max_bytes)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if (
            scope["type"] == "http"
            and scope.get("method") == "POST"
            and (
                path == "/v1/patient/billing/reports"
                or _SUBSCRIPTION_EVIDENCE_PATH.match(path) is not None
            )
        ):
            await self._upload(scope, receive, send)
            return
        await self._default(scope, receive, send)


app = FastAPI(
    title="Nightingale API",
    version="0.1.0",
    lifespan=listener_lifespan,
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
)
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=4)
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
