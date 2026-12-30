# SPDX-License-Identifier: Apache-2.0
"""B09 integration tests (live PostgreSQL)."""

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
from libreschedule.models import AuditLog, Notification, TimeOffDay, TimeOffRequest, User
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
                    "TRUNCATE time_off_days, time_off_requests, time_off_types, notifications, "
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


def _mk_employee(client: TestClient, csrf: str, *, n: str = "1") -> dict[str, Any]:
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
    e = client.post(
        "/api/v1/employees",
        json={
            "employee_number": f"E{n}",
            "first_name": "First",
            "last_name": f"Last{n}",
            "email": f"e{n}@example.com",
            "site_id": site["id"],
            "team_id": t.json()["id"],
            "job_role_id": rrole.json()["id"],
            "employment_status": "active",
            "contracted_hours_per_week": "40.00",
            "max_hours_per_week": "40.00",
            "seniority_date": None,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert e.status_code == 201, e.text
    data: dict[str, Any] = e.json()
    return data


def _mk_type(client: TestClient, csrf: str, code: str = "VAC") -> dict[str, Any]:
    r = client.post(
        "/api/v1/time-off-types",
        json={"code": code, "name": "Vacation", "counts_as_absence": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


@requires_live_db
def test_ac_b09_2_3_6_submit_approve_creates_days_audit_notification(client: TestClient) -> None:
    # admin creates type and employee
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    emp = _mk_employee(client, csrf, n="1")
    typ = _mk_type(client, csrf)

    # ess linked to employee
    _create_user("ess@example.com", "ess", employee_id=emp["id"])
    _login(client, "ess@example.com")
    csrf = _csrf(client)

    # submit
    r = client.post(
        "/api/v1/me/time-off",
        json={
            "type_id": typ["id"],
            "start_date": "2026-02-01",
            "end_date": "2026-02-02",
            "partial_day": "full",
            "reason": "trip",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    req = r.json()
    assert req["status"] == "submitted"
    assert req["employee_id"] == emp["id"]

    # analyst approves
    _create_user("analyst@example.com", "analyst")
    _login(client, "analyst@example.com")
    csrf = _csrf(client)
    r2 = client.post(
        f"/api/v1/time-off-requests/{req['id']}/approve",
        json={"decision_note": "ok"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "approved"

    with OrmSession(get_engine()) as db:
        days = list(db.scalars(select(TimeOffDay).where(TimeOffDay.request_id == req["id"])))
        assert [d.date.isoformat() for d in days] == ["2026-02-01", "2026-02-02"]
        assert all(d.status.value == "approved" for d in days)

        audits = list(
            db.scalars(select(AuditLog).where(AuditLog.resource_type == "time_off_request"))
        )
        actions = {a.action for a in audits}
        assert "time_off.submit" in actions
        assert "time_off.approve" in actions

        notifs = list(
            db.scalars(select(Notification).where(Notification.kind == "time_off_decision"))
        )
        assert len(notifs) == 1
        assert notifs[0].user_id is not None
        payload = notifs[0].payload
        assert payload is not None
        assert payload["status"] == "approved"


@requires_live_db
def test_ac_b09_3_overlap_returns_409_and_no_partial_rows(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    emp = _mk_employee(client, csrf, n="1")
    typ = _mk_type(client, csrf)

    _create_user("ess@example.com", "ess", employee_id=emp["id"])
    _login(client, "ess@example.com")
    csrf = _csrf(client)
    # first request
    r1 = client.post(
        "/api/v1/me/time-off",
        json={
            "type_id": typ["id"],
            "start_date": "2026-03-01",
            "end_date": "2026-03-02",
            "partial_day": "full",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r1.status_code == 201
    # overlapping request
    r2 = client.post(
        "/api/v1/me/time-off",
        json={
            "type_id": typ["id"],
            "start_date": "2026-03-02",
            "end_date": "2026-03-03",
            "partial_day": "full",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r2.status_code == 201

    _login(client, "admin@example.com")
    csrf = _csrf(client)
    a1 = client.post(
        f"/api/v1/time-off-requests/{r1.json()['id']}/approve",
        json={},
        headers={"X-CSRF-Token": csrf},
    )
    assert a1.status_code == 200
    a2 = client.post(
        f"/api/v1/time-off-requests/{r2.json()['id']}/approve",
        json={},
        headers={"X-CSRF-Token": csrf},
    )
    assert a2.status_code == 409, a2.text
    assert a2.json()["code"] == "time_off_overlap"

    with OrmSession(get_engine()) as db:
        # only first request's days exist
        days = list(db.scalars(select(TimeOffDay)))
        assert len(days) == 2
        assert {d.request_id for d in days} == {r1.json()["id"]}
        # second request remains submitted
        req2 = db.get(TimeOffRequest, r2.json()["id"])
        assert req2 is not None
        assert req2.status.value == "submitted"


@requires_live_db
def test_ac_b09_2_invalid_transition_409(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    emp = _mk_employee(client, csrf, n="1")
    typ = _mk_type(client, csrf)
    _create_user("ess@example.com", "ess", employee_id=emp["id"])
    _login(client, "ess@example.com")
    csrf = _csrf(client)
    r = client.post(
        "/api/v1/me/time-off",
        json={
            "type_id": typ["id"],
            "start_date": "2026-04-01",
            "end_date": "2026-04-01",
            "partial_day": "full",
        },
        headers={"X-CSRF-Token": csrf},
    )
    req_id = r.json()["id"]
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    assert (
        client.post(
            f"/api/v1/time-off-requests/{req_id}/approve", json={}, headers={"X-CSRF-Token": csrf}
        ).status_code
        == 200
    )
    # approve again -> invalid transition
    r2 = client.post(
        f"/api/v1/time-off-requests/{req_id}/approve", json={}, headers={"X-CSRF-Token": csrf}
    )
    assert r2.status_code == 409
    assert r2.json()["code"] == "invalid_transition"
    # decline after approve -> invalid
    r3 = client.post(
        f"/api/v1/time-off-requests/{req_id}/decline", json={}, headers={"X-CSRF-Token": csrf}
    )
    assert r3.status_code == 409
    assert r3.json()["code"] == "invalid_transition"


@requires_live_db
def test_ac_b09_4_5_self_scope_and_rbac(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    emp1 = _mk_employee(client, csrf, n="1")
    emp2 = _mk_employee(client, csrf, n="2")
    typ = _mk_type(client, csrf)

    _create_user("ess1@example.com", "ess", employee_id=emp1["id"])
    _create_user("ess2@example.com", "ess", employee_id=emp2["id"])

    _login(client, "ess1@example.com")
    csrf = _csrf(client)
    r = client.post(
        "/api/v1/me/time-off",
        json={
            "type_id": typ["id"],
            "start_date": "2026-05-01",
            "end_date": "2026-05-01",
            "partial_day": "full",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201
    req_id = r.json()["id"]

    # ess2 cannot cancel ess1's request (no existence leak -> 404)
    _login(client, "ess2@example.com")
    csrf = _csrf(client)
    r_other = client.post(
        f"/api/v1/me/time-off/{req_id}/cancel", json={}, headers={"X-CSRF-Token": csrf}
    )
    assert r_other.status_code == 404

    # ess cannot approve/decline
    r_forbid = client.post(
        f"/api/v1/time-off-requests/{req_id}/approve", json={}, headers={"X-CSRF-Token": csrf}
    )
    assert r_forbid.status_code == 403

    # analyst can read queue and decline
    _create_user("analyst@example.com", "analyst")
    _login(client, "analyst@example.com")
    csrf = _csrf(client)
    lst = client.get("/api/v1/time-off-requests")
    assert lst.status_code == 200
    assert any(it["id"] == req_id for it in lst.json()["items"])
    dec = client.post(
        f"/api/v1/time-off-requests/{req_id}/decline",
        json={"decision_note": "no"},
        headers={"X-CSRF-Token": csrf},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "declined"

    # analyst cannot use admin cancel endpoint on an approved request (403 by permission)
    # make an approved request
    _login(client, "ess1@example.com")
    csrf = _csrf(client)
    r2 = client.post(
        "/api/v1/me/time-off",
        json={
            "type_id": typ["id"],
            "start_date": "2026-06-01",
            "end_date": "2026-06-01",
            "partial_day": "full",
        },
        headers={"X-CSRF-Token": csrf},
    )
    req2 = r2.json()["id"]
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    assert (
        client.post(
            f"/api/v1/time-off-requests/{req2}/approve", json={}, headers={"X-CSRF-Token": csrf}
        ).status_code
        == 200
    )

    _login(client, "analyst@example.com")
    csrf = _csrf(client)
    denied = client.post(
        f"/api/v1/time-off-requests/{req2}/cancel", json={}, headers={"X-CSRF-Token": csrf}
    )
    assert denied.status_code == 403

    # admin can cancel approved
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    ok = client.post(
        f"/api/v1/time-off-requests/{req2}/cancel",
        json={"decision_note": "admin cancel"},
        headers={"X-CSRF-Token": csrf},
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "cancelled"
    with OrmSession(get_engine()) as db:
        assert list(db.scalars(select(TimeOffDay).where(TimeOffDay.request_id == req2))) == []
