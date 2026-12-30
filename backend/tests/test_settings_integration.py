# SPDX-License-Identifier: Apache-2.0
"""B07 integration tests: settings list/get/put/defaults/audit/CSRF/RBAC."""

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


@requires_live_db
def test_settings_list_get_put_defaults_audit_and_csrf(client: TestClient) -> None:
    admin_id = _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")

    # list returns defaults
    r = client.get("/api/v1/settings")
    assert r.status_code == 200
    body = r.json()
    keys = [i["key"] for i in body["items"]]
    assert "workweek" in keys
    assert "org" in keys
    workweek = next(i for i in body["items"] if i["key"] == "workweek")
    assert workweek["is_default"] is True
    assert workweek["value"]["week_start"] == "mon"

    # get default
    r = client.get("/api/v1/settings/workweek")
    assert r.status_code == 200
    assert r.json()["is_default"] is True

    # unknown key -> 404
    r = client.get("/api/v1/settings/nope")
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"

    # CSRF required on PUT
    r = client.put(
        "/api/v1/settings/workweek",
        json={"value": {"week_start": "mon", "workdays": [1, 2, 3]}},
    )
    assert r.status_code == 403
    assert r.json()["code"] == "csrf_failure"

    csrf = _csrf(client)
    # invalid value
    r = client.put(
        "/api/v1/settings/workweek",
        json={"value": {"week_start": "mon", "workdays": [1, 1]}},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"

    # put (upsert)
    r = client.put(
        "/api/v1/settings/workweek",
        json={"value": {"week_start": "mon", "workdays": [1, 2, 3, 4]}},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["is_default"] is False
    assert got["updated_by"] == admin_id
    assert got["value"]["workdays"] == [1, 2, 3, 4]

    # get after put
    r = client.get("/api/v1/settings/workweek")
    assert r.status_code == 200
    assert r.json()["value"]["workdays"] == [1, 2, 3, 4]

    # audit
    with OrmSession(get_engine()) as db:
        rows = list(
            db.execute(
                text(
                    "SELECT action, resource_type, resource_id, before, after, actor_user_id "
                    "FROM audit_log WHERE action='settings.update' ORDER BY id"
                )
            ).mappings()
        )
    assert len(rows) == 1
    row = rows[0]
    assert row["resource_type"] == "setting"
    assert row["resource_id"] is None
    assert row["actor_user_id"] == admin_id
    assert row["before"]["key"] == "workweek"
    assert row["after"]["key"] == "workweek"
    assert row["after"]["value"]["workdays"] == [1, 2, 3, 4]


@requires_live_db
def test_settings_rbac_analyst_read_ess_denied(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    _create_user("ess@example.com", "ess")

    _login(client, "analyst@example.com")
    r = client.get("/api/v1/settings")
    assert r.status_code == 200
    r = client.put(
        "/api/v1/settings/workweek",
        json={"value": {"week_start": "mon", "workdays": [1, 2, 3, 4, 5]}},
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert r.status_code == 403

    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "ess@example.com")
    r = client.get("/api/v1/settings")
    assert r.status_code == 403
