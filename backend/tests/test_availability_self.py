# SPDX-License-Identifier: Apache-2.0
"""B08 self-endpoint integration tests (live PostgreSQL)."""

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


def _mk_employee(
    client: TestClient, csrf: str, number: str = "E1", email: str | None = "e1@example.com"
) -> dict[str, Any]:
    s = client.post(
        "/api/v1/org/sites",
        json={"code": "S1", "name": "Site", "timezone": "UTC"},
        headers={"X-CSRF-Token": csrf},
    )
    if s.status_code != 201:
        # maybe exists from earlier in test; fetch
        sites = client.get("/api/v1/org/sites").json()["items"]
        site = sites[0]
    else:
        site = s.json()
    t = client.post(
        "/api/v1/org/teams",
        json={"site_id": site["id"], "code": f"T{number}", "name": "Team"},
        headers={"X-CSRF-Token": csrf},
    )
    rrole = client.post(
        "/api/v1/org/job-roles",
        json={"code": f"R{number}", "name": "Role"},
        headers={"X-CSRF-Token": csrf},
    )
    # if conflict, create unique
    if t.status_code != 201 or rrole.status_code != 201:
        # fallback: use existing
        teams = client.get("/api/v1/org/teams").json()["items"]
        roles = client.get("/api/v1/org/job-roles").json()["items"]
        team_id = teams[0]["id"]
        role_id = roles[0]["id"]
    else:
        team_id = t.json()["id"]
        role_id = rrole.json()["id"]
    e = client.post(
        "/api/v1/employees",
        json={
            "employee_number": number,
            "first_name": "First",
            "last_name": "Last",
            "email": email,
            "site_id": site["id"],
            "team_id": team_id,
            "job_role_id": role_id,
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
def test_self_endpoints_bind_to_session_employee(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    emp1 = _mk_employee(client, csrf, "E1", "e1@example.com")
    emp2 = _mk_employee(client, csrf, "E2", "e2@example.com")

    # ESS user linked to emp1
    _create_user("ess@example.com", "ess", employee_id=emp1["id"])
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    _login(client, "ess@example.com")
    csrf2 = _csrf(client)

    # create self rule (ignores any employee id in body - none accepted)
    r = client.post(
        "/api/v1/me/availability/rules",
        json={"weekday": 1, "kind": "available", "start_time": None, "end_time": None},
        headers={"X-CSRF-Token": csrf2},
    )
    assert r.status_code == 201, r.text
    rule = r.json()
    assert rule["employee_id"] == emp1["id"]

    # list self
    r = client.get("/api/v1/me/availability/rules")
    assert r.status_code == 200
    assert len(r.json()) == 1
    assert r.json()[0]["employee_id"] == emp1["id"]

    # cannot see other employee's data via self endpoints (self is bound to emp1)
    # admin adds rule to emp2
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf2})
    _login(client, "admin@example.com")
    csrf3 = _csrf(client)
    r = client.post(
        f"/api/v1/employees/{emp2['id']}/availability-rules",
        json={"weekday": 2, "kind": "unavailable", "start_time": None, "end_time": None},
        headers={"X-CSRF-Token": csrf3},
    )
    assert r.status_code == 201

    # ESS still sees only own
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf3})
    _login(client, "ess@example.com")
    csrf4 = _csrf(client)
    r = client.get("/api/v1/me/availability/rules")
    assert r.status_code == 200
    assert all(row["employee_id"] == emp1["id"] for row in r.json())

    # update/delete own
    r = client.patch(
        f"/api/v1/me/availability/rules/{rule['id']}",
        json={"kind": "unavailable"},
        headers={"X-CSRF-Token": csrf4},
    )
    assert r.status_code == 200
    r = client.delete(
        f"/api/v1/me/availability/rules/{rule['id']}", headers={"X-CSRF-Token": csrf4}
    )
    assert r.status_code == 204

    # override CRUD
    r = client.post(
        "/api/v1/me/availability/overrides",
        json={
            "date": "2026-12-31",
            "kind": "unavailable",
            "start_time": None,
            "end_time": None,
            "note": "NYE",
        },
        headers={"X-CSRF-Token": csrf4},
    )
    assert r.status_code == 201
    ov = r.json()
    assert ov["employee_id"] == emp1["id"]
    r = client.patch(
        f"/api/v1/me/availability/overrides/{ov['id']}",
        json={"note": "NYE2"},
        headers={"X-CSRF-Token": csrf4},
    )
    assert r.status_code == 200
    r = client.delete(
        f"/api/v1/me/availability/overrides/{ov['id']}", headers={"X-CSRF-Token": csrf4}
    )
    assert r.status_code == 204


@requires_live_db
def test_self_no_linked_employee_404(client: TestClient) -> None:
    _create_user("ess2@example.com", "ess", employee_id=None)
    _login(client, "ess2@example.com")
    r = client.get("/api/v1/me/availability/rules")
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"
