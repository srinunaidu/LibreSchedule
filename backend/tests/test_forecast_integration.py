# SPDX-License-Identifier: Apache-2.0
"""B15 integration tests: forecast run/overrides/RBAC/audit."""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.jobs import JobContext
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.main import app
from libreschedule.models import Job
from libreschedule.services.forecasting import _handle_forecast_run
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
                    "TRUNCATE forecast_evaluations, forecasts, forecast_overrides, forecast_runs, "
                    "demand_history, holidays, settings, "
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


def _mk_site(client: TestClient, csrf: str, code: str = "S1") -> int:
    r = client.post(
        "/api/v1/org/sites",
        json={"code": code, "name": "Site " + code, "timezone": "UTC"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_team(client: TestClient, csrf: str, site_id: int, code: str = "T1") -> int:
    r = client.post(
        "/api/v1/org/teams",
        json={"site_id": site_id, "code": code, "name": "Team " + code},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_role(client: TestClient, csrf: str, code: str = "R1") -> int:
    r = client.post(
        "/api/v1/org/job-roles",
        json={"code": code, "name": "Role " + code},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_block(client: TestClient, csrf: str, site_id: int, code: str = "B1") -> int:
    r = client.post(
        "/api/v1/org/shift-blocks",
        json={
            "site_id": site_id,
            "code": code,
            "name": "Block " + code,
            "window_start": "08:00:00",
            "window_end": "16:00:00",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _seed_demand(
    client: TestClient,
    csrf: str,
    *,
    team_id: int,
    role_id: int,
    block_id: int,
    start: date,
    days: int,
    base: int = 5,
) -> None:
    items = []
    for i in range(days):
        d = start + timedelta(days=i)
        v = base + (2 if d.weekday() == 0 else 0)
        items.append(
            {
                "team_id": team_id,
                "job_role_id": role_id,
                "shift_block_id": block_id,
                "date": d.isoformat(),
                "required_headcount": v,
            }
        )
    r = client.post(
        "/api/v1/demand/bulk-upsert",
        json={"items": items},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text


def _run_job(job_id: int) -> None:
    with OrmSession(get_engine()) as db:
        job = db.get(Job, job_id)
        assert job is not None
        ctx = JobContext(db=db, job=job, worker_id="test", cancel_event=threading.Event())
        _handle_forecast_run(ctx, job)
        job.status = "succeeded"
        db.commit()


@requires_live_db
def test_forecast_run_creates_rows_and_evaluations(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf)
    team_id = _mk_team(client, csrf, site_id)
    role_id = _mk_role(client, csrf)
    block_id = _mk_block(client, csrf, site_id)
    _seed_demand(
        client,
        csrf,
        team_id=team_id,
        role_id=role_id,
        block_id=block_id,
        start=date(2025, 11, 1),
        days=120,
    )

    r = client.post(
        "/api/v1/forecasts/runs",
        json={
            "site_id": site_id,
            "horizon_start": "2026-03-01",
            "horizon_weeks": 2,
            "method": "dow_trend",
        },
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "run-1"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    run_id = body["run"]["id"]
    job_id = body["job_id"]

    _run_job(job_id)

    # run should have metrics
    r2 = client.get(f"/api/v1/forecasts/runs/{run_id}")
    assert r2.status_code == 200
    run = r2.json()
    assert run["status"] == "succeeded"
    assert run["mae"] is not None
    assert run["wmape"] is not None

    # forecasts rows exist
    rf = client.get(f"/api/v1/forecasts?run_id={run_id}&page=1&page_size=100")
    assert rf.status_code == 200
    fdata = rf.json()
    assert fdata["total"] == 14  # 2 weeks * 7 days * 1 series
    assert len(fdata["items"]) == 14
    assert all(it["required_headcount"] >= 0 for it in fdata["items"])
    assert all(it["p10"] <= it["p90"] for it in fdata["items"])

    # evaluations exist
    re = client.get(f"/api/v1/forecasts/evaluations?run_id={run_id}&page=1&page_size=100")
    assert re.status_code == 200
    edata = re.json()
    assert edata["total"] > 0


@requires_live_db
def test_override_survives_recompute_and_marks_effective(client: TestClient) -> None:
    _create_user("admin2@example.com", "admin")
    _login(client, "admin2@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf, "S2")
    team_id = _mk_team(client, csrf, site_id, "T2")
    role_id = _mk_role(client, csrf, "R2")
    block_id = _mk_block(client, csrf, site_id, "B2")
    _seed_demand(
        client,
        csrf,
        team_id=team_id,
        role_id=role_id,
        block_id=block_id,
        start=date(2025, 11, 1),
        days=90,
    )

    # create override before recompute
    r = client.post(
        "/api/v1/forecast-overrides",
        json={
            "team_id": team_id,
            "job_role_id": role_id,
            "shift_block_id": block_id,
            "date": "2026-03-02",
            "required_headcount": 99,
            "reason": "event",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    override_id = r.json()["id"]

    def run_once(key: str) -> int:
        rr = client.post(
            "/api/v1/forecasts/runs",
            json={
                "site_id": site_id,
                "horizon_start": "2026-03-01",
                "horizon_weeks": 1,
                "method": "dow_trend",
            },
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": key},
        )
        assert rr.status_code == 200, rr.text
        _run_job(rr.json()["job_id"])
        return int(rr.json()["run"]["id"])

    run1 = run_once("run-a")
    run2 = run_once("run-b")
    assert run1 != run2

    # override still exists
    ro = client.get("/api/v1/forecast-overrides")
    assert ro.status_code == 200
    items = ro.json()["items"]
    assert any(it["id"] == override_id and it["required_headcount"] == 99 for it in items)

    # effective forecast uses override
    rf = client.get(f"/api/v1/forecasts?run_id={run2}&date_from=2026-03-02&date_to=2026-03-02")
    assert rf.status_code == 200
    rows = rf.json()["items"]
    assert len(rows) == 1
    row = rows[0]
    assert row["is_override"] is True
    assert row["override_id"] == override_id
    assert row["effective_required_headcount"] == 99
    # model value preserved (not overwritten by override)
    assert row["required_headcount"] != 99
    assert row["required_headcount"] >= 0


@requires_live_db
def test_forecast_rbac_and_csrf(client: TestClient) -> None:
    _create_user("admin3@example.com", "admin")
    _create_user("ess@example.com", "ess")
    _login(client, "admin3@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf, "S3")
    team_id = _mk_team(client, csrf, site_id, "T3")
    role_id = _mk_role(client, csrf, "R3")
    block_id = _mk_block(client, csrf, site_id, "B3")

    # ESS cannot read
    _login(client, "ess@example.com")
    r = client.get("/api/v1/forecasts/runs")
    assert r.status_code == 403

    # Mutating requires CSRF
    _login(client, "admin3@example.com")
    r2 = client.post(
        "/api/v1/forecast-overrides",
        json={
            "team_id": team_id,
            "job_role_id": role_id,
            "shift_block_id": block_id,
            "date": "2026-03-01",
            "required_headcount": 1,
        },
    )
    assert r2.status_code == 403

    # With CSRF works
    r3 = client.post(
        "/api/v1/forecast-overrides",
        json={
            "team_id": team_id,
            "job_role_id": role_id,
            "shift_block_id": block_id,
            "date": "2026-03-01",
            "required_headcount": 1,
        },
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert r3.status_code == 200, r3.text
