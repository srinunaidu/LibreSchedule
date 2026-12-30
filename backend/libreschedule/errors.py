# SPDX-License-Identifier: Apache-2.0
"""RFC 7807 ``application/problem+json`` error handling."""

from __future__ import annotations

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("libreschedule.errors")

PROBLEM_MEDIA_TYPE = "application/problem+json"
PROBLEM_TYPE = "about:blank"


class ProblemError(Exception):
    """Domain error rendered as an RFC 7807 problem document."""

    def __init__(
        self,
        status: int,
        code: str,
        detail: str,
        *,
        title: str | None = None,
        headers: dict[str, str] | None = None,
        errors: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.title = title or _default_title(status)
        self.headers = headers
        self.errors = errors


def _default_title(status: int) -> str:
    try:
        return HTTPStatus(status).phrase
    except ValueError:
        return "Error"


def problem_response(
    *,
    status: int,
    code: str,
    detail: str,
    title: str | None = None,
    request_id: str | None = None,
    errors: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build a problem+json response with a stable ``code`` extension."""
    body: dict[str, Any] = {
        "type": PROBLEM_TYPE,
        "title": title or _default_title(status),
        "status": status,
        "code": code,
        "detail": detail,
    }
    if request_id:
        body["request_id"] = request_id
    if errors:
        body["errors"] = errors
    response_headers = dict(headers or {})
    if request_id:
        response_headers.setdefault("X-Request-ID", request_id)
    return JSONResponse(
        status_code=status,
        content=body,
        media_type=PROBLEM_MEDIA_TYPE,
        headers=response_headers,
    )


def _request_id(request: Request) -> str | None:
    state = request.scope.get("state")
    if isinstance(state, dict):
        value = state.get("request_id")
        if isinstance(value, str):
            return value
    return None


_STATUS_CODES = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    423: "account_locked",
    429: "rate_limited",
    500: "internal_error",
    503: "service_unavailable",
}

# Stable problem+json ``code`` values introduced by B02 (see contract §4/§7).
CODE_CSRF_FAILURE = "csrf_failure"
CODE_EMAIL_EXISTS = "email_exists"
CODE_INVALID_CREDENTIALS = "invalid_credentials"
CODE_PASSWORD_CHANGE_REQUIRED = "password_change_required"
CODE_ACCOUNT_LOCKED = "account_locked"
CODE_INVALID_TOKEN = "invalid_token"
CODE_INVALID_TRANSITION = "invalid_transition"


async def problem_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Handle ``ProblemError`` raised by route/dependency code."""
    assert isinstance(exc, ProblemError)  # noqa: S101 - handler registered for this type
    return problem_response(
        status=exc.status,
        code=exc.code,
        detail=exc.detail,
        title=exc.title,
        request_id=_request_id(request),
        errors=exc.errors,
        headers=exc.headers,
    )


async def http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Render Starlette/FastAPI HTTP exceptions as problem+json."""
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101 - registered for this type
    code = _STATUS_CODES.get(exc.status_code, "http_error")
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return problem_response(
        status=exc.status_code,
        code=code,
        detail=detail,
        request_id=_request_id(request),
        headers=dict(exc.headers) if exc.headers else None,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log the real error server-side; return a generic 500 without internals."""
    request_id = _request_id(request)
    logger.error(
        "unhandled_exception",
        exc_info=exc,
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "error_type": type(exc).__name__,
        },
    )
    return problem_response(
        status=500,
        code="internal_error",
        detail="An unexpected error occurred. Reference the request id when contacting support.",
        request_id=request_id,
    )


def install_error_handlers(app: FastAPI) -> None:
    """Register RFC 7807 handlers on ``app``."""
    app.add_exception_handler(ProblemError, problem_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
