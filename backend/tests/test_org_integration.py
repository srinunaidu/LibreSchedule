# SPDX-License-Identifier: Apache-2.0
"""B05 integration tests (live PostgreSQL)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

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
                    "TRUNCATE shift_pattern_slots, shift_patterns, shift_templates, "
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


def _create_user(email: str, role: str, *, active: bool = True, must_change: bool = False) -> int:
    with OrmSession(get_engine()) as db:
        from libreschedule.models import User

        user = User(
            email=email,
            display_name=email,
            password_hash=hash_password(PASSWORD),
            role_code=role,
            active=active,
            must_change_password=must_change,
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


def _mk_site(
    client: TestClient, csrf: str, code: str = "S1", tz: str = "America/New_York"
) -> dict[str, Any]:
    r = client.post(
        "/api/v1/org/sites",
        json={"code": code, "name": "Site " + code, "timezone": tz},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


@requires_live_db
def test_site_crud_and_validation(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)

    # invalid tz
    r = client.post(
        "/api/v1/org/sites",
        json={"code": "BAD", "name": "Bad", "timezone": "Mars/Phobos"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"

    site = _mk_site(client, csrf)
    r = client.get("/api/v1/org/sites")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["code"] == "S1"

    # update
    r = client.patch(
        f"/api/v1/org/sites/{site['id']}", json={"name": "Renamed"}, headers={"X-CSRF-Token": csrf}
    )
    assert r.status_code == 200
    assert r.json()["name"] == "Renamed"

    # archive/restore
    r = client.post(f"/api/v1/org/sites/{site['id']}/archive", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    assert r.json()["archived_at"] is not None
    r = client.post(f"/api/v1/org/sites/{site['id']}/restore", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    assert r.json()["archived_at"] is None


@requires_live_db
def test_team_site_scoped_unique_and_filter(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    s1 = _mk_site(client, csrf, "S1")
    s2 = _mk_site(client, csrf, "S2", tz="Europe/Berlin")

    r = client.post(
        "/api/v1/org/teams",
        json={"site_id": s1["id"], "code": "T1", "name": "Team 1"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201
    # same code different site ok
    r = client.post(
        "/api/v1/org/teams",
        json={"site_id": s2["id"], "code": "T1", "name": "Team 1b"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201
    # duplicate same site
    r = client.post(
        "/api/v1/org/teams",
        json={"site_id": s1["id"], "code": "T1", "name": "Dup"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409

    r = client.get(f"/api/v1/org/teams?site_id={s1['id']}")
    assert r.status_code == 200
    assert r.json()["total"] == 1


@requires_live_db
def test_shift_template_validation_and_site_mismatch(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    s1 = _mk_site(client, csrf, "S1")
    s2 = _mk_site(client, csrf, "S2", tz="Europe/Berlin")
    b1 = client.post(
        "/api/v1/org/shift-blocks",
        json={
            "site_id": s1["id"],
            "code": "AM",
            "name": "AM",
            "window_start": "06:00:00",
            "window_end": "14:00:00",
        },
        headers={"X-CSRF-Token": csrf},
    ).json()
    b2 = client.post(
        "/api/v1/org/shift-blocks",
        json={
            "site_id": s2["id"],
            "code": "AM2",
            "name": "AM2",
            "window_start": "06:00:00",
            "window_end": "14:00:00",
        },
        headers={"X-CSRF-Token": csrf},
    ).json()
    skill = client.post(
        "/api/v1/org/skills", json={"code": "RN", "name": "Nurse"}, headers={"X-CSRF-Token": csrf}
    ).json()

    # site mismatch block vs template
    r = client.post(
        "/api/v1/org/shift-templates",
        json={
            "site_id": s1["id"],
            "shift_block_id": b2["id"],
            "code": "X",
            "name": "X",
            "start_time": "06:00:00",
            "end_time": "14:00:00",
            "duration_minutes": 480,
            "break_minutes": 0,
            "crosses_midnight": False,
            "required_skill_id": skill["id"],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "site_mismatch"

    # bad duration
    r = client.post(
        "/api/v1/org/shift-templates",
        json={
            "site_id": s1["id"],
            "shift_block_id": b1["id"],
            "code": "BAD",
            "name": "Bad",
            "start_time": "06:00:00",
            "end_time": "14:00:00",
            "duration_minutes": 479,
            "break_minutes": 0,
            "crosses_midnight": False,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422

    # overnight ok
    r = client.post(
        "/api/v1/org/shift-templates",
        json={
            "site_id": s1["id"],
            "shift_block_id": b1["id"],
            "code": "NIGHT",
            "name": "Night",
            "start_time": "22:00:00",
            "end_time": "06:00:00",
            "duration_minutes": 450,
            "break_minutes": 30,
            "crosses_midnight": True,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text


@requires_live_db
def test_pattern_slots_atomic_replace_and_bounds(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    s1 = _mk_site(client, csrf, "S1")
    b1 = client.post(
        "/api/v1/org/shift-blocks",
        json={
            "site_id": s1["id"],
            "code": "AM",
            "name": "AM",
            "window_start": "06:00:00",
            "window_end": "14:00:00",
        },
        headers={"X-CSRF-Token": csrf},
    ).json()
    t1 = client.post(
        "/api/v1/org/shift-templates",
        json={
            "site_id": s1["id"],
            "shift_block_id": b1["id"],
            "code": "D1",
            "name": "Day",
            "start_time": "06:00:00",
            "end_time": "14:00:00",
            "duration_minutes": 480,
            "break_minutes": 0,
            "crosses_midnight": False,
        },
        headers={"X-CSRF-Token": csrf},
    ).json()
    p = client.post(
        "/api/v1/org/shift-patterns",
        json={
            "site_id": s1["id"],
            "team_id": None,
            "code": "P1",
            "name": "Pattern",
            "cycle_weeks": 2,
            "anchor_date": "2026-01-05",
        },
        headers={"X-CSRF-Token": csrf},
    ).json()

    # valid replace
    r = client.put(
        f"/api/v1/org/shift-patterns/{p['id']}/slots",
        json={
            "slots": [
                {"week_index": 0, "weekday": 1, "shift_template_id": t1["id"]},
                {"week_index": 1, "weekday": 7, "shift_template_id": None},
            ]
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    assert len(r.json()) == 2

    # out of range week_index -> 422 and previous slots remain
    r = client.put(
        f"/api/v1/org/shift-patterns/{p['id']}/slots",
        json={
            "slots": [
                {"week_index": 9, "weekday": 1, "shift_template_id": t1["id"]},
            ]
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422
    r = client.get(f"/api/v1/org/shift-patterns/{p['id']}/slots")
    assert len(r.json()) == 2


@requires_live_db
def test_rbac_and_audit(client: TestClient) -> None:
    # admin creates
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    site = _mk_site(client, csrf)
    # audit emitted
    with OrmSession(get_engine()) as db:
        rows = list(
            db.execute(
                text("select action, resource_type from audit_log where action='org.site.create'")
            ).all()
        )
        assert len(rows) == 1
        assert rows[0][1] == "site"

    # analyst can create/update but cannot archive
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    _create_user("analyst@example.com", "analyst")
    _login(client, "analyst@example.com")
    csrf2 = _csrf(client)
    r = client.post(
        "/api/v1/org/teams",
        json={"site_id": site["id"], "code": "T1", "name": "Team"},
        headers={"X-CSRF-Token": csrf2},
    )
    assert r.status_code == 201
    team_id = r.json()["id"]
    r = client.patch(
        f"/api/v1/org/teams/{team_id}", json={"name": "Team2"}, headers={"X-CSRF-Token": csrf2}
    )
    assert r.status_code == 200
    r = client.post(f"/api/v1/org/teams/{team_id}/archive", headers={"X-CSRF-Token": csrf2})
    assert r.status_code == 403

    # ESS denied
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf2})
    _create_user("ess@example.com", "ess")
    _login(client, "ess@example.com")
    r = client.get("/api/v1/org/sites")
    assert r.status_code == 403
