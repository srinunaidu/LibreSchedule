# SPDX-License-Identifier: Apache-2.0
"""B16 integration: schedule lifecycle, assignments, /me/schedule, RBAC."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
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
                    "TRUNCATE schedule_change_requests, solver_runs, "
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


def _mk_shift_template(client: TestClient, csrf: str, site_id: int) -> int:
    b = client.post(
        "/api/v1/org/shift-blocks",
        json={
            "site_id": site_id,
            "code": "DAY",
            "name": "Day",
            "window_start": "08:00:00",
            "window_end": "16:00:00",
            "sort_order": 1,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert b.status_code == 201, b.text
    t = client.post(
        "/api/v1/org/shift-templates",
        json={
            "site_id": site_id,
            "shift_block_id": b.json()["id"],
            "code": "D8",
            "name": "Day 8h",
            "start_time": "08:00:00",
            "end_time": "16:00:00",
            "duration_minutes": 450,
            "break_minutes": 30,
            "crosses_midnight": False,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert t.status_code == 201, t.text
    return int(t.json()["id"])


def _mk_employee(client: TestClient, csrf: str, site_id: int, number: str) -> dict[str, Any]:
    team = client.post(
        "/api/v1/org/teams",
        json={"site_id": site_id, "code": f"T{number}", "name": "Team"},
        headers={"X-CSRF-Token": csrf},
    )
    role = client.post(
        "/api/v1/org/job-roles",
        json={"code": f"R{number}", "name": "Role"},
        headers={"X-CSRF-Token": csrf},
    )
    assert team.status_code == 201, team.text
    assert role.status_code == 201, role.text
    e = client.post(
        "/api/v1/employees",
        json={
            "employee_number": number,
            "first_name": "First",
            "last_name": "Last",
            "email": f"{number.lower()}@example.com",
            "site_id": site_id,
            "team_id": team.json()["id"],
            "job_role_id": role.json()["id"],
            "employment_status": "active",
            "contracted_hours_per_week": "40.00",
            "max_hours_per_week": "40.00",
            "seniority_date": None,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert e.status_code == 201, e.text
    return cast(dict[str, Any], e.json())


@requires_live_db
def test_schedule_lifecycle_conflicts_me_scope_and_analyst_delete(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)

    site_id = _mk_site(client, csrf)
    tmpl_id = _mk_shift_template(client, csrf, site_id)
    emp1 = _mk_employee(client, csrf, site_id, "E1")
    emp2 = _mk_employee(client, csrf, site_id, "E2")

    week = "2099-01-05"  # Monday

    # create draft schedule
    r = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": week, "notes": "v1"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    s1 = r.json()
    assert s1["status"] == "draft"
    assert s1["version"] == 1

    # one active per site/week: second draft conflicts
    r = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": week, "notes": "dup"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409, r.text
    assert r.json()["code"] in ("schedule_version_conflict", "conflict")

    # invalid transition: archive a draft -> 409
    r = client.post(f"/api/v1/schedules/{s1['id']}/archive", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "invalid_transition"

    # add assignment for emp1 (draft editable)
    r = client.post(
        f"/api/v1/schedules/{s1['id']}/assignments",
        json={
            "employee_id": emp1["id"],
            "shift_template_id": tmpl_id,
            "date": "2099-01-05",
            "locked": False,
            "source": "manual",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    a1 = r.json()

    # /me/schedule is published-only + self-scoped
    _create_user("ess1@example.com", "ess", employee_id=emp1["id"])
    _create_user("ess2@example.com", "ess", employee_id=emp2["id"])

    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    _login(client, "ess1@example.com")
    csrf_ess1 = _csrf(client)
    r = client.get("/api/v1/me/schedule", params={"from": week, "to": "2099-01-11"})
    assert r.status_code == 200, r.text
    assert r.json()["items"] == []  # draft not visible

    # publish as admin
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_ess1})
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    r = client.post(
        f"/api/v1/schedules/{s1['id']}/publish",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pub-s1"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "published"

    # ESS1 sees own published assignment; ESS2 sees none
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    _login(client, "ess1@example.com")
    csrf_ess1 = _csrf(client)
    r = client.get("/api/v1/me/schedule", params={"from": week, "to": "2099-01-11"})
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 1
    assert items[0]["assignment_id"] == a1["id"]
    assert items[0]["schedule_id"] == s1["id"]

    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_ess1})
    _login(client, "ess2@example.com")
    csrf_ess2 = _csrf(client)
    r = client.get("/api/v1/me/schedule", params={"from": week, "to": "2099-01-11"})
    assert r.status_code == 200, r.text
    assert r.json()["items"] == []

    # one active per site/week also blocks while published
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_ess2})
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    r = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": week, "notes": "blocked"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409, r.text

    # publish supersedes: archive v1, create+publish v2 for same week (v1 stays archived)
    r = client.post(f"/api/v1/schedules/{s1['id']}/archive", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "archived"
    r = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": week, "notes": "v2"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    s2 = r.json()
    assert s2["version"] == 2
    r = client.post(
        f"/api/v1/schedules/{s2['id']}/publish",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pub-s2"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "published"
    r = client.get(f"/api/v1/schedules/{s1['id']}")
    assert r.status_code == 200
    assert r.json()["status"] in ("archived", "superseded")

    # delete allowed for Analyst (draft only)
    r = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": "2099-01-12", "notes": "to delete"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    draft = r.json()

    _create_user("analyst@example.com", "analyst")
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    _login(client, "analyst@example.com")
    csrf_an = _csrf(client)
    r = client.delete(
        f"/api/v1/schedules/{draft['id']}",
        headers={"X-CSRF-Token": csrf_an},
    )
    assert r.status_code == 200, r.text
    assert r.json()["deleted"] is True


@requires_live_db
def test_assignment_date_db_trigger_rejects_out_of_week(client: TestClient) -> None:
    """DB-level trigger enforces assignment.date within schedule week (AC1)."""
    from sqlalchemy.exc import IntegrityError

    _create_user("admin2@example.com", "admin")
    _login(client, "admin2@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf, code="S2")
    tmpl_id = _mk_shift_template(client, csrf, site_id)
    emp = _mk_employee(client, csrf, site_id, "E9")
    r = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": "2099-01-05", "notes": "t"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    sid = r.json()["id"]

    # Direct DB insert bypasses service check -> trigger must reject.
    with OrmSession(get_engine()) as db:
        with pytest.raises(IntegrityError):
            db.execute(
                text(
                    "INSERT INTO schedule_assignments "
                    "(schedule_id, employee_id, shift_template_id, date, locked, source) "
                    "VALUES (:sid, :eid, :tid, :d, false, 'manual')"
                ),
                {"sid": sid, "eid": emp["id"], "tid": tmpl_id, "d": date(2099, 1, 20)},
            )
            db.commit()
        db.rollback()
