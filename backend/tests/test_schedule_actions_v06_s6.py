# SPDX-License-Identifier: Apache-2.0
"""V06-S6 integration: generate, re-solve, what-if schedule controls."""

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

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"),
]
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
                    "demand_history, holidays, settings, job_schedules, jobs, "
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
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert b.status_code == 201, b.text
    r = client.post(
        "/api/v1/org/shift-templates",
        json={
            "site_id": site_id,
            "shift_block_id": int(b.json()["id"]),
            "code": "D8",
            "name": "Day 8h",
            "start_time": "08:00:00",
            "end_time": "16:00:00",
            "duration_minutes": 480,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_team(client: TestClient, csrf: str, site_id: int, code: str = "T1") -> int:
    r = client.post(
        "/api/v1/org/teams",
        json={"site_id": site_id, "code": code, "name": "Team " + code},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_draft_schedule(
    client: TestClient, csrf: str, site_id: int, week_start: str = "2026-06-01"
) -> int:
    r = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": week_start},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _assert_problem(resp: Any, status: int, code: str | None = None) -> dict[str, Any]:
    assert resp.status_code == status, resp.text
    body = cast(dict[str, Any], resp.json())
    assert body.get("status") == status
    if code is not None:
        assert body.get("code") == code
    return body


def test_generate_enqueue_rejects_published_and_conflict(client: TestClient) -> None:
    """AC-V06-S6.1: generate enqueues for draft; duplicate active conflicts; published rejected."""
    _create_user("admin-s6@example.com", "admin")
    _login(client, "admin-s6@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf)
    sched_id = _mk_draft_schedule(client, csrf, site_id)

    r = client.post(
        f"/api/v1/schedules/{sched_id}/generate",
        json={"demand_source": "forecast"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "gen-1"},
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["solver_run"]["schedule_id"] == sched_id
    assert body["solver_run"]["status"] == "queued"
    assert body["solver_run"]["params"]["action"] == "generate"
    assert body["job_id"] > 0

    # duplicate active scope rejected (different idempotency key)
    r2 = client.post(
        f"/api/v1/schedules/{sched_id}/generate",
        json={"demand_source": "forecast"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "gen-2"},
    )
    _assert_problem(r2, 409)

    # publish then generate must be rejected (not draft)
    # create a fresh schedule to publish
    sched2 = _mk_draft_schedule(client, csrf, site_id, "2026-06-08")
    pub = client.post(
        f"/api/v1/schedules/{sched2}/publish",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pub-s2"},
    )
    assert pub.status_code == 200, pub.text
    r3 = client.post(
        f"/api/v1/schedules/{sched2}/generate",
        json={"demand_source": "forecast"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "gen-3"},
    )
    _assert_problem(r3, 409, "invalid_transition")


def test_resolve_draft_only_and_team_scope(client: TestClient) -> None:
    """AC-V06-S6.2: re-solve supports team-week or site-week on draft only; published rejected."""
    _create_user("admin-s6b@example.com", "admin")
    _login(client, "admin-s6b@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf, "S2")
    team_id = _mk_team(client, csrf, site_id, "T2")
    sched_id = _mk_draft_schedule(client, csrf, site_id, "2026-06-15")

    # team-week re-solve
    r = client.post(
        f"/api/v1/schedules/{sched_id}/re-solve",
        json={"team_id": team_id, "demand_source": "forecast"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "res-1"},
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["solver_run"]["params"]["action"] == "re_solve"
    assert body["solver_run"]["params"]["team_id"] == team_id

    # site-week re-solve on another draft
    sched2 = _mk_draft_schedule(client, csrf, site_id, "2026-06-22")
    r2 = client.post(
        f"/api/v1/schedules/{sched2}/re-solve",
        json={"demand_source": "demand"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "res-2"},
    )
    assert r2.status_code == 202, r2.text
    assert r2.json()["solver_run"]["params"]["kind"] == "site_week"

    # published reject
    pub = client.post(
        f"/api/v1/schedules/{sched2}/publish",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pub-s2b"},
    )
    assert pub.status_code == 200, pub.text
    r3 = client.post(
        f"/api/v1/schedules/{sched2}/re-solve",
        json={},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "res-3"},
    )
    _assert_problem(r3, 409, "invalid_transition")


def test_what_if_does_not_mutate_assignments(client: TestClient) -> None:
    """AC-V06-S6.3: what-if enqueues labeled run and does not mutate source assignments."""
    _create_user("admin-s6c@example.com", "admin")
    _login(client, "admin-s6c@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf, "S3")
    tmpl_id = _mk_shift_template(client, csrf, site_id)
    sched_id = _mk_draft_schedule(client, csrf, site_id, "2099-01-05")

    # add one assignment so we can prove it wasn't mutated
    a = client.post(
        f"/api/v1/schedules/{sched_id}/assignments",
        json={
            "employee_id": None,
            "shift_template_id": tmpl_id,
            "date": "2099-01-05",
            "source": "manual",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert a.status_code == 201, a.text

    before = client.get(f"/api/v1/schedules/{sched_id}/assignments")
    assert before.status_code == 200
    before_items = before.json()["items"]

    r = client.post(
        f"/api/v1/schedules/{sched_id}/what-if",
        json={"label": "Try forecast", "demand_source": "forecast"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "whatif-1"},
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["what_if"] is True
    assert body["source_schedule"]["id"] == sched_id
    assert body["solver_run"]["params"]["what_if"] is True
    assert body["solver_run"]["params"]["what_if_label"] == "Try forecast"
    assert body["baseline"]["total_count"] == 1
    assert body["baseline"]["open_shift_count"] == 1

    after = client.get(f"/api/v1/schedules/{sched_id}/assignments")
    assert after.status_code == 200
    assert after.json()["items"] == before_items


def test_rbac_employee_denied_schedule_actions(client: TestClient) -> None:
    """AC-V06-S6.4: ESS/employee cannot run generate/re-solve/what-if."""
    _create_user("admin-s6d@example.com", "admin")
    _login(client, "admin-s6d@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf, "S4")
    sched_id = _mk_draft_schedule(client, csrf, site_id, "2026-07-06")

    _create_user("emp-s6@example.com", "ess")
    _login(client, "emp-s6@example.com")
    csrf_emp = _csrf(client)

    for path in ["generate", "re-solve", "what-if"]:
        r = client.post(
            f"/api/v1/schedules/{sched_id}/{path}",
            json={},
            headers={"X-CSRF-Token": csrf_emp, "Idempotency-Key": f"emp-{path}"},
        )
        _assert_problem(r, 403)
