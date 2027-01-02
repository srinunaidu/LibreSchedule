# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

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


def _create_user(email: str, role: str, *, employee_id: int | None = None) -> int:
    with OrmSession(get_engine()) as db:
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


def _seed_org(client: TestClient, csrf: str) -> dict[str, Any]:
    s = client.post(
        "/api/v1/org/sites",
        json={"code": "S1", "name": "Site 1", "timezone": "UTC"},
        headers={"X-CSRF-Token": csrf},
    )
    assert s.status_code == 201, s.text
    site = s.json()
    t = client.post(
        "/api/v1/org/teams",
        json={"site_id": site["id"], "code": "T1", "name": "Team 1"},
        headers={"X-CSRF-Token": csrf},
    )
    assert t.status_code == 201, t.text
    team = t.json()
    jr = client.post(
        "/api/v1/org/job-roles",
        json={"code": "JR1", "name": "Role 1"},
        headers={"X-CSRF-Token": csrf},
    )
    assert jr.status_code == 201, jr.text
    sb = client.post(
        "/api/v1/org/shift-blocks",
        json={
            "site_id": site["id"],
            "code": "DAY",
            "name": "Day",
            "window_start": "08:00:00",
            "window_end": "17:00:00",
            "sort_order": 1,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert sb.status_code == 201, sb.text
    st = client.post(
        "/api/v1/org/shift-templates",
        json={
            "site_id": site["id"],
            "shift_block_id": sb.json()["id"],
            "code": "D8",
            "name": "Day 8h",
            "start_time": "09:00:00",
            "end_time": "17:00:00",
            "duration_minutes": 450,
            "break_minutes": 30,
            "crosses_midnight": False,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert st.status_code == 201, st.text
    emp = client.post(
        "/api/v1/employees",
        json={
            "employee_number": "E1",
            "first_name": "Ada",
            "last_name": "Lovelace",
            "email": "ada@example.com",
            "site_id": site["id"],
            "team_id": team["id"],
            "job_role_id": jr.json()["id"],
            "employment_status": "active",
            "contracted_hours_per_week": 40,
            "max_hours_per_week": 40,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert emp.status_code == 201, emp.text
    return {
        "site": site,
        "team": team,
        "job_role": jr.json(),
        "shift_block": sb.json(),
        "shift_template": st.json(),
        "employee": emp.json(),
    }


def _seed_approved_time_off(*, employee_id: int, date_str: str, partial_day: str = "full") -> None:
    from datetime import date as _date

    from libreschedule.models.time_off import (
        PartialDay,
        TimeOffDay,
        TimeOffRequest,
        TimeOffStatus,
        TimeOffType,
    )

    with OrmSession(get_engine()) as db:
        tt = TimeOffType(code="VAC", name="Vacation", counts_as_absence=True)
        db.add(tt)
        db.flush()
        req = TimeOffRequest(
            employee_id=employee_id,
            type_id=tt.id,
            start_date=_date.fromisoformat(date_str),
            end_date=_date.fromisoformat(date_str),
            partial_day=PartialDay(partial_day),
            reason="test",
            status=TimeOffStatus.APPROVED,
        )
        db.add(req)
        db.flush()
        db.add(
            TimeOffDay(
                request_id=req.id,
                employee_id=employee_id,
                date=_date.fromisoformat(date_str),
                status=TimeOffStatus.APPROVED,
            )
        )
        db.commit()


def _publish_schedule_with_assignment(
    client: TestClient,
    csrf: str,
    *,
    org: dict[str, Any],
    date_str: str,
    employee_id: int | None,
) -> int:
    week_start = "2099-01-05"  # Monday
    sch = client.post(
        "/api/v1/schedules",
        json={"site_id": org["site"]["id"], "week_start": week_start},
        headers={"X-CSRF-Token": csrf},
    )
    assert sch.status_code == 201, sch.text
    sid = sch.json()["id"]
    a = client.post(
        f"/api/v1/schedules/{sid}/assignments",
        json={
            "employee_id": employee_id,
            "shift_template_id": org["shift_template"]["id"],
            "date": date_str,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert a.status_code == 201, a.text
    pub = client.post(
        f"/api/v1/schedules/{sid}/publish",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": f"pub-{sid}-{date_str}-{employee_id}"},
    )
    assert pub.status_code == 200, pub.text
    return int(sid)


@requires_live_db
def test_absences_report_approved_only(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    org = _seed_org(client, csrf)

    _seed_approved_time_off(
        employee_id=org["employee"]["id"], date_str="2099-01-06", partial_day="full"
    )

    # declined request should not count (insert directly)
    from datetime import date as _date

    from libreschedule.models.time_off import (
        PartialDay,
        TimeOffDay,
        TimeOffRequest,
        TimeOffStatus,
        TimeOffType,
    )

    with OrmSession(get_engine()) as db:
        tt2 = TimeOffType(code="SICK", name="Sick", counts_as_absence=True)
        db.add(tt2)
        db.flush()
        req2 = TimeOffRequest(
            employee_id=org["employee"]["id"],
            type_id=tt2.id,
            start_date=_date.fromisoformat("2099-01-07"),
            end_date=_date.fromisoformat("2099-01-07"),
            partial_day=PartialDay("full"),
            reason="y",
            status=TimeOffStatus.DECLINED,
        )
        db.add(req2)
        db.flush()
        db.add(
            TimeOffDay(
                request_id=req2.id,
                employee_id=org["employee"]["id"],
                date=_date.fromisoformat("2099-01-07"),
                status=TimeOffStatus.DECLINED,
            )
        )
        db.commit()

    r = client.get(
        "/api/v1/reports/absences",
        params={"site_id": org["site"]["id"], "date_from": "2099-01-05", "date_to": "2099-01-09"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["employee_id"] == org["employee"]["id"]
    assert item["partial_day"] == "full"
    assert item["is_full_day"] is True
    assert body["summary"]["absence_count"] == 1
