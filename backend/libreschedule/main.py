# SPDX-License-Identifier: Apache-2.0
"""FastAPI application entry point for LibreSchedule."""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi import Depends, FastAPI, Request, Response
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware

from libreschedule.api.v1.router import api_router
from libreschedule.config import get_settings
from libreschedule.core.jobs import register_builtin_handlers
from libreschedule.errors import install_error_handlers
from libreschedule.logging import configure_logging, request_id_var
from libreschedule.readiness import require_ready

logger = logging.getLogger("libreschedule.access")

REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ReadinessResponse(BaseModel):
    status: Literal["ready"] = "ready"


class ProblemDocument(BaseModel):
    """RFC 7807 problem document shape (for OpenAPI responses)."""

    type: str
    title: str
    status: int
    code: str
    detail: str
    request_id: str | None = None


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Assign/propagate ``X-Request-ID`` and emit one JSON access log per request."""

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        incoming = request.headers.get("x-request-id")
        request_id = (
            incoming if incoming and REQUEST_ID_PATTERN.fullmatch(incoming) else uuid.uuid4().hex
        )
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.info(
                "http_request",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = request_id
        return response


def create_app() -> FastAPI:
    """Build the FastAPI application (no DB connection at construction)."""
    settings = get_settings()
    configure_logging(settings.log_level)
    register_builtin_handlers()

    app = FastAPI(
        title="LibreSchedule API",
        description="Self-hosted workforce scheduling API.",
        version=settings.app_version,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = settings
    app.add_middleware(RequestIdMiddleware)
    install_error_handlers(app)
    app.include_router(api_router, prefix="/api/v1")

    @app.get(
        "/healthz",
        operation_id="healthz",
        summary="Liveness probe (no auth, no DB call)",
        response_model=HealthResponse,
        tags=["health"],
    )
    def healthz() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get(
        "/readyz",
        operation_id="readyz",
        summary="Readiness probe (DB reachable and schema at Alembic head)",
        response_model=ReadinessResponse,
        responses={503: {"model": ProblemDocument, "description": "Not ready"}},
        tags=["health"],
    )
    def readyz(_ready: None = Depends(require_ready)) -> ReadinessResponse:
        return ReadinessResponse(status="ready")

    return app


app: FastAPI = create_app()
