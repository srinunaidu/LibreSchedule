# SPDX-License-Identifier: Apache-2.0
"""B21 notifications API integration tests (live PostgreSQL)."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models.notification import Notification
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
                    "TRUNCATE notifications, audit_log, user_tokens, sessions, users "
                    "RESTART IDENTITY CASCADE"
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
        return int(user.id)


def _login(client: TestClient, email: str) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text


def _csrf(client: TestClient) -> str:
    return str(client.get("/api/v1/auth/csrf").json()["csrf_token"])


def _mk_notification(user_id: int, *, kind: str = "test", title: str = "t") -> int:
    with OrmSession(get_engine()) as db:
        n = Notification(
            user_id=user_id,
            kind=kind,
            title=title,
            body="b",
            link="/me/time-off",
            payload={"k": 1},
        )
        db.add(n)
        db.commit()
        db.refresh(n)
        return int(n.id)


@requires_live_db
def test_notifications_owner_scoped_list_and_read(client: TestClient) -> None:
    u1 = _create_user("u1@example.com", "ess")
    u2 = _create_user("u2@example.com", "ess")
    n1 = _mk_notification(u1, kind="schedule_published")
    _mk_notification(u2, kind="schedule_published")

    _login(client, "u1@example.com")
    r = client.get("/api/v1/me/notifications")
    assert r.status_code == 200
    data = r.json()
    assert data["unread_count"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["id"] == n1
    assert data["items"][0]["kind"] == "schedule_published"

    # cross-user get is 404 (belongs to u2)
    client2 = TestClient(client.app)
    _login(client2, "u2@example.com")
    other = client2.get("/api/v1/me/notifications").json()["items"][0]["id"]
    r_cross = client.get(f"/api/v1/me/notifications/{other}")
    assert r_cross.status_code == 404

    # mark read (CSRF required)
    csrf = _csrf(client)
    r_read = client.post(f"/api/v1/me/notifications/{n1}/read", headers={"X-CSRF-Token": csrf})
    assert r_read.status_code == 200
    assert r_read.json()["read_at"] is not None

    r_after = client.get("/api/v1/me/notifications")
    assert r_after.json()["unread_count"] == 0

    # cross-user mark read is 404
    r_cross_read = client.post(
        f"/api/v1/me/notifications/{other}/read",
        headers={"X-CSRF-Token": csrf},
    )
    assert r_cross_read.status_code == 404


@requires_live_db
def test_notifications_read_all_and_unread_filter(client: TestClient) -> None:
    u1 = _create_user("u1@example.com", "ess")
    _mk_notification(u1, title="a")
    _mk_notification(u1, title="b")
    _mk_notification(u1, title="c")

    _login(client, "u1@example.com")
    r = client.get("/api/v1/me/notifications?unread_only=true")
    assert r.status_code == 200
    assert len(r.json()["items"]) == 3

    csrf = _csrf(client)
    r_all = client.post("/api/v1/me/notifications/read-all", headers={"X-CSRF-Token": csrf})
    assert r_all.status_code == 200
    assert r_all.json()["updated"] == 3

    r2 = client.get("/api/v1/me/notifications?unread_only=true")
    assert r2.json()["items"] == []
    assert r2.json()["unread_count"] == 0

    # idempotent
    r_all2 = client.post("/api/v1/me/notifications/read-all", headers={"X-CSRF-Token": csrf})
    assert r_all2.status_code == 200
    assert r_all2.json()["updated"] == 0


@requires_live_db
def test_notifications_csrf_required(client: TestClient) -> None:
    u1 = _create_user("u1@example.com", "ess")
    n1 = _mk_notification(u1)
    _login(client, "u1@example.com")
    r = client.post(f"/api/v1/me/notifications/{n1}/read")
    assert r.status_code in (401, 403)
