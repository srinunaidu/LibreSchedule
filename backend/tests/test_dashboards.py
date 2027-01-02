# SPDX-License-Identifier: Apache-2.0
"""B25 role-shaped dashboard tests (AC-B25-1..5)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models import (
    ChangeRequestKind,
    ChangeRequestStatus,
    Employee,
    EmploymentStatus,
    JobRole,
    Notification,
    Schedule,
    ScheduleAssignment,
    ScheduleChangeRequest,
    ScheduleStatus,
    ShiftBlock,
    ShiftTemplate,
    Site,
    SwapKind,
    SwapRequest,
    SwapStatus,
    Team,
    TimeOffRequest,
    TimeOffStatus,
    TimeOffType,
    User,
)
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
                    "TRUNCATE alert_rules, notifications, job_schedules, jobs, "
                    "schedule_change_requests, swap_requests, solver_runs, "
                    "schedule_assignments, schedules, forecast_evaluations, "
                    "forecast_overrides, forecasts, forecast_runs, demand_history, "
                    "time_off_days, time_off_requests, time_off_types, "
                    "availability_overrides, availability_rules, pattern_assignments, "
                    "employee_skills, employees, shift_pattern_slots, shift_patterns, "
                    "shift_templates, shift_blocks, skills, job_roles, teams, sites, "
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


def _create_user(email: str, role: str, employee_id: int | None = None) -> int:
    with OrmSession(get_engine()) as db:
        user = User(
            email=email,
            display_name=email,
            password_hash=hash_password(PASSWORD),
            role_code=role,
            employee_id=employee_id,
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


def _seed() -> dict[str, Any]:
    with OrmSession(get_engine()) as db:
        site = Site(code="S1", name="Site 1", timezone="UTC")
        db.add(site)
        db.flush()
        team = Team(site_id=site.id, code="T1", name="Team 1")
        role = JobRole(code="OPS", name="Operations")
        db.add_all([team, role])
        db.flush()
        block = ShiftBlock(
            site_id=site.id,
            code="DAY",
            name="Day",
            window_start=time(6, 0),
            window_end=time(18, 0),
        )
        db.add(block)
        db.flush()
        tmpl = ShiftTemplate(
            site_id=site.id,
            shift_block_id=block.id,
            code="D8",
            name="Day 8h",
            start_time="08:00",
            end_time="16:00",
            duration_minutes=480,
            break_minutes=0,
            crosses_midnight=False,
        )
        db.add(tmpl)
        db.flush()
        emp = Employee(
            employee_number="E1",
            first_name="Ada",
            last_name="Lovelace",
            email="ada@example.com",
            site_id=site.id,
            team_id=team.id,
            job_role_id=role.id,
            employment_status=EmploymentStatus.ACTIVE,
            contracted_hours_per_week=40,
            max_hours_per_week=40,
        )
        db.add(emp)
        db.flush()
        today = datetime.now(UTC).date()
        monday = today - timedelta(days=today.weekday())
        draft = Schedule(
            site_id=site.id,
            week_start=monday + timedelta(days=7),
            version=1,
            status=ScheduleStatus.DRAFT,
        )
        published = Schedule(
            site_id=site.id,
            week_start=monday,
            version=1,
            status=ScheduleStatus.PUBLISHED,
            published_at=datetime.now(UTC),
        )
        db.add_all([draft, published])
        db.flush()
        open_assignment = ScheduleAssignment(
            schedule_id=published.id,
            employee_id=None,
            shift_template_id=tmpl.id,
            date=monday,
            source="manual",
        )
        db.add(open_assignment)
        db.flush()
        to_type = TimeOffType(code="VAC", name="Vacation")
        db.add(to_type)
        db.flush()
        db.add(
            TimeOffRequest(
                employee_id=emp.id,
                type_id=to_type.id,
                start_date=monday + timedelta(days=10),
                end_date=monday + timedelta(days=10),
                status=TimeOffStatus.SUBMITTED,
            )
        )
        db.add(
            ScheduleChangeRequest(
                site_id=site.id,
                schedule_id=published.id,
                week_start=monday,
                employee_id=emp.id,
                kind=ChangeRequestKind.AVAILABILITY_CHANGE,
                status=ChangeRequestStatus.PENDING_REVIEW,
            )
        )
        db.add(
            SwapRequest(
                schedule_id=published.id,
                requester_employee_id=emp.id,
                requester_assignment_id=open_assignment.id,
                target_employee_id=None,
                target_assignment_id=None,
                kind=SwapKind.GIVEAWAY,
                status=SwapStatus.PENDING_APPROVAL,
            )
        )
        db.commit()
        return {
            "site_id": int(site.id),
            "team_id": int(team.id),
            "emp_id": int(emp.id),
            "draft_id": int(draft.id),
            "published_id": int(published.id),
        }


@requires_live_db
def test_admin_dashboard_checklist_system_and_update(client: TestClient) -> None:
    org = _seed()
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    r = client.get("/api/v1/dashboard")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["role"] == "admin"
    keys = {c["key"]: c for c in body["checklist"]}
    assert set(keys) == {
        "sites",
        "employees",
        "skills",
        "shift_templates",
        "demand",
        "forecast",
        "published_schedule",
    }
    assert keys["sites"]["done"] is True and keys["sites"]["count"] == 1
    assert keys["employees"]["done"] is True
    assert keys["shift_templates"]["count"] == 1
    assert keys["published_schedule"]["done"] is True
    assert keys["demand"]["done"] is False
    assert body["counts"]["users"] == 1
    assert body["counts"]["published_schedules"] == 1
    sys = body["system"]
    assert sys["version"]
    assert "db" in sys and "queue" in sys and "worker" in sys
    assert "update" in body and body["update"].get("current") is not None
    # Ensure no secrets/auth data leaked.
    text_dump = str(body)
    assert "password" not in text_dump.lower()
    assert org["draft_id"] > 0


@requires_live_db
def test_analyst_dashboard_drafts_approvals_shortages_and_alerts(client: TestClient) -> None:
    org = _seed()
    analyst_id = _create_user("analyst@example.com", "analyst")
    with OrmSession(get_engine()) as db:
        db.add(
            Notification(
                user_id=analyst_id,
                kind="alert",
                title="Alert: open_shifts_above",
                body="test alert",
                link="/insights",
                payload={"kind": "alert"},
            )
        )
        db.commit()
    _login(client, "analyst@example.com")
    r = client.get("/api/v1/dashboard")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["role"] == "analyst"
    assert body["counts"]["drafts"] == 1
    assert body["drafts"][0]["id"] == org["draft_id"]
    assert body["drafts"][0]["link"] == f"/schedules/{org['draft_id']}"
    assert body["approvals"]["time_off"] == 1
    assert body["approvals"]["swaps"] == 1
    assert body["approvals"]["change_requests"] == 1
    assert body["approvals"]["total"] == 3
    assert body["approvals"]["link"] == "/approvals"
    assert body["shortages"]["open_shifts"] == 1
    assert body["shortages"]["schedules"][0]["schedule_id"] == org["published_id"]
    assert body["alerts"]["unread"] == 1
    assert body["alerts"]["items"][0]["link"] == "/insights"
    assert body["alerts"]["link"] == "/insights"

    # Manager gets the same ops shape (no admin-only system data).
    _create_user("manager@example.com", "manager")
    logout_token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": logout_token})
    _login(client, "manager@example.com")
    r = client.get("/api/v1/dashboard")
    assert r.status_code == 200
    assert r.json()["role"] == "manager"
    assert r.json()["system"] == {}
    assert r.json()["checklist"] == []


@requires_live_db
def test_ess_dashboard_and_unauthenticated(client: TestClient) -> None:
    org = _seed()
    ess_id = _create_user("ess@example.com", "ess", org["emp_id"])
    with OrmSession(get_engine()) as db:
        db.add(
            Notification(
                user_id=ess_id,
                kind="shift_reminder",
                title="Upcoming shift",
                body="Tomorrow",
                link="/my-schedule",
                payload={},
            )
        )
        db.commit()
    assert client.get("/api/v1/dashboard").status_code == 401
    _login(client, "ess@example.com")
    r = client.get("/api/v1/dashboard")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["role"] == "ess"
    assert body["redirect"] == "/my-schedule"
    assert body["counts"]["unread_notifications"] == 1
    # ESS response has no admin/analyst data sections populated.
    assert body["checklist"] == []
    assert body["system"] == {}
    assert body["drafts"] == []
    assert body["approvals"] == {}
    assert body["shortages"] == {}
    assert body["alerts"] == {}
