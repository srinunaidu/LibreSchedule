# SPDX-License-Identifier: Apache-2.0
"""B18 integration: site-week solver orchestration."""

from __future__ import annotations

from typing import Any

import os
from collections.abc import Iterator
from datetime import date as _date

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.jobs import JobContext, get_handler, register_builtin_handlers
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models.job import Job
from libreschedule.services.solver import (
    KIND_SOLVER_RUN_SITE_WEEK,
    enqueue_site_week_solver_run,
    register_solver_handlers,
)
from sqlalchemy import select, text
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
def _reset() -> Iterator[None]:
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


def _setup_site_week(client: TestClient) -> tuple[int, list[int], int, str]:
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
    team_ids: list[int] = []
    for code in ("T1", "T2"):
        team = client.post(
            "/api/v1/org/teams",
            json={"site_id": site_id, "code": code, "name": code},
            headers={"X-CSRF-Token": csrf},
        )
        assert team.status_code == 201
        team_ids.append(team.json()["id"])
    sched = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": "2026-01-05"},
        headers={"X-CSRF-Token": csrf},
    )
    assert sched.status_code == 201
    schedule_id = sched.json()["id"]
    return site_id, team_ids, schedule_id, csrf


@requires_live_db
def test_site_week_handler_registered() -> None:
    register_builtin_handlers()
    assert get_handler(KIND_SOLVER_RUN_SITE_WEEK) is not None


@requires_live_db
def test_enqueue_site_week_scope_conflict() -> None:
    with OrmSession(get_engine()) as db:
        from libreschedule.models.org import Site
        from libreschedule.models.schedule import Schedule, ScheduleStatus

        site = Site(code="S1", name="S1", timezone="UTC")
        db.add(site)
        db.flush()
        sched = Schedule(
            site_id=site.id,
            week_start=_date.fromisoformat("2026-01-05"),
            version=1,
            status=ScheduleStatus.DRAFT,
        )
        db.add(sched)
        db.commit()
        schedule_id = sched.id

    with OrmSession(get_engine()) as db:
        _run1, _job1 = enqueue_site_week_solver_run(
            db,
            schedule_id=schedule_id,
            created_by=None,
            params={"demand_source": "none"},
            idempotency_key="sw-k1",
        )
        db.commit()

    from libreschedule.errors import ProblemError

    with OrmSession(get_engine()) as db:
        with pytest.raises(ProblemError) as ei:
            enqueue_site_week_solver_run(
                db,
                schedule_id=schedule_id,
                created_by=None,
                params={"demand_source": "none"},
                idempotency_key="sw-k2",
            )
        assert ei.value.status == 409


@requires_live_db
def test_site_week_fanout_creates_per_team_runs(client: TestClient) -> None:
    _site_id, team_ids, schedule_id, _csrf_tok = _setup_site_week(client)

    with OrmSession(get_engine()) as db:
        run, job = enqueue_site_week_solver_run(
            db,
            schedule_id=schedule_id,
            created_by=None,
            params={"demand_source": "none"},
            idempotency_key="sw-fanout",
        )
        db.commit()
        job_id = job.id
        agg_run_id = run.id

    # execute handler directly (simulates worker)
    with OrmSession(get_engine()) as db:
        job_row = db.get(Job, job_id)
        assert job_row is not None
        ctx = JobContext(db=db, job=job_row, worker_id="test-worker")
        handler = get_handler(KIND_SOLVER_RUN_SITE_WEEK)
        assert handler is not None
        summary_raw = handler(ctx, job_row)
        db.commit()
    assert isinstance(summary_raw, dict)
    summary: dict[str, Any] = summary_raw

    assert summary["kind"] == "site_week"
    assert summary["teams_total"] == 2
    assert summary["teams_succeeded"] == 2
    assert summary["fallback"] in (True, False)

    with OrmSession(get_engine()) as db:
        from libreschedule.models.schedule import SolverRun

        runs = list(db.scalars(select(SolverRun).where(SolverRun.schedule_id == schedule_id)).all())
        # 1 aggregate + 2 per-team
        assert len(runs) == 3
        agg = db.get(SolverRun, agg_run_id)
        assert agg is not None
        assert agg.status == "succeeded"
        params: dict[str, Any] = dict(agg.params or {})
        stats: dict[str, Any] = dict(agg.stats or {})
        assert params["kind"] == "site_week"
        assert stats["teams_total"] == 2
        team_results = list(stats["team_results"])
        assert len(team_results) == 2
        team_run_ids = {r["solver_run_id"] for r in team_results}
        per_team = [r for r in runs if r.id != agg_run_id]
        assert {r.id for r in per_team} == team_run_ids
        assert all((r.params or {}).get("team_id") in team_ids for r in per_team)


@requires_live_db
def test_site_week_api_start_and_rbac(client: TestClient) -> None:
    _site_id, _team_ids, schedule_id, csrf = _setup_site_week(client)

    r = client.post(
        f"/api/v1/schedules/{schedule_id}/solve",
        json={"demand_source": "none"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "sw-api-1"},
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["job_id"] > 0
    assert body["solver_run"]["schedule_id"] == schedule_id
    assert body["solver_run"]["params"]["kind"] == "site_week"

    # ESS denied
    _create_user("ess@example.com", "ess")
    _login(client, "ess@example.com")
    csrf2 = _csrf(client)
    r2 = client.post(
        f"/api/v1/schedules/{schedule_id}/solve",
        json={"demand_source": "none"},
        headers={"X-CSRF-Token": csrf2, "Idempotency-Key": "sw-api-ess"},
    )
    assert r2.status_code in (403, 404)


@requires_live_db
def test_site_week_non_draft_rejected(client: TestClient) -> None:
    _site_id, _team_ids, schedule_id, csrf = _setup_site_week(client)
    # publish schedule
    pub = client.post(
        f"/api/v1/schedules/{schedule_id}/publish",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pub-1"},
    )
    assert pub.status_code == 200, pub.text

    r = client.post(
        f"/api/v1/schedules/{schedule_id}/solve",
        json={"demand_source": "none"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "sw-nondraft"},
    )
    assert r.status_code == 409
    body = r.json()
    assert body["type"] == "about:blank" or "status" in body


@requires_live_db
def test_site_week_cancel_stops(client: TestClient) -> None:
    _site_id, _team_ids, schedule_id, _csrf_tok = _setup_site_week(client)
    with OrmSession(get_engine()) as db:
        run, job = enqueue_site_week_solver_run(
            db,
            schedule_id=schedule_id,
            created_by=None,
            params={"demand_source": "none"},
            idempotency_key="sw-cancel",
        )
        # pre-cancel
        job.cancel_requested = True
        db.commit()
        job_id = job.id
        agg_run_id = run.id

    from libreschedule.core.jobs import JobCancelled

    with OrmSession(get_engine()) as db:
        job_row = db.get(Job, job_id)
        assert job_row is not None
        ctx = JobContext(db=db, job=job_row, worker_id="test-worker")
        handler = get_handler(KIND_SOLVER_RUN_SITE_WEEK)
        assert handler is not None
        with pytest.raises(JobCancelled):
            handler(ctx, job_row)
        db.commit()

    with OrmSession(get_engine()) as db:
        from libreschedule.models.schedule import SolverRun

        agg = db.get(SolverRun, agg_run_id)
        assert agg is not None
        assert agg.status == "cancelled"
        stats: dict[str, Any] = dict(agg.stats or {})
        assert stats.get("cancelled") is True
