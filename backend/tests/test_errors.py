# SPDX-License-Identifier: Apache-2.0
"""RFC 7807 problem+json error handling tests."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient
from libreschedule.errors import PROBLEM_MEDIA_TYPE, ProblemError, install_error_handlers
from libreschedule.logging import JsonFormatter
from libreschedule.main import RequestIdMiddleware

from tests.logging_utils import ListHandler


def test_unknown_route_returns_problem_json_404(client: TestClient) -> None:
    response = client.get("/no-such-route")
    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    body = response.json()
    assert body["status"] == 404
    assert body["code"] == "not_found"
    assert body["type"] == "about:blank"
    assert body["title"]
    assert body["detail"]


def test_wrong_method_returns_problem_json_405(client: TestClient) -> None:
    response = client.post("/healthz")
    assert response.status_code == 405
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert response.json()["code"] == "method_not_allowed"


def _isolated_app() -> FastAPI:
    test_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    test_app.add_middleware(RequestIdMiddleware)
    install_error_handlers(test_app)
    return test_app


def test_problem_error_renders_code_detail_and_errors() -> None:
    test_app = _isolated_app()

    @test_app.get("/problem")
    def problem() -> None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Request body is invalid.",
            errors=[{"field": "name", "code": "missing_required", "message": "Required."}],
        )

    client = TestClient(test_app, raise_server_exceptions=False)
    response = client.get("/problem")
    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    body = response.json()
    assert body["code"] == "validation_error"
    assert body["status"] == 422
    assert body["detail"] == "Request body is invalid."
    assert body["errors"] == [
        {"field": "name", "code": "missing_required", "message": "Required."}
    ]


def test_unhandled_exception_returns_500_without_stack_trace_or_sql() -> None:
    test_app = _isolated_app()

    @test_app.get("/boom")
    def boom() -> None:
        raise RuntimeError("SELECT secret_column FROM users -- password_hash=abc")

    client = TestClient(test_app, raise_server_exceptions=False)
    response = client.get("/boom")
    assert response.status_code == 500
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    body = response.json()
    assert body["code"] == "internal_error"
    assert body["status"] == 500
    lowered = response.text.lower()
    assert "select" not in lowered
    assert "secret_column" not in lowered
    assert "password_hash" not in lowered
    assert "traceback" not in lowered
    assert "runtimeerror" not in lowered


def test_unhandled_exception_is_logged_and_references_request_id() -> None:
    test_app = _isolated_app()

    @test_app.get("/boom")
    def boom() -> None:
        raise RuntimeError("boom")

    handler = ListHandler()
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("libreschedule.errors")
    logger.addHandler(handler)
    try:
        client = TestClient(test_app, raise_server_exceptions=False)
        response = client.get("/boom", headers={"X-Request-ID": "err-req-1"})
        assert response.status_code == 500
        assert response.json()["code"] == "internal_error"
        assert response.headers["x-request-id"] == "err-req-1"
        assert response.json()["request_id"] == "err-req-1"
        assert any("err-req-1" in message for message in handler.messages)
    finally:
        logger.removeHandler(handler)
