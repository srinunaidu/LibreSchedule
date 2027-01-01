# SPDX-License-Identifier: Apache-2.0
"""B17 integration: solver API endpoints (start/cancel/read) + RBAC."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.services.solver import register_solver_handlers
from sqlalchemy import text
from sqlalchemy.orm import Session as OrmSession

pytestmark = pytest.mark.integration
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
                    "TRUNCATE jobs, schedule_change_requests, solver_runs, "
                    "schedule_assignments, schedules, "
                    "forecast_evaluations, forecasts, forecast_overrides, forecast_runs, "
                    "demand_history, holidays, settings, "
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
    register_solver_handlers()
    yield
    auth_module._ip_limiter = None
    auth_module._account_limiter = None


@pytest.fixture()
def client() -> Iterator[TestClient]:
    from libreschedule.main import app

    app.dependency_overrides.clear()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _create_user(email: str, role: str) -> int:
    with OrmSession(get_engine()) as db:
        from libreschedule.models import User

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


def _csrf(client: TestClient) -> str:
    return str(client.get("/api/v1/auth/csrf").json()["csrf_token"])


def _setup(client: TestClient) -> tuple[int, int, str]:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    site = client.post(
        "/api/v1/org/sites",
        json={"code": "S1", "name": "S1", "timezone": "UTC"},
        headers={"X-CSRF-Token": csrf},
    )
    assert site.status_code == 201
    site_id = site.json()["id"]
    team = client.post(
        "/api/v1/org/teams",
        json={"site_id": site_id, "code": "T1", "name": "T1"},
        headers={"X-CSRF-Token": csrf},
    )
    assert team.status_code == 201
    team_id = team.json()["id"]
    sched = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": "2026-01-05"},
        headers={"X-CSRF-Token": csrf},
    )
    assert sched.status_code == 201
    return site_id, team_id, csrf


@requires_live_db
def test_solver_start_202_and_read(client: TestClient) -> None:
    site_id, team_id, csrf = _setup(client)
    # get schedule id
    scheds = client.get("/api/v1/schedules")
    schedule_id = scheds.json()["items"][0]["id"]

    r = client.post(
        "/api/v1/solver-runs",
        json={"schedule_id": schedule_id, "team_id": team_id, "demand_source": "none"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "solve-1"},
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["job_id"] > 0
    run_id = body["solver_run"]["id"]
    assert body["solver_run"]["schedule_id"] == schedule_id

    # read
    g = client.get(f"/api/v1/solver-runs/{run_id}")
    assert g.status_code == 200
    assert g.json()["id"] == run_id

    lst = client.get("/api/v1/solver-runs")
    assert lst.status_code == 200
    assert any(x["id"] == run_id for x in lst.json()["items"])


@requires_live_db
def test_solver_start_requires_idempotency_key(client: TestClient) -> None:
    site_id, team_id, csrf = _setup(client)
    scheds = client.get("/api/v1/schedules")
    schedule_id = scheds.json()["items"][0]["id"]
    r = client.post(
        "/api/v1/solver-runs",
        json={"schedule_id": schedule_id, "team_id": team_id},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 400


@requires_live_db
def test_solver_rbac_ess_denied(client: TestClient) -> None:
    site_id, team_id, csrf = _setup(client)
    scheds = client.get("/api/v1/schedules")
    schedule_id = scheds.json()["items"][0]["id"]

    _create_user("ess@example.com", "employee")
    _login(client, "ess@example.com")
    csrf2 = _csrf(client)
    r = client.post(
        "/api/v1/solver-runs",
        json={"schedule_id": schedule_id, "team_id": team_id},
        headers={"X-CSRF-Token": csrf2, "Idempotency-Key": "x"},
    )
    assert r.status_code in (403, 404)
