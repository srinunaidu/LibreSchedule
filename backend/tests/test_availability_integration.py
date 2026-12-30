# SPDX-License-Identifier: Apache-2.0
"""B08 integration tests (live PostgreSQL)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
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
                    "TRUNCATE availability_overrides, availability_rules, "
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
        return user.id


def _login(client: TestClient, email: str) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text


def _csrf(client: TestClient) -> str:
    return str(client.get("/api/v1/auth/csrf").json()["csrf_token"])


def _mk_employee(client: TestClient, csrf: str) -> dict[str, Any]:
    s = client.post(
        "/api/v1/org/sites",
        json={"code": "S1", "name": "Site", "timezone": "UTC"},
        headers={"X-CSRF-Token": csrf},
    )
    assert s.status_code == 201, s.text
    site = s.json()
    t = client.post(
        "/api/v1/org/teams",
        json={"site_id": site["id"], "code": "T1", "name": "Team"},
        headers={"X-CSRF-Token": csrf},
    )
    assert t.status_code == 201, t.text
    rrole = client.post(
        "/api/v1/org/job-roles", json={"code": "R1", "name": "Role"}, headers={"X-CSRF-Token": csrf}
    )
    assert rrole.status_code == 201, rrole.text
    e = client.post(
        "/api/v1/employees",
        json={
            "employee_number": "E1",
            "first_name": "First",
            "last_name": "Last",
            "email": "e1@example.com",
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
    return cast(dict[str, Any], e.json())


@requires_live_db
def test_admin_crud_rules_and_overrides(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    emp = _mk_employee(client, csrf)

    # create rule
    r = client.post(
        f"/api/v1/employees/{emp['id']}/availability-rules",
        json={"weekday": 1, "kind": "available", "start_time": "09:00:00", "end_time": "17:00:00"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    rule = r.json()
    assert rule["employee_id"] == emp["id"]

    # list
    r = client.get(f"/api/v1/employees/{emp['id']}/availability-rules")
    assert r.status_code == 200
    assert len(r.json()) == 1

    # update
    r = client.patch(
        f"/api/v1/employees/{emp['id']}/availability-rules/{rule['id']}",
        json={"start_time": "08:00:00", "end_time": "16:00:00"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    assert r.json()["start_time"] == "08:00:00"

    # overlap conflict
    r = client.post(
        f"/api/v1/employees/{emp['id']}/availability-rules",
        json={"weekday": 1, "kind": "available", "start_time": "10:00:00", "end_time": "12:00:00"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "overlap"

    # duplicate conflict
    r = client.post(
        f"/api/v1/employees/{emp['id']}/availability-rules",
        json={"weekday": 1, "kind": "available", "start_time": "08:00:00", "end_time": "16:00:00"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "conflict"

    # invalid window
    r = client.post(
        f"/api/v1/employees/{emp['id']}/availability-rules",
        json={"weekday": 2, "kind": "available", "start_time": "17:00:00", "end_time": "09:00:00"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"

    # delete
    r = client.delete(
        f"/api/v1/employees/{emp['id']}/availability-rules/{rule['id']}",
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 204

    # override CRUD
    r = client.post(
        f"/api/v1/employees/{emp['id']}/availability-overrides",
        json={
            "date": "2026-12-25",
            "kind": "unavailable",
            "start_time": None,
            "end_time": None,
            "note": "Holiday",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    ov = r.json()
    r = client.patch(
        f"/api/v1/employees/{emp['id']}/availability-overrides/{ov['id']}",
        json={"note": "Xmas"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200
    assert r.json()["note"] == "Xmas"
    r = client.get(f"/api/v1/employees/{emp['id']}/availability-overrides")
    assert r.status_code == 200
    assert len(r.json()) == 1
    r = client.delete(
        f"/api/v1/employees/{emp['id']}/availability-overrides/{ov['id']}",
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 204


@requires_live_db
def test_analyst_read_update_only_and_audit(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    emp = _mk_employee(client, csrf)
    # admin creates rule
    r = client.post(
        f"/api/v1/employees/{emp['id']}/availability-rules",
        json={"weekday": 2, "kind": "available", "start_time": "09:00:00", "end_time": "17:00:00"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201
    rule_id = r.json()["id"]

    # analyst
    _create_user("analyst@example.com", "analyst")
    # login as analyst (new client session)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    _login(client, "analyst@example.com")
    csrf2 = _csrf(client)

    # read ok
    r = client.get(f"/api/v1/employees/{emp['id']}/availability-rules")
    assert r.status_code == 200

    # update ok (audited)
    r = client.patch(
        f"/api/v1/employees/{emp['id']}/availability-rules/{rule_id}",
        json={"end_time": "18:00:00"},
        headers={"X-CSRF-Token": csrf2},
    )
    assert r.status_code == 200, r.text

    # create forbidden
    r = client.post(
        f"/api/v1/employees/{emp['id']}/availability-rules",
        json={"weekday": 3, "kind": "available", "start_time": None, "end_time": None},
        headers={"X-CSRF-Token": csrf2},
    )
    assert r.status_code == 403

    # delete forbidden
    r = client.delete(
        f"/api/v1/employees/{emp['id']}/availability-rules/{rule_id}",
        headers={"X-CSRF-Token": csrf2},
    )
    assert r.status_code == 403

    # CSRF required
    r = client.patch(
        f"/api/v1/employees/{emp['id']}/availability-rules/{rule_id}", json={"end_time": "19:00:00"}
    )
    assert r.status_code == 403

    # audit contains update
    with OrmSession(get_engine()) as db:
        rows = (
            db.execute(
                text(
                    "SELECT action, before, after FROM audit_log "
                    "WHERE action = 'availability.rule.update' ORDER BY id"
                )
            )
            .mappings()
            .all()
        )
        assert len(rows) >= 1
        assert rows[-1]["before"] is not None
        assert rows[-1]["after"] is not None
