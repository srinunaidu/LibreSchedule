# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.jobs import JobContext
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.main import app
from libreschedule.models import Job, ReportRun, Site, User
from libreschedule.services.job_schedules import _handle_reports_export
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
                    "TRUNCATE report_runs, job_schedules, jobs, "
                    "schedule_change_requests, solver_runs, schedule_assignments, schedules, "  # noqa: E501
                    "forecast_evaluations, forecast_overrides, forecasts, forecast_runs, "
                    "demand_history_intervals, demand_template_rows, demand_templates, demand_history, "  # noqa: E501
                    "time_off_days, time_off_requests, time_off_types, notifications, "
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


def _csrf(client: TestClient) -> str:
    r = client.get("/api/v1/auth/csrf")
    assert r.status_code == 200, r.text
    return str(r.json()["csrf_token"])


def _mk_site() -> int:
    with OrmSession(get_engine()) as db:
        s = Site(name="S1", code="S1", timezone="UTC")
        db.add(s)
        db.commit()
        db.refresh(s)
        return int(s.id)


@requires_live_db
def test_report_run_enqueue_and_handler_creates_artifact(client: TestClient) -> None:
    # AC-V06-S7.1: enqueue report export job for B20 kind with validated filters;
    # job produces CSV artifact metadata.
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    site_id = _mk_site()

    r = client.post(
        "/api/v1/reports/coverage/runs",
        params={"site_id": site_id, "date_from": "2026-01-01", "date_to": "2026-01-07"},
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["kind"] == "coverage"
    assert body["job_id"] is not None
    run_id = body["id"]

    # execute handler directly (simulates worker)
    with OrmSession(get_engine()) as db:
        job = db.get(Job, int(body["job_id"]))
        assert job is not None
        ctx = JobContext(db=db, job=job, worker_id="test")
        result = _handle_reports_export(ctx, job)
        db.commit()
        assert result["ok"] is True
        assert result["report_run_id"] == run_id
        run = db.get(ReportRun, run_id)
        assert run is not None
        assert run.status == "succeeded"
        assert run.row_count is not None
        assert run.sha256
        assert run.storage_path
        assert run.file_name

    # list
    lst = client.get("/api/v1/reports/runs")
    assert lst.status_code == 200
    assert any(it["id"] == run_id for it in lst.json()["items"])

    # download
    dl = client.get(f"/api/v1/reports/runs/{run_id}/download")
    assert dl.status_code == 200
    assert "text/csv" in dl.headers.get("content-type", "")
    assert "date,required_headcount" in dl.text


@requires_live_db
def test_report_runs_rbac_and_audit(client: TestClient) -> None:
    # AC-V06-S7.3: list/download enforce reports:read; ESS denied; audit emitted.
    _create_user("admin@example.com", "admin")
    _create_user("ess@example.com", "ess")
    _login(client, "admin@example.com")
    site_id = _mk_site()
    r = client.post(
        "/api/v1/reports/hours/runs",
        params={"site_id": site_id, "date_from": "2026-01-01", "date_to": "2026-01-07"},
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert r.status_code == 201
    run_id = r.json()["id"]

    # ESS denied
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "ess@example.com")
    denied = client.get("/api/v1/reports/runs")
    assert denied.status_code == 403
    denied_dl = client.get(f"/api/v1/reports/runs/{run_id}/download")
    assert denied_dl.status_code == 403

    # audit contains report.export
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "admin@example.com")
    audit = client.get("/api/v1/admin/audit", params={"action": "report.export"})
    if audit.status_code == 200:
        actions = [it.get("action") for it in audit.json().get("items", [])]
        assert "report.export" in actions
