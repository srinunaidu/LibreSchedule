# SPDX-License-Identifier: Apache-2.0
"""B20 RBAC tests (live PostgreSQL)."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.main import app
from libreschedule.models import User
from sqlalchemy import text
from sqlalchemy.orm import Session as OrmSession

requires_live_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"
)
PASSWORD = "CorrectHorseBatteryStaple"


@pytest.fixture(scope="session", autouse=True)
def _migrate() -> Iterator[None]:
    if os.environ.get("DATABASE_URL"):
        from alembic import command
        from alembic.config import Config
        from libreschedule.db import find_alembic_ini

        command.upgrade(Config(str(find_alembic_ini())), "head")
    yield


@pytest.fixture(autouse=True)
def _clean_tables() -> Iterator[None]:
    if os.environ.get("DATABASE_URL"):
        with get_engine().begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE schedule_change_requests, solver_runs, schedule_assignments, schedules, "  # noqa: E501
                    "forecast_evaluations, forecast_overrides, forecasts, forecast_runs, "
                    "demand_history, time_off_days, time_off_requests, time_off_types, notifications, "  # noqa: E501
                    "availability_overrides, availability_rules, "
                    "pattern_assignments, employee_skills, employees, "
                    "shift_pattern_slots, shift_patterns, shift_templates, "
                    "shift_blocks, teams, skills, job_roles, sites, "
                    "audit_log, user_tokens, sessions, users RESTART IDENTITY CASCADE"
                )
            )
    yield


@pytest.fixture(autouse=True)
def _reset_rate_limiters() -> Iterator[None]:
    auth_module._ip_limiter = None
    auth_module._account_limiter = None
    yield
    auth_module._ip_limiter = None
    auth_module._account_limiter = None


@pytest.fixture()
def client() -> Iterator[TestClient]:
    app.dependency_overrides.clear()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _create_user(email: str, role: str) -> int:
    with OrmSession(get_engine()) as db:
        user = User(
            email=email,
            display_name=email,
            password_hash=hash_password(PASSWORD),
            role_code=role,
            active=True,
            must_change_password=False,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return int(user.id)


def _login(client: TestClient, email: str) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text


def _seed_site(client: TestClient, csrf: str) -> int:
    r = client.post(
        "/api/v1/org/sites",
        json={"code": "S1", "name": "Site 1", "timezone": "UTC"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


@requires_live_db
def test_reports_rbac_admin_analyst_allowed_ess_denied(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    _create_user("ess@example.com", "ess")

    _login(client, "admin@example.com")
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    site_id = _seed_site(client, csrf)
    params = {"site_id": site_id, "date_from": "2026-01-01", "date_to": "2026-01-07"}

    for kind in ["coverage", "fill-rate", "absences", "hours", "scheduled-vs-actual"]:
        r = client.get(f"/api/v1/reports/{kind}", params=params)
        assert r.status_code == 200, (kind, r.text)
        body = r.json()
        assert "items" in body and "total" in body and "summary" in body

    # Analyst allowed
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    _login(client, "analyst@example.com")
    for kind in ["coverage", "fill-rate", "absences", "hours", "scheduled-vs-actual"]:
        r = client.get(f"/api/v1/reports/{kind}", params=params)
        assert r.status_code == 200, (kind, r.text)

    # ESS denied
    csrf2 = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf2})
    _login(client, "ess@example.com")
    for kind in ["coverage", "fill-rate", "absences", "hours", "scheduled-vs-actual"]:
        r = client.get(f"/api/v1/reports/{kind}", params=params)
        assert r.status_code == 403, (kind, r.text)


@requires_live_db
def test_reports_unauthenticated_401(client: TestClient) -> None:
    r = client.get(
        "/api/v1/reports/coverage",
        params={"site_id": 1, "date_from": "2026-01-01", "date_to": "2026-01-07"},
    )
    assert r.status_code == 401


@requires_live_db
def test_reports_openapi_declares_x_permission(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    for kind in ["coverage", "fill-rate", "absences", "hours", "scheduled-vs-actual"]:
        op = paths[f"/api/v1/reports/{kind}"]["get"]
        assert op.get("x-permission") == "reports.read"
    export_op = paths["/api/v1/reports/{kind}/export"]["get"]
    assert export_op.get("x-permission") == "reports.export"
