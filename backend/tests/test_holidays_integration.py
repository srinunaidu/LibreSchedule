# SPDX-License-Identifier: Apache-2.0
"""B07 integration tests: holidays CRUD/RBAC/audit/CSRF."""

from __future__ import annotations

import os
from collections.abc import Iterator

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
                    "TRUNCATE holidays, settings, "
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


def _create_user(email: str, role: str) -> int:
    with OrmSession(get_engine()) as db:
        from libreschedule.models import User

        user = User(
            email=email,
            display_name=email,
            password_hash=hash_password(PASSWORD),
            role_code=role,
            active=True,
            must_change_password=False,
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


def _mk_site(client: TestClient, csrf: str, code: str = "S1") -> int:
    r = client.post(
        "/api/v1/org/sites",
        json={"code": code, "name": "Site " + code, "timezone": "UTC"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


@requires_live_db
def test_holiday_crud_pagination_filters_audit_and_csrf(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf)

    # CSRF required
    r = client.post(
        "/api/v1/holidays",
        json={"site_id": site_id, "date": "2026-01-01", "name": "NY"},
    )
    assert r.status_code == 403
    assert r.json()["code"] == "csrf_failure"

    # create
    r = client.post(
        "/api/v1/holidays",
        json={"site_id": site_id, "date": "2026-12-25", "name": "Christmas"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    hid = r.json()["id"]

    # list + filter
    r = client.get(f"/api/v1/holidays?site_id={site_id}&date_from=2026-12-01&date_to=2026-12-31")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["name"] == "Christmas"

    # get
    r = client.get(f"/api/v1/holidays/{hid}")
    assert r.status_code == 200

    # update
    r = client.patch(
        f"/api/v1/holidays/{hid}",
        json={"name": "Xmas"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200
    assert r.json()["name"] == "Xmas"

    # delete
    r = client.delete(f"/api/v1/holidays/{hid}", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 204

    # missing delete -> 404
    r = client.delete(f"/api/v1/holidays/{hid}", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 404

    # audit rows
    with OrmSession(get_engine()) as db:
        rows = list(
            db.execute(
                text(
                    "SELECT action, resource_type, resource_id "
                    "FROM audit_log WHERE action LIKE 'org.holiday.%' ORDER BY id"
                )
            ).mappings()
        )
    actions = [r["action"] for r in rows]
    assert actions == ["org.holiday.create", "org.holiday.update", "org.holiday.delete"]
    assert all(r["resource_type"] == "holiday" for r in rows)


@requires_live_db
def test_holiday_rbac_analyst_read_only(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    _create_user("ess@example.com", "ess")

    _login(client, "admin@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf)
    r = client.post(
        "/api/v1/holidays",
        json={"site_id": site_id, "date": "2026-12-25", "name": "Christmas"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201
    # analyst can read
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "analyst@example.com")
    r = client.get("/api/v1/holidays")
    assert r.status_code == 200
    # analyst cannot mutate
    r = client.post(
        "/api/v1/holidays",
        json={"site_id": site_id, "date": "2026-01-01", "name": "NY"},
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert r.status_code == 403

    # ess denied
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "ess@example.com")
    r = client.get("/api/v1/holidays")
    assert r.status_code == 403
