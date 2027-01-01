# SPDX-License-Identifier: Apache-2.0
"""B22 swaps/giveaways/open-shift claims integration tests (live PostgreSQL)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date, time, timedelta

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models.org import ShiftBlock, ShiftTemplate, Site, Team
from libreschedule.models.schedule import Schedule, ScheduleAssignment, ScheduleStatus
from libreschedule.models.workforce import Employee, EmploymentStatus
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
                    "TRUNCATE swap_requests, notifications, schedule_change_requests, "
                    "schedule_assignments, schedules, solver_runs, "
                    "time_off_days, time_off_requests, time_off_types, "
                    "availability_overrides, availability_rules, "
                    "pattern_assignments, employee_skills, employees, "
                    "shift_pattern_slots, shift_patterns, shift_templates, shift_blocks, "
                    "teams, job_roles, skills, sites, "
                    "audit_log, user_tokens, sessions, users "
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


def _csrf(client: TestClient) -> dict[str, str]:
    token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return {"X-CSRF-Token": token}


def _seed_published_schedule() -> dict[str, int]:
    with OrmSession(get_engine()) as db:
        site = Site(code="S1", name="Site 1", timezone="UTC")
        db.add(site)
        db.flush()
        team = Team(site_id=site.id, code="T1", name="Team 1")
        db.add(team)
        db.flush()
        from libreschedule.models.org import JobRole

        role = JobRole(code="R1", name="Role 1")
        db.add(role)
        db.flush()
        e1 = Employee(
            employee_number="E1",
            first_name="A",
            last_name="One",
            site_id=site.id,
            team_id=team.id,
            job_role_id=role.id,
            employment_status=EmploymentStatus.ACTIVE,
            contracted_hours_per_week=40,
            max_hours_per_week=40,
        )
        e2 = Employee(
            employee_number="E2",
            first_name="B",
            last_name="Two",
            site_id=site.id,
            team_id=team.id,
            job_role_id=role.id,
            employment_status=EmploymentStatus.ACTIVE,
            contracted_hours_per_week=40,
            max_hours_per_week=40,
        )
        db.add_all([e1, e2])
        db.flush()
        sb = ShiftBlock(
            site_id=site.id,
            code="DAY",
            name="Day",
            window_start=time(8, 0),
            window_end=time(16, 0),
        )
        db.add(sb)
        db.flush()
        st = ShiftTemplate(
            site_id=site.id,
            shift_block_id=sb.id,
            code="D8",
            name="Day 8",
            start_time="08:00",
            end_time="16:00",
            duration_minutes=480,
            break_minutes=30,
            crosses_midnight=False,
        )
        db.add(st)
        db.flush()
        ws = date(2026, 1, 5)  # Monday
        sch = Schedule(site_id=site.id, week_start=ws, version=1, status=ScheduleStatus.PUBLISHED)
        db.add(sch)
        db.flush()
        a1 = ScheduleAssignment(
            schedule_id=sch.id, employee_id=e1.id, shift_template_id=st.id, date=ws, source="manual"
        )
        a2 = ScheduleAssignment(
            schedule_id=sch.id,
            employee_id=e2.id,
            shift_template_id=st.id,
            date=ws + timedelta(days=1),
            source="manual",
        )
        a_open = ScheduleAssignment(
            schedule_id=sch.id,
            employee_id=None,
            shift_template_id=st.id,
            date=ws + timedelta(days=2),
            source="manual",
        )
        db.add_all([a1, a2, a_open])
        db.commit()
        return {
            "site_id": site.id,
            "team_id": team.id,
            "e1": e1.id,
            "e2": e2.id,
            "schedule_id": sch.id,
            "a1": a1.id,
            "a2": a2.id,
            "a_open": a_open.id,
            "st": st.id,
        }


@requires_live_db
def test_giveaway_create_accept_approve_creates_draft(client: TestClient) -> None:
    ids = _seed_published_schedule()
    _create_user("e1@example.com", "ess", employee_id=ids["e1"])
    _create_user("e2@example.com", "ess", employee_id=ids["e2"])
    _create_user("admin@example.com", "admin")

    _login(client, "e1@example.com")
    r = client.post(
        "/api/v1/me/swap-requests",
        json={"requester_assignment_id": ids["a1"], "kind": "giveaway", "reason": "need off"},
        headers=_csrf(client),
    )
    assert r.status_code == 200, r.text
    swap_id = r.json()["id"]
    assert r.json()["status"] == "open"

    _login(client, "e2@example.com")
    r = client.post(f"/api/v1/me/swap-requests/{swap_id}/accept", headers=_csrf(client))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "pending_approval"
    assert r.json()["target_employee_id"] == ids["e2"]

    _login(client, "admin@example.com")
    r = client.post(
        f"/api/v1/swap-requests/{swap_id}/approve",
        json={"decision_note": "ok"},
        headers=_csrf(client),
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"

    with OrmSession(get_engine()) as db:
        pub = db.get(Schedule, ids["schedule_id"])
        assert pub is not None
        # published assignment unchanged
        a1 = db.get(ScheduleAssignment, ids["a1"])
        assert a1 is not None
        assert a1.employee_id == ids["e1"]
        # draft exists with applied change
        drafts = list(
            db.scalars(
                select(Schedule).where(
                    Schedule.site_id == ids["site_id"],
                    Schedule.week_start == date(2026, 1, 5),
                    Schedule.status == ScheduleStatus.DRAFT,
                )
            ).all()
        )
        assert len(drafts) == 1
        draft_a1 = db.scalar(
            select(ScheduleAssignment).where(
                ScheduleAssignment.schedule_id == drafts[0].id,
                ScheduleAssignment.date == date(2026, 1, 5),
                ScheduleAssignment.shift_template_id == ids["st"],
            )
        )
        assert draft_a1 is not None
        assert draft_a1.employee_id == ids["e2"]


@requires_live_db
def test_open_shift_claim_requires_approval(client: TestClient) -> None:
    ids = _seed_published_schedule()
    _create_user("e2@example.com", "ess", employee_id=ids["e2"])
    _login(client, "e2@example.com")
    r = client.post(f"/api/v1/me/open-shifts/{ids['a_open']}/claim", headers=_csrf(client))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "pending_approval"
    assert body["kind"] == "giveaway"
    assert body["target_employee_id"] == ids["e2"]
    assert body["target_assignment_id"] is None


@requires_live_db
def test_invalid_transition_returns_409(client: TestClient) -> None:
    ids = _seed_published_schedule()
    _create_user("e1@example.com", "ess", employee_id=ids["e1"])
    _create_user("admin@example.com", "admin")
    _login(client, "e1@example.com")
    r = client.post(
        "/api/v1/me/swap-requests",
        json={"requester_assignment_id": ids["a1"], "kind": "giveaway"},
        headers=_csrf(client),
    )
    assert r.status_code == 200
    swap_id = r.json()["id"]
    # withdraw
    r = client.post(f"/api/v1/me/swap-requests/{swap_id}/withdraw", headers=_csrf(client))
    assert r.status_code == 200
    # cannot approve withdrawn
    _login(client, "admin@example.com")
    r = client.post(f"/api/v1/swap-requests/{swap_id}/approve", json={}, headers=_csrf(client))
    assert r.status_code == 409
    assert r.json()["code"] == "invalid_transition"


@requires_live_db
def test_cross_employee_cannot_read_other_swap(client: TestClient) -> None:
    ids = _seed_published_schedule()
    _create_user("e1@example.com", "ess", employee_id=ids["e1"])
    # third employee not involved
    with OrmSession(get_engine()) as db:
        e3 = Employee(
            employee_number="E3",
            first_name="C",
            last_name="Three",
            site_id=ids["site_id"],
            team_id=ids["team_id"],
            job_role_id=1,
            employment_status=EmploymentStatus.ACTIVE,
            contracted_hours_per_week=40,
            max_hours_per_week=40,
        )
        db.add(e3)
        db.commit()
        e3id = e3.id
    _create_user("e3@example.com", "ess", employee_id=e3id)

    _login(client, "e1@example.com")
    r = client.post(
        "/api/v1/me/swap-requests",
        json={"requester_assignment_id": ids["a1"], "kind": "giveaway"},
        headers=_csrf(client),
    )
    swap_id = r.json()["id"]

    _login(client, "e3@example.com")
    r = client.get(f"/api/v1/me/swap-requests/{swap_id}")
    assert r.status_code == 404
