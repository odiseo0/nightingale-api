from uuid import UUID, uuid7

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import ORJSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.core.constants import CORRELATION_ID
from src.core.db import DAOError
from src.core.schema import ApiError, FieldError


async def no_query_parameters(request: Request):
    if request.query_params:
        raise HTTPException(status_code=422)


async def request_correlation_id(request: Request):
    return request.state.correlation_id


async def request_client_key(request: Request) -> str:
    if request.client is not None and request.client.host:
        return request.client.host
    return "unknown"


def error_response(
    request: Request,
    status: int,
    code: str,
    message: str,
    details: list[FieldError] | None = None,
    headers: dict[str, str] | None = None,
):
    response_headers = dict(headers or {})

    if status == 401:
        response_headers.setdefault("WWW-Authenticate", "Bearer")

    error = ApiError(
        code=code,
        message=message,
        correlation_id=request.state.correlation_id,
        details=details or [],
    )

    # ORJSONResponse does not apply schema aliases; serialize them explicitly.
    # https://docs.pydantic.dev/latest/concepts/serialization/#python-mode
    return ORJSONResponse(
        error.model_dump(mode="json", by_alias=True),
        status_code=status,
        headers=response_headers,
    )


class CorrelationMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        correlation_id = uuid7()
        scope.setdefault("state", {})["correlation_id"] = correlation_id
        token = CORRELATION_ID.set(correlation_id)
        path: str = scope.get("path", "")
        suppress_413_body = False

        async def send_with_correlation(message: Message) -> None:
            nonlocal suppress_413_body
            msg_type = message["type"]

            if msg_type == "http.response.start":
                headers = MutableHeaders(scope=message)
                content_type = headers.get("content-type", "").lower()
                if message["status"] == 413 and not content_type.startswith(
                    "application/json"
                ):
                    suppress_413_body = True
                    return

                headers["X-Correlation-ID"] = str(correlation_id)

                if path.startswith("/v1/"):
                    headers["Cache-Control"] = "no-store"

                await send(message)
                return

            if msg_type == "http.response.body" and suppress_413_body:
                if not message.get("more_body", False):
                    error = ApiError(
                        code="REQUEST_TOO_LARGE",
                        message="El cuerpo supera el límite permitido",
                        correlation_id=correlation_id,
                        details=[],
                    )
                    headers = {"X-Correlation-ID": str(correlation_id)}
                    if path.startswith("/v1/"):
                        headers["Cache-Control"] = "no-store"
                    response = ORJSONResponse(
                        error.model_dump(mode="json", by_alias=True),
                        status_code=413,
                        headers=headers,
                    )
                    await response(scope, receive, send)
                return

            await send(message)

        try:
            await self.app(scope, receive, send_with_correlation)
        finally:
            CORRELATION_ID.reset(token)


async def correlate_request(request: Request, call_next):
    request.state.correlation_id = uuid7()
    token = CORRELATION_ID.set(request.state.correlation_id)

    try:
        response = await call_next(request)

        if response.status_code == 413:
            response = error_response(
                request,
                413,
                "REQUEST_TOO_LARGE",
                "El cuerpo supera el límite permitido",
            )
        response.headers["X-Correlation-ID"] = str(request.state.correlation_id)

        if request.url.path.startswith("/v1/"):
            response.headers["Cache-Control"] = "no-store"

        return response
    finally:
        CORRELATION_ID.reset(token)


async def validation_error(request: Request, error: RequestValidationError):
    details = []

    for item in error.errors():
        location = list(item["loc"])

        if item["type"] == "extra_forbidden":
            location = location[:-1]

        details.append(FieldError(loc=location, code=item["type"]))

    return error_response(
        request, 422, "VALIDATION_ERROR", "La entrada no es válida", details
    )


async def database_error(request: Request, error: SQLAlchemyError | DAOError):
    return error_response(
        request, 503, "DEPENDENCY_UNAVAILABLE", "El servicio no está disponible"
    )


