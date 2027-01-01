# SPDX-License-Identifier: Apache-2.0
"""B17 integration: solver core service persists runs/assignments."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.services.solver import register_solver_handlers, solve_team_week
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


def _create_user(email: str, role: str, *, employee_id: int | None = None) -> int:
    with OrmSession(get_engine()) as db:
        from libreschedule.models import User

        user = User(
            email=email,
            display_name=email,
            password_hash=hash_password(PASSWORD),
            role_code=role,
            active=True,
            must_change_password=False,
            employee_id=employee_id,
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


def _mk_block(client: TestClient, csrf: str, site_id: int, code: str = "DAY") -> int:
    r = client.post(
        "/api/v1/org/shift-blocks",
        json={
            "site_id": site_id,
            "code": code,
            "name": "Day",
            "window_start": "08:00:00",
            "window_end": "17:00:00",
            "sort_order": 1,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_template(
    client: TestClient, csrf: str, site_id: int, block_id: int, code: str = "TMPL"
) -> int:
    r = client.post(
        "/api/v1/org/shift-templates",
        json={
            "site_id": site_id,
            "shift_block_id": block_id,
            "code": code,
            "name": "Template",
            "start_time": "09:00:00",
            "end_time": "17:00:00",
            "duration_minutes": 450,
            "break_minutes": 30,
            "crosses_midnight": False,
            "required_skill_id": None,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_employee(
    client: TestClient, csrf: str, site_id: int, team_id: int, role_id: int, n: int
) -> int:
    r = client.post(
        "/api/v1/employees",
        json={
            "employee_number": f"E{n}",
            "first_name": "Emp",
            "last_name": str(n),
            "email": f"e{n}@example.com",
            "site_id": site_id,
            "team_id": team_id,
            "job_role_id": role_id,
            "employment_status": "active",
            "contracted_hours_per_week": 40,
            "max_hours_per_week": 40,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_schedule(client: TestClient, csrf: str, site_id: int, week_start: str) -> int:
    r = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": week_start},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


@requires_live_db
def test_solve_team_week_persists_run_and_assignments(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)

    site_id = _mk_site(client, csrf)
    team_id = _mk_team(client, csrf, site_id)
    role_id = _mk_role(client, csrf)
    block_id = _mk_block(client, csrf, site_id)
    _mk_template(client, csrf, site_id, block_id)
    _mk_employee(client, csrf, site_id, team_id, role_id, 1)
    _mk_employee(client, csrf, site_id, team_id, role_id, 2)

    week_start = "2026-01-05"  # Monday
    schedule_id = _mk_schedule(client, csrf, site_id, week_start)

    # create demand for Mon-Fri = 1 headcount
    for day in ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09"]:
        r = client.post(
            "/api/v1/demand/upsert",
            json={
                "team_id": team_id,
                "job_role_id": role_id,
                "shift_block_id": block_id,
                "date": day,
                "required_headcount": 1,
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200, r.text

    with OrmSession(get_engine()) as db:
        run, summary = solve_team_week(
            db,
            schedule_id=schedule_id,
            team_id=team_id,
            actor_user_id=1,
            params={"demand_source": "demand_history", "time_limit_s": 5},
        )
        db.commit()
        run_id = run.id

    with OrmSession(get_engine()) as db:
        from libreschedule.models.schedule import Schedule, ScheduleAssignment, SolverRun

        run_row = db.get(SolverRun, run_id)
        assert run_row is not None
        assert run_row.status == "succeeded"
        assert run_row.params["team_id"] == team_id
        assert run_row.stats is not None
        assert run_row.stats["shortfall_total"] == 0
        assert run_row.stats["fallback"] is False

        sched = db.get(Schedule, schedule_id)
        assert sched is not None
        assert sched.solver_run_id == run_id

        rows = list(
            db.scalars(
                select(ScheduleAssignment).where(ScheduleAssignment.schedule_id == schedule_id)
            ).all()
        )
        assert len(rows) >= 5
        assert all(r.employee_id is not None for r in rows)
        # no duplicates per employee/day
        keys = [(r.employee_id, r.date) for r in rows if r.employee_id is not None]
        assert len(keys) == len(set(keys))


@requires_live_db
def test_infeasible_demand_becomes_open_shifts(client: TestClient) -> None:
    _create_user("admin2@example.com", "admin")
    _login(client, "admin2@example.com")
    csrf = _csrf(client)

    site_id = _mk_site(client, csrf, "S2")
    team_id = _mk_team(client, csrf, site_id, "T2")
    role_id = _mk_role(client, csrf, "R2")
    block_id = _mk_block(client, csrf, site_id, "DAY2")
    _mk_template(client, csrf, site_id, block_id, "TM2")
    _mk_employee(client, csrf, site_id, team_id, role_id, 10)  # only 1 employee

    week_start = "2026-01-05"
    schedule_id = _mk_schedule(client, csrf, site_id, week_start)
    # demand 3 on Monday
    r = client.post(
        "/api/v1/demand/upsert",
        json={
            "team_id": team_id,
            "job_role_id": role_id,
            "shift_block_id": block_id,
            "date": "2026-01-05",
            "required_headcount": 3,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text

    with OrmSession(get_engine()) as db:
        run, summary = solve_team_week(
            db,
            schedule_id=schedule_id,
            team_id=team_id,
            actor_user_id=1,
            params={"demand_source": "demand_history", "time_limit_s": 5},
        )
        db.commit()
        run_id = run.id

    with OrmSession(get_engine()) as db:
        from libreschedule.models.schedule import ScheduleAssignment, SolverRun

        run_row = db.get(SolverRun, run_id)
        assert run_row is not None
        assert run_row.status == "succeeded"
        assert (run_row.stats or {})["shortfall_total"] >= 2
        rows = list(
            db.scalars(
                select(ScheduleAssignment).where(
                    ScheduleAssignment.schedule_id == schedule_id,
                    ScheduleAssignment.date == date(2026, 1, 5),
                )
            ).all()
        )
        opens = [r for r in rows if r.employee_id is None]
        # DB enforces one open row per (schedule,date,template); shortfall_total carries count.
        assert len(opens) >= 1
        assert any(r.source == "solver_open" for r in opens)
        # one employee assigned, remaining demand unmet
        assigned = [r for r in rows if r.employee_id is not None]
        assert len(assigned) == 1
