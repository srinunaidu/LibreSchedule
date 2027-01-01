# SPDX-License-Identifier: Apache-2.0
"""B21 profile self-service integration tests (live PostgreSQL)."""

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
                text("TRUNCATE audit_log, user_tokens, sessions, users RESTART IDENTITY CASCADE")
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
            display_name="Old Name",
            password_hash=hash_password(PASSWORD),
            role_code=role,
            active=True,
            must_change_password=False,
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


@requires_live_db
def test_profile_self_update_no_escalation(client: TestClient) -> None:
    _create_user("ess@example.com", "ess")
    _login(client, "ess@example.com")

    r = client.get("/api/v1/me/profile")
    assert r.status_code == 200
    assert r.json()["role_code"] == "ess"
    assert r.json()["email"] == "ess@example.com"

    csrf = _csrf(client)
    # attempt to escalate role/employee_id should not change them
    r2 = client.patch(
        "/api/v1/me/profile",
        json={
            "display_name": "New Name",
            "role_code": "admin",
            "employee_id": 999,
            "active": False,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r2.status_code == 200
    body = r2.json()
    assert body["display_name"] == "New Name"
    assert body["role_code"] == "ess"
    assert body["active"] is True

    # persisted
    r3 = client.get("/api/v1/me/profile")
    assert r3.json()["display_name"] == "New Name"
    assert r3.json()["role_code"] == "ess"
