# SPDX-License-Identifier: Apache-2.0
"""B21 notification hook integration tests (live PostgreSQL)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models.notification import Notification
from sqlalchemy import select, text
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
                    "TRUNCATE schedule_change_requests, schedule_assignments, schedules, "
                    "solver_runs, availability_overrides, availability_rules, "
                    "time_off_days, time_off_requests, time_off_types, "
                    "pattern_assignments, employee_skills, employees, "
                    "shift_pattern_slots, shift_patterns, shift_templates, "
                    "shift_blocks, teams, skills, job_roles, sites, "
                    "notifications, audit_log, user_tokens, sessions, users "
                    "RESTART IDENTITY CASCADE"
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
        json={"code": code, "name": "Site", "timezone": "UTC"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_team(client: TestClient, csrf: str, site_id: int, code: str = "T1") -> int:
    r = client.post(
        "/api/v1/org/teams",
        json={"site_id": site_id, "code": code, "name": "Team"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_role(client: TestClient, csrf: str, code: str = "R1") -> int:
    r = client.post(
        "/api/v1/org/job-roles",
        json={"code": code, "name": "Role"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_shift_template(client: TestClient, csrf: str, site_id: int) -> int:
    sb = client.post(
        "/api/v1/org/shift-blocks",
        json={
            "site_id": site_id,
            "code": "AM",
            "name": "AM",
            "window_start": "08:00",
            "window_end": "16:00",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert sb.status_code == 201, sb.text
    r = client.post(
        "/api/v1/org/shift-templates",
        json={
            "site_id": site_id,
            "code": "DAY",
            "name": "Day",
            "start_time": "08:00",
            "end_time": "16:00",
            "duration_minutes": 480,
            "shift_block_id": sb.json()["id"],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_employee(
    client: TestClient, csrf: str, site_id: int, team_id: int, role_id: int, number: str
) -> dict[str, Any]:
    r = client.post(
        "/api/v1/employees",
        json={
            "employee_number": number,
            "first_name": "First",
            "last_name": "Last",
            "site_id": site_id,
            "team_id": team_id,
            "job_role_id": role_id,
            "employment_status": "active",
            "contracted_hours_per_week": "40.00",
            "max_hours_per_week": "40.00",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


@requires_live_db
def test_publish_creates_notifications_for_affected_employees(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)

    site_id = _mk_site(client, csrf)
    team_id = _mk_team(client, csrf, site_id)
    role_id = _mk_role(client, csrf)
    st_id = _mk_shift_template(client, csrf, site_id)
    emp = _mk_employee(client, csrf, site_id, team_id, role_id, "E1")
    u_emp = _create_user("emp1@example.com", "ess", employee_id=emp["id"])

    # create schedule + assignment
    sch = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": "2099-01-05"},
        headers={"X-CSRF-Token": csrf},
    )
    assert sch.status_code == 201, sch.text
    sid = sch.json()["id"]
    a = client.post(
        f"/api/v1/schedules/{sid}/assignments",
        json={"employee_id": emp["id"], "shift_template_id": st_id, "date": "2099-01-05"},
        headers={"X-CSRF-Token": csrf},
    )
    assert a.status_code == 201, a.text

    pub = client.post(
        f"/api/v1/schedules/{sid}/publish",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pub-1"},
    )
    assert pub.status_code == 200, pub.text

    with OrmSession(get_engine()) as db:
        rows = list(db.scalars(select(Notification).where(Notification.user_id == u_emp)).all())
        assert len(rows) == 1
        assert rows[0].kind == "schedule_published"
        assert rows[0].link == "/my-schedule"
        payload = rows[0].payload
        assert payload is not None
        assert payload["schedule_id"] == sid


@requires_live_db
def test_publish_change_notification_on_republish(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)

    site_id = _mk_site(client, csrf)
    team_id = _mk_team(client, csrf, site_id)
    role_id = _mk_role(client, csrf)
    st_id = _mk_shift_template(client, csrf, site_id)
    emp = _mk_employee(client, csrf, site_id, team_id, role_id, "E1")
    u_emp = _create_user("emp1@example.com", "ess", employee_id=emp["id"])

    sch = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": "2099-01-05"},
        headers={"X-CSRF-Token": csrf},
    )
    sid = sch.json()["id"]
    client.post(
        f"/api/v1/schedules/{sid}/assignments",
        json={"employee_id": emp["id"], "shift_template_id": st_id, "date": "2099-01-05"},
        headers={"X-CSRF-Token": csrf},
    )
    client.post(
        f"/api/v1/schedules/{sid}/publish",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pub-1"},
    )

    # new version (create draft that supersedes) - use new-version endpoint
    nv = client.post(
        f"/api/v1/schedules/{sid}/new-version",
        headers={"X-CSRF-Token": csrf},
    )
    assert nv.status_code in (200, 201), nv.text
    sid2 = nv.json()["id"]
    # Add another assignment so the diff detects a change.
    client.post(
        f"/api/v1/schedules/{sid2}/assignments",
        json={"employee_id": emp["id"], "shift_template_id": st_id, "date": "2099-01-06"},
        headers={"X-CSRF-Token": csrf},
    )
    pub2 = client.post(
        f"/api/v1/schedules/{sid2}/publish",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pub-2"},
    )
    assert pub2.status_code == 200, pub2.text

    with OrmSession(get_engine()) as db:
        rows = list(
            db.scalars(
                select(Notification)
                .where(Notification.user_id == u_emp)
                .order_by(Notification.id.asc())
            ).all()
        )
        # first publish + change publish
        kinds = [r.kind for r in rows]
        assert "schedule_published" in kinds
        assert "schedule_changed" in kinds
