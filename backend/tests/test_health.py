# SPDX-License-Identifier: Apache-2.0
"""AC-2: /healthz 200 without auth; /readyz 200 only when DB reachable and at head."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from libreschedule import readiness
from libreschedule.errors import ProblemError
from libreschedule.readiness import ReadinessStatus, check_schema_alignment, require_ready


def test_healthz_returns_200_without_auth(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "set-cookie" not in response.headers
    assert "www-authenticate" not in response.headers


def test_healthz_does_not_touch_database(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _boom(*args: object, **kwargs: object) -> object:
        raise AssertionError("/healthz must not touch the database")

    monkeypatch.setattr(readiness, "get_engine", _boom)
    monkeypatch.setattr(readiness, "get_alembic_head", _boom)
    response = client.get("/healthz")
    assert response.status_code == 200


def test_readyz_returns_200_when_db_at_head(client: TestClient, app_instance: FastAPI) -> None:
    app_instance.dependency_overrides[require_ready] = lambda: None
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readyz_503_problem_json_when_db_unreachable(
    client: TestClient, app_instance: FastAPI
) -> None:
    def _db_down() -> None:
        raise ProblemError(status=503, code="db_unavailable", detail="Database is unavailable.")

    app_instance.dependency_overrides[require_ready] = _db_down
    response = client.get("/readyz")
    assert response.status_code == 503
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["status"] == 503
    assert body["code"] == "db_unavailable"
    assert body["title"]
    assert body["detail"]
    text = response.text.lower()
    assert "select" not in text
    assert "traceback" not in text


def test_readyz_503_problem_json_when_migration_behind(
    client: TestClient, app_instance: FastAPI
) -> None:
    def _behind() -> None:
        status: ReadinessStatus = check_schema_alignment("0000_previous", "0001_baseline")
        assert not status.ok
        raise ProblemError(
            status=503,
            code=status.code or "migration_behind",
            detail=status.detail or "Database schema is not at the latest migration.",
        )

    app_instance.dependency_overrides[require_ready] = _behind
    response = client.get("/readyz")
    assert response.status_code == 503
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["status"] == 503
    assert body["code"] == "migration_behind"
    assert "0000_previous" not in response.text
    assert "select" not in response.text.lower()
