# SPDX-License-Identifier: Apache-2.0
"""B06 integration tests (live PostgreSQL)."""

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
                    "TRUNCATE pattern_assignments, employee_skills, employees, "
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


def _create_user(
    email: str, role: str, *, active: bool = True, employee_id: int | None = None
) -> int:
    with OrmSession(get_engine()) as db:
        from libreschedule.models import User

        user = User(
            email=email,
            display_name=email,
            password_hash=hash_password(PASSWORD),
            role_code=role,
            active=active,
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


def _mk_site(client: TestClient, csrf: str, code: str = "S1") -> dict[str, Any]:
    r = client.post(
        "/api/v1/org/sites",
        json={"code": code, "name": "Site " + code, "timezone": "America/New_York"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return cast(dict[str, Any], r.json())


def _mk_team(client: TestClient, csrf: str, site_id: int, code: str = "T1") -> dict[str, Any]:
    r = client.post(
        "/api/v1/org/teams",
        json={"site_id": site_id, "code": code, "name": "Team " + code},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return cast(dict[str, Any], r.json())


def _mk_role(client: TestClient, csrf: str, code: str = "R1") -> dict[str, Any]:
    r = client.post(
        "/api/v1/org/job-roles",
        json={"code": code, "name": "Role " + code},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return cast(dict[str, Any], r.json())


def _mk_skill(client: TestClient, csrf: str, code: str = "SK1") -> dict[str, Any]:
    r = client.post(
        "/api/v1/org/skills",
        json={"code": code, "name": "Skill " + code},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return cast(dict[str, Any], r.json())


def _mk_block(client: TestClient, csrf: str, site_id: int, code: str = "B1") -> dict[str, Any]:
    r = client.post(
        "/api/v1/org/shift-blocks",
        json={
            "site_id": site_id,
            "code": code,
            "name": "Block " + code,
            "window_start": "06:00:00",
            "window_end": "14:00:00",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return cast(dict[str, Any], r.json())


def _mk_pattern(client: TestClient, csrf: str, site_id: int, code: str = "P1") -> dict[str, Any]:
    r = client.post(
        "/api/v1/org/shift-patterns",
        json={
            "site_id": site_id,
            "code": code,
            "name": "Pattern " + code,
            "cycle_weeks": 1,
            "anchor_date": "2026-01-05",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return cast(dict[str, Any], r.json())


def _mk_employee(
    client: TestClient,
    csrf: str,
    *,
    site_id: int,
    team_id: int | None,
    job_role_id: int,
    number: str = "E1",
    email: str | None = "e1@example.com",
) -> dict[str, Any]:
    r = client.post(
        "/api/v1/employees",
        json={
            "employee_number": number,
            "first_name": "First",
            "last_name": "Last",
            "email": email,
            "site_id": site_id,
            "team_id": team_id,
            "job_role_id": job_role_id,
            "employment_status": "active",
            "contracted_hours_per_week": "40.00",
            "max_hours_per_week": "48.00",
            "seniority_date": "2020-01-01",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return cast(dict[str, Any], r.json())


def _bootstrap_org(client: TestClient) -> dict[str, Any]:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    s1 = _mk_site(client, csrf, "S1")
    s2 = _mk_site(client, csrf, "S2")
    t1 = _mk_team(client, csrf, s1["id"], "T1")
    t2 = _mk_team(client, csrf, s2["id"], "T2")
    role = _mk_role(client, csrf, "R1")
    skill = _mk_skill(client, csrf, "SK1")
    p1 = _mk_pattern(client, csrf, s1["id"], "P1")
    p2 = _mk_pattern(client, csrf, s2["id"], "P2")
    return {
        "csrf": csrf,
        "s1": s1,
        "s2": s2,
        "t1": t1,
        "t2": t2,
        "role": role,
        "skill": skill,
        "p1": p1,
        "p2": p2,
    }


@requires_live_db
def test_employee_crud_validation_and_archive(client: TestClient) -> None:
    ctx = _bootstrap_org(client)
    csrf = ctx["csrf"]

    emp = _mk_employee(
        client,
        csrf,
        site_id=ctx["s1"]["id"],
        team_id=ctx["t1"]["id"],
        job_role_id=ctx["role"]["id"],
    )
    assert emp["employee_number"] == "E1"

    # duplicate employee_number
    r = client.post(
        "/api/v1/employees",
        json={
            "employee_number": "E1",
            "first_name": "A",
            "last_name": "B",
            "email": "other@example.com",
            "site_id": ctx["s1"]["id"],
            "team_id": ctx["t1"]["id"],
            "job_role_id": ctx["role"]["id"],
            "employment_status": "active",
            "contracted_hours_per_week": "40.00",
            "max_hours_per_week": "40.00",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409
    assert r.json()["code"] == "conflict"

    # duplicate email (case-insensitive)
    r = client.post(
        "/api/v1/employees",
        json={
            "employee_number": "E2",
            "first_name": "A",
            "last_name": "B",
            "email": "E1@EXAMPLE.COM",
            "site_id": ctx["s1"]["id"],
            "team_id": ctx["t1"]["id"],
            "job_role_id": ctx["role"]["id"],
            "employment_status": "active",
            "contracted_hours_per_week": "40.00",
            "max_hours_per_week": "40.00",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409

    # team/site mismatch
    r = client.post(
        "/api/v1/employees",
        json={
            "employee_number": "E2",
            "first_name": "A",
            "last_name": "B",
            "email": "e2@example.com",
            "site_id": ctx["s1"]["id"],
            "team_id": ctx["t2"]["id"],
            "job_role_id": ctx["role"]["id"],
            "employment_status": "active",
            "contracted_hours_per_week": "40.00",
            "max_hours_per_week": "40.00",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "site_mismatch"

    # invalid hours
    r = client.post(
        "/api/v1/employees",
        json={
            "employee_number": "E2",
            "first_name": "A",
            "last_name": "B",
            "email": "e2@example.com",
            "site_id": ctx["s1"]["id"],
            "team_id": ctx["t1"]["id"],
            "job_role_id": ctx["role"]["id"],
            "employment_status": "active",
            "contracted_hours_per_week": "50.00",
            "max_hours_per_week": "40.00",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422

    # invalid status
    r = client.post(
        "/api/v1/employees",
        json={
            "employee_number": "E2",
            "first_name": "A",
            "last_name": "B",
            "email": "e2@example.com",
            "site_id": ctx["s1"]["id"],
            "team_id": ctx["t1"]["id"],
            "job_role_id": ctx["role"]["id"],
            "employment_status": "bogus",
            "contracted_hours_per_week": "40.00",
            "max_hours_per_week": "40.00",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422

    # list/search
    r = client.get("/api/v1/employees", params={"q": "E1"})
    assert r.status_code == 200
    assert r.json()["total"] == 1

    # archive/restore
    r = client.post(f"/api/v1/employees/{emp['id']}/archive", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    assert r.json()["archived_at"] is not None
    r = client.get("/api/v1/employees")
    assert r.json()["total"] == 0
    r = client.get("/api/v1/employees", params={"archived": True})
    assert r.json()["total"] == 1
    r = client.post(f"/api/v1/employees/{emp['id']}/restore", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    assert r.json()["archived_at"] is None


@requires_live_db
def test_skills_and_delete_reference_block(client: TestClient) -> None:
    ctx = _bootstrap_org(client)
    csrf = ctx["csrf"]
    emp = _mk_employee(
        client,
        csrf,
        site_id=ctx["s1"]["id"],
        team_id=ctx["t1"]["id"],
        job_role_id=ctx["role"]["id"],
    )
    skill = ctx["skill"]

    # add
    r = client.post(
        f"/api/v1/employees/{emp['id']}/skills/{skill['id']}",
        json={"level": 3},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    assert r.json()["level"] == 3

    # duplicate rejected
    r = client.post(
        f"/api/v1/employees/{emp['id']}/skills/{skill['id']}",
        json={"level": 2},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409

    # update via PUT
    r = client.put(
        f"/api/v1/employees/{emp['id']}/skills/{skill['id']}",
        json={"level": 4},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200
    assert r.json()["level"] == 4

    # detail includes skills
    r = client.get(f"/api/v1/employees/{emp['id']}")
    assert r.status_code == 200
    assert len(r.json()["skills"]) == 1

    # delete blocked when referenced (skill exists)
    r = client.delete(f"/api/v1/employees/{emp['id']}", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 409

    # remove skill
    r = client.delete(
        f"/api/v1/employees/{emp['id']}/skills/{skill['id']}", headers={"X-CSRF-Token": csrf}
    )
    assert r.status_code == 200

    # remove missing -> 404
    r = client.delete(
        f"/api/v1/employees/{emp['id']}/skills/{skill['id']}", headers={"X-CSRF-Token": csrf}
    )
    assert r.status_code == 404

    # now delete employee succeeds (unreferenced)
    r = client.delete(f"/api/v1/employees/{emp['id']}", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    assert r.json()["deleted"] is True


@requires_live_db
def test_pattern_assignment_overlap_and_bulk_atomic(client: TestClient) -> None:
    ctx = _bootstrap_org(client)
    csrf = ctx["csrf"]
    e1 = _mk_employee(
        client,
        csrf,
        site_id=ctx["s1"]["id"],
        team_id=ctx["t1"]["id"],
        job_role_id=ctx["role"]["id"],
        number="E1",
        email="e1@example.com",
    )
    e2 = _mk_employee(
        client,
        csrf,
        site_id=ctx["s1"]["id"],
        team_id=ctx["t1"]["id"],
        job_role_id=ctx["role"]["id"],
        number="E2",
        email="e2@example.com",
    )

    # create assignment
    r = client.post(
        "/api/v1/pattern-assignments",
        json={
            "employee_id": e1["id"],
            "pattern_id": ctx["p1"]["id"],
            "effective_from": "2026-01-01",
            "effective_to": "2026-01-31",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    a1 = r.json()

    # overlap rejected
    r = client.post(
        "/api/v1/pattern-assignments",
        json={
            "employee_id": e1["id"],
            "pattern_id": ctx["p1"]["id"],
            "effective_from": "2026-01-15",
            "effective_to": "2026-02-15",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409
    assert r.json()["code"] == "pattern_assignment_overlap"
    assert r.json()["errors"][0]["conflicting_assignment_id"] == a1["id"]

    # site mismatch (pattern from other site)
    r = client.post(
        "/api/v1/pattern-assignments",
        json={
            "employee_id": e1["id"],
            "pattern_id": ctx["p2"]["id"],
            "effective_from": "2026-03-01",
            "effective_to": None,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "site_mismatch"

    # bulk atomic: e2 is fine but e1 overlaps => whole request fails, no rows for e2
    r = client.post(
        "/api/v1/pattern-assignments/bulk",
        json={
            "pattern_id": ctx["p1"]["id"],
            "effective_from": "2026-01-15",
            "effective_to": "2026-02-15",
            "employee_ids": [e2["id"], e1["id"]],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code in (409, 422)
    body = r.json()
    assert body["code"] == "pattern_assignment_overlap"
    # e2 should have no assignment created
    r = client.get(f"/api/v1/employees/{e2['id']}/pattern-assignments")
    assert r.status_code == 200
    assert r.json() == []

    # bulk success
    r = client.post(
        "/api/v1/pattern-assignments/bulk",
        json={
            "pattern_id": ctx["p1"]["id"],
            "effective_from": "2026-03-01",
            "effective_to": None,
            "employee_ids": [e1["id"], e2["id"]],
        },
        headers={"X-CSRF-Token": csrf},
    )
    # e1 still has open overlap? first assignment ends 2026-01-31 so 2026-03-01 onward is fine
    assert r.status_code == 201, r.text
    assert r.json()["count"] == 2

    # patch end-date (normal change) - set e1's open assignment to end
    # find the open one
    r = client.get(f"/api/v1/employees/{e1['id']}/pattern-assignments")
    assignments = r.json()
    open_one = [a for a in assignments if a["effective_to"] is None][0]
    r = client.patch(
        f"/api/v1/pattern-assignments/{open_one['id']}",
        json={"effective_to": "2026-06-30"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200
    assert r.json()["effective_to"] == "2026-06-30"


@requires_live_db
def test_rbac_ess_self_only_and_audit(client: TestClient) -> None:
    ctx = _bootstrap_org(client)
    csrf_admin = ctx["csrf"]
    emp = _mk_employee(
        client,
        csrf_admin,
        site_id=ctx["s1"]["id"],
        team_id=ctx["t1"]["id"],
        job_role_id=ctx["role"]["id"],
        number="E1",
        email="e1@example.com",
    )

    # create ESS user linked to employee
    _create_user("ess@example.com", "ess", employee_id=emp["id"])
    # create another employee for cross-access check
    emp2 = _mk_employee(
        client,
        csrf_admin,
        site_id=ctx["s1"]["id"],
        team_id=ctx["t1"]["id"],
        job_role_id=ctx["role"]["id"],
        number="E2",
        email="e2@example.com",
    )

    # login as ESS
    _login(client, "ess@example.com")
    csrf_ess = _csrf(client)

    # ESS cannot list employees
    r = client.get("/api/v1/employees")
    assert r.status_code == 403

    # ESS cannot read other employee by id
    r = client.get(f"/api/v1/employees/{emp2['id']}")
    assert r.status_code == 403

    # ESS can read self via /me
    r = client.get("/api/v1/me/employee")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == emp["id"]
    assert body["employee_number"] == "E1"

    # ESS can read own skills
    r = client.get("/api/v1/me/employee/skills")
    assert r.status_code == 200
    assert r.json() == []

    # ESS cannot create employee
    r = client.post(
        "/api/v1/employees",
        json={
            "employee_number": "X",
            "first_name": "X",
            "last_name": "X",
            "email": "x@example.com",
            "site_id": ctx["s1"]["id"],
            "team_id": ctx["t1"]["id"],
            "job_role_id": ctx["role"]["id"],
            "employment_status": "active",
            "contracted_hours_per_week": "40.00",
            "max_hours_per_week": "40.00",
        },
        headers={"X-CSRF-Token": csrf_ess},
    )
    assert r.status_code == 403

    # audit rows exist for employee create
    with OrmSession(get_engine()) as db:
        rows = list(
            db.execute(
                text(
                    "SELECT action, resource_type FROM audit_log "
                    "WHERE action LIKE 'org.employee.%' ORDER BY id"
                )
            )
            .mappings()
            .all()
        )
    actions = [r["action"] for r in rows]
    assert "org.employee.create" in actions
