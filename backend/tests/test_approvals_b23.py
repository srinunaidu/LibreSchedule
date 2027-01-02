# SPDX-License-Identifier: Apache-2.0
"""B23 integration tests (live PostgreSQL)."""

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
                    "TRUNCATE "
                    "swap_requests, schedule_change_requests, "
                    "schedule_assignments, schedules, solver_runs, "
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


def _mk_org(client: TestClient, csrf: str, n: str = "1") -> dict[str, Any]:
    s = client.post(
        "/api/v1/org/sites",
        json={"code": f"S{n}", "name": f"Site {n}", "timezone": "UTC"},
        headers={"X-CSRF-Token": csrf},
    )
    assert s.status_code == 201, s.text
    site = s.json()
    t = client.post(
        "/api/v1/org/teams",
        json={"site_id": site["id"], "code": f"T{n}", "name": f"Team {n}"},
        headers={"X-CSRF-Token": csrf},
    )
    assert t.status_code == 201, t.text
    rrole = client.post(
        "/api/v1/org/job-roles",
        json={"code": f"R{n}", "name": f"Role {n}"},
        headers={"X-CSRF-Token": csrf},
    )
    assert rrole.status_code == 201, rrole.text
    return {"site": site, "team": t.json(), "role": rrole.json()}


def _mk_employee(
    client: TestClient, csrf: str, org: dict[str, Any], n: str = "1"
) -> dict[str, Any]:
    e = client.post(
        "/api/v1/employees",
        json={
            "site_id": org["site"]["id"],
            "team_id": org["team"]["id"],
            "job_role_id": org["role"]["id"],
            "employee_number": f"E{n}",
            "first_name": "Test",
            "last_name": f"User{n}",
            "email": f"e{n}@example.com",
            "employment_status": "active",
            "contracted_hours_per_week": "40.00",
            "max_hours_per_week": "40.00",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert e.status_code == 201, e.text
    return cast(dict[str, Any], e.json())


def _mk_shift_template(client: TestClient, csrf: str, *, site_id: int) -> dict[str, Any]:
    # need shift block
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
    st = client.post(
        "/api/v1/org/shift-templates",
        json={
            "site_id": site_id,
            "shift_block_id": b.json()["id"],
            "code": "D1",
            "name": "Day shift",
            "start_time": "09:00:00",
            "end_time": "17:00:00",
            "duration_minutes": 450,
            "break_minutes": 30,
            "crosses_midnight": False,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert st.status_code == 201, st.text
    return cast(dict[str, Any], st.json())


@requires_live_db
def test_inbox_aggregates_and_decides_time_off(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    org = _mk_org(client, csrf, "1")
    emp = _mk_employee(client, csrf, org, "1")

    # time-off type + request
    tt = client.post(
        "/api/v1/time-off-types",
        json={"code": "VAC", "name": "Vacation", "counts_as_absence": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert tt.status_code == 201, tt.text
    req = client.post(
        "/api/v1/time-off-requests",
        json={
            "employee_id": emp["id"],
            "type_id": tt.json()["id"],
            "start_date": "2026-02-02",
            "end_date": "2026-02-03",
            "partial_day": "full",
            "reason": "trip",
        },
        headers={"X-CSRF-Token": csrf},
    )
    # admin-created via /me would need linked user; use direct DB insert for simplicity
    if req.status_code != 201:
        # create via DB as submitted
        from libreschedule.models.time_off import PartialDay, TimeOffRequest, TimeOffStatus
        from libreschedule.services.time_off import utcnow

        with OrmSession(get_engine()) as db:
            r = TimeOffRequest(
                employee_id=emp["id"],
                type_id=tt.json()["id"],
                start_date=date(2026, 2, 2),
                end_date=date(2026, 2, 3),
                partial_day=PartialDay.FULL,
                reason="trip",
                status=TimeOffStatus.SUBMITTED,
                submitted_at=utcnow(),
            )
            db.add(r)
            db.commit()
            time_off_id = int(r.id)
    else:
        time_off_id = int(req.json()["id"])

    r = client.get("/api/v1/approvals/inbox", params={"type": "time_off"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["total"] >= 1
    assert any(it["item_type"] == "time_off" and it["id"] == time_off_id for it in data["items"])

    # approve via inbox
    r2 = client.post(
        f"/api/v1/approvals/inbox/time_off/{time_off_id}/approve",
        json={"decision_note": "ok"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "approved"

    # idempotent approve
    r3 = client.post(
        f"/api/v1/approvals/inbox/time_off/{time_off_id}/approve",
        json={"decision_note": "ok"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r3.status_code == 200, r3.text
    assert r3.json()["detail"] == "noop"


@requires_live_db
def test_bulk_time_off_per_item_result(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    org = _mk_org(client, csrf, "1")
    emp = _mk_employee(client, csrf, org, "1")
    tt = client.post(
        "/api/v1/time-off-types",
        json={"code": "VAC", "name": "Vacation", "counts_as_absence": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert tt.status_code == 201
    type_id = tt.json()["id"]

    from libreschedule.models.time_off import PartialDay, TimeOffRequest, TimeOffStatus
    from libreschedule.services.time_off import utcnow

    ids: list[int] = []
    with OrmSession(get_engine()) as db:
        for i in range(2):
            r = TimeOffRequest(
                employee_id=emp["id"],
                type_id=type_id,
                start_date=date(2026, 3, 1 + i),
                end_date=date(2026, 3, 1 + i),
                partial_day=PartialDay.FULL,
                reason="x",
                status=TimeOffStatus.SUBMITTED,
                submitted_at=utcnow(),
            )
            db.add(r)
            db.flush()
            ids.append(int(r.id))
        # one already declined -> will fail as item but not batch
        bad = TimeOffRequest(
            employee_id=emp["id"],
            type_id=type_id,
            start_date=date(2026, 4, 1),
            end_date=date(2026, 4, 1),
            partial_day=PartialDay.FULL,
            reason="x",
            status=TimeOffStatus.DECLINED,
            submitted_at=utcnow(),
        )
        db.add(bad)
        db.commit()
        ids.append(int(bad.id))

    r = client.post(
        "/api/v1/approvals/inbox/time-off/bulk",
        json={"action": "approve", "ids": ids, "decision_note": "bulk ok"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["total"] == 3
    assert data["succeeded"] == 2
    assert data["failed"] == 1
    by_id = {it["id"]: it for it in data["items"]}
    assert by_id[ids[0]]["ok"] is True
    assert by_id[ids[2]]["ok"] is False


@requires_live_db
def test_approvals_rbac_and_open_shifts_draft_only(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("ess@example.com", "ess")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    org = _mk_org(client, csrf, "1")
    emp = _mk_employee(client, csrf, org, "1")
    st = _mk_shift_template(client, csrf, site_id=org["site"]["id"])

    # create draft schedule + open assignment
    sch = client.post(
        "/api/v1/schedules",
        json={"site_id": org["site"]["id"], "week_start": "2099-01-05"},
        headers={"X-CSRF-Token": csrf},
    )
    assert sch.status_code == 201, sch.text
    sched = sch.json()
    asg = client.post(
        f"/api/v1/schedules/{sched['id']}/assignments",
        json={
            "employee_id": None,
            "shift_template_id": st["id"],
            "date": "2099-01-05",
            "source": "manual",
            "locked": False,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert asg.status_code == 201, asg.text
    asg_id = asg.json()["id"]

    # list open shifts
    r = client.get(
        "/api/v1/open-shifts", params={"site_id": org["site"]["id"], "week_start": "2099-01-05"}
    )
    assert r.status_code == 200, r.text
    assert any(it["id"] == asg_id for it in r.json()["items"])

    # assign
    r2 = client.post(
        f"/api/v1/open-shifts/{asg_id}/assign",
        json={"employee_id": emp["id"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["employee_id"] == emp["id"]

    # make-open-pool on an assigned slot must be rejected (no silent unassign)
    r3 = client.post(
        f"/api/v1/open-shifts/{asg_id}/make-open-pool",
        headers={"X-CSRF-Token": csrf},
    )
    assert r3.status_code == 409, r3.text
    assert r3.json()["code"] == "already_assigned"

    # create another open slot for make-open-pool + discard
    asg2 = client.post(
        f"/api/v1/schedules/{sched['id']}/assignments",
        json={
            "employee_id": None,
            "shift_template_id": st["id"],
            "date": "2099-01-06",
            "source": "manual",
            "locked": False,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert asg2.status_code == 201, asg2.text
    asg2_id = asg2.json()["id"]

    # make-open-pool (draft, already open)
    r3b = client.post(
        f"/api/v1/open-shifts/{asg2_id}/make-open-pool",
        headers={"X-CSRF-Token": csrf},
    )
    assert r3b.status_code == 200, r3b.text
    assert r3b.json()["employee_id"] is None
    assert r3b.json()["source"] == "open_pool"

    # discard (draft)
    r4 = client.post(
        f"/api/v1/open-shifts/{asg2_id}/discard",
        headers={"X-CSRF-Token": csrf},
    )
    assert r4.status_code == 200, r4.text
    assert r4.json()["deleted"] is True

    # ESS denied
    _login(client, "ess@example.com")
    _csrf(client)
    r5 = client.get("/api/v1/approvals/inbox")
    assert r5.status_code == 403
    r6 = client.get(
        "/api/v1/open-shifts", params={"site_id": org["site"]["id"], "week_start": "2099-01-05"}
    )
    assert r6.status_code == 403