async def http_error(request: Request, error: HTTPException):
    if error.status_code in (401, 403, 404) and request.url.path.startswith("/v1/"):
        from src.api.audit.application.controls_cases import record_http_denial
        from src.core.db.session import async_session_factory

        header = request.headers.get("Authorization", "")
        scheme, _, credential = header.partition(" ")
        raw_account = request.path_params.get("account_id")

        try:
            account_id = UUID(str(raw_account)) if raw_account is not None else None
        except ValueError:
            account_id = None

        try:
            async with async_session_factory() as db:
                await record_http_denial(
                    db,
                    credential if scheme.lower() == "bearer" else None,
                    account_id,
                    request.state.correlation_id,
                )
        except DAOError, SQLAlchemyError, OSError, TimeoutError:
            # A failed audit store cannot change a denial into access, or mask
            # the original HTTP result. Successful effects use atomic auditing.
            pass

    codes = {
        401: "AUTHENTICATION_REQUIRED",
        402: "INSUFFICIENT_AI_CREDITS",
        403: "PERMISSION_DENIED",
        404: "NOT_FOUND",
        409: "CONFLICT",
        410: "RESULT_EXPIRED",
        413: "REQUEST_TOO_LARGE",
        422: "VALIDATION_ERROR",
        429: "CONNECTION_LIMIT",
        502: "AI_PROVIDER_ERROR",
        503: "DEPENDENCY_UNAVAILABLE",
    }

    return error_response(
        request,
        error.status_code,
        error.detail
        if error.status_code in (402, 403, 404, 409, 410, 413, 422, 429, 502, 503)
        and error.detail
        in {
            "NO_CHANGES",
            "INVALID_STATE_TRANSITION",
            "ENCOUNTER_CLOSED",
            "PARENT_GUIDANCE_HUB_FORBIDDEN",
            "MEDICAL_LEAVE_HUB_FORBIDDEN",
            "MEDICAL_CERTIFICATE_HUB_FORBIDDEN",
            "SPECIALIST_REFERRAL_HUB_FORBIDDEN",
            "INFORMED_CONSENT_HUB_FORBIDDEN",
            "VACCINATION_CERTIFICATE_HUB_FORBIDDEN",
            "DOCUMENT_NOT_ISSUED",
            "DOCUMENT_ID_MISMATCH",
            "ARTIFACT_RENDER_FAILED",
            "ARTIFACT_STORAGE_MISSING",
            "QR_SIGNING_KEY_NOT_CONFIGURED",
            "SEAT_LIMIT_REACHED",
            "PRICE_NOT_DEFINED",
            "CHARGE_NOT_DRAFT",
            "CHARGE_NOT_ISSUED",
            "CHARGE_HAS_ACTIVE_PAYMENTS",
            "PAYMENT_EXCEEDS_BALANCE",
            "PAYMENT_MISMATCH",
            "REPORT_NOT_PENDING",
            "EVIDENCE_ALREADY_PRESENT",
            "EVIDENCE_TOO_LARGE",
            "RATE_DATE_EXISTS",
            "RATE_UNAVAILABLE",
            "PAYMENT_ALREADY_ANNULLED",
            "GRANT_ANCHOR_EXPIRED",
            "SUBSCRIPTION_SUSPENDED",
            "ALREADY_EXISTS",
            "IDEMPOTENCY_CONFLICT",
            "REQUEST_IN_FLIGHT",
            "INSUFFICIENT_AI_CREDITS",
            "AI_PROVIDER_NOT_CONFIGURED",
            "AI_PROVIDER_RATE_LIMITED",
            "AI_PROVIDER_ZDR_UNAVAILABLE",
            "AI_PROVIDER_TIMEOUT",
            "AI_PROVIDER_ERROR",
            "STORAGE_UNAVAILABLE",
            "invalid_size",
            "invalid_type",
            "SHA256_MISMATCH",
            "INVALID_ATTACHMENT_CONTENT",
            "VERSION_CONFLICT",
            "CURSOR_EXPIRED",
            "SNAPSHOT_EXPIRED",
            "SNAPSHOT_SCOPE_CHANGED",
            "RESULT_EXPIRED",
        }
        else codes.get(error.status_code, "REQUEST_ERROR"),
        "No se puede completar la petición",
        headers=error.headers,
    )
