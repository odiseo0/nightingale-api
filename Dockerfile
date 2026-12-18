# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# Builder: resolves locked dependencies and builds the project wheel with uv.
# Only build tooling lives here; nothing from this stage ships except .venv.
# ---------------------------------------------------------------------------
FROM ghcr.io/astral-sh/uv:python3.15-alpine AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# git is required for the aioaws @ git+... dependency; native deps have musllinux wheels.
RUN apk add --no-cache git

# Install third-party dependencies first so source changes reuse this cached layer.
# Source: https://docs.astral.sh/uv/guides/integration/docker/#caching
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

COPY pyproject.toml uv.lock README.md ./
COPY src ./src

# --no-dev drops test tooling; --no-editable installs the built wheel so the
# runtime image needs no source copy at all.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# ---------------------------------------------------------------------------
# Runtime: minimal Alpine image with only the virtualenv (app + dependencies).
# ---------------------------------------------------------------------------
FROM python:3.15-alpine AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Create app user and writable local attachment dir before copying .venv to avoid chown layer duplication.
RUN addgroup -S app \
    && adduser -S -G app -h /home/app app \
    && mkdir -p /app/.tmp/attachments \
    && chown -R app:app /app/.tmp

COPY --from=builder /app/.venv /app/.venv

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/health/live',timeout=4)" || exit 1

CMD ["sh", "-c", "exec uvicorn src.application:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${WEB_CONCURRENCY:-2} --timeout-graceful-shutdown 5"]
