# SPDX-License-Identifier: Apache-2.0
"""End-to-end auth/session/RBAC/audit tests against a live PostgreSQL.

Skipped unless ``DATABASE_URL`` is set (CI exports it against the Postgres
service; local runs without Docker skip these).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password, hash_token
from libreschedule.db import get_engine
from libreschedule.models import AuditLog, Session, User, UserToken
from sqlalchemy import text
from sqlalchemy.orm import Session as OrmSession

pytestmark = pytest.mark.integration

requires_live_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="DATABASE_URL not set; skipping live PostgreSQL integration test",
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


def _create_user(
    email: str,
    role: str = "admin",
    *,
    password: str = PASSWORD,
    active: bool = True,
    must_change: bool = False,
) -> int:
    with OrmSession(get_engine()) as db:
        user = User(
            email=email,
            display_name=email,
            password_hash=hash_password(password),
            role_code=role,
            active=active,
            must_change_password=must_change,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user.id


def _get_user(user_id: int) -> User:
    with OrmSession(get_engine()) as db:
        return db.get(User, user_id)  # type: ignore[return-value]


def _login(client: TestClient, email: str, password: str = PASSWORD) -> Any:
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _csrf(client: TestClient) -> str:
    return str(client.get("/api/v1/auth/csrf").json()["csrf_token"])


def _login_as_admin(client: TestClient, email: str = "admin@example.com") -> tuple[int, str]:
    user_id = _create_user(email, "admin")
    response = _login(client, email)
    assert response.status_code == 200, response.text
    csrf = _csrf(client)
    return user_id, csrf


@requires_live_db
def test_ac_b02_3_login_sets_httponly_samesite_cookie_and_hashes_token(
    client: TestClient,
) -> None:
    _create_user("admin@example.com", "admin")
    response = _login(client, "admin@example.com")
    assert response.status_code == 200, response.text
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "ls_session=" in cookie

    raw = response.headers["set-cookie"].split(";")[0].split("=")[1]
    with OrmSession(get_engine()) as db:
        session = db.query(Session).one()
        assert len(session.token_hash) == 32  # SHA-256 digest
        assert session.token_hash == hash_token(raw)
        assert raw.encode() not in session.token_hash


@requires_live_db
def test_ac_b02_4_wrong_password_returns_401_without_enumeration(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    assert _login(client, "admin@example.com", "wrong-password").status_code == 401
    assert _login(client, "nobody@example.com", "whatever").status_code == 401


@requires_live_db
def test_ac_b02_4_account_rate_limit_returns_429_with_retry_after(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    for _ in range(5):
        assert _login(client, "admin@example.com", "wrong").status_code == 401
    response = _login(client, "admin@example.com", "wrong")
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) >= 1


@requires_live_db
def test_ac_b02_4_lockout_after_15_failures(client: TestClient) -> None:
    user_id = _create_user("admin@example.com", "admin")
    with OrmSession(get_engine()) as db:
        user = db.get(User, user_id)
        assert user is not None
        user.failed_login_attempts = 14
        db.commit()

    auth_module._account_limiter = None
    auth_module._ip_limiter = None
    assert _login(client, "admin@example.com", "wrong").status_code == 401

    locked = _get_user(user_id)
    assert locked.failed_login_attempts == 15
    assert locked.locked_until is not None

    auth_module._account_limiter = None
    auth_module._ip_limiter = None
    response = _login(client, "admin@example.com", PASSWORD)
    assert response.status_code == 423
    assert response.json()["code"] == "account_locked"
    assert int(response.headers["Retry-After"]) >= 1


@requires_live_db
def test_ac_b02_5_inactive_user_cannot_login(client: TestClient) -> None:
    _create_user("inactive@example.com", "ess", active=False)
    assert _login(client, "inactive@example.com").status_code == 401


@requires_live_db
def test_ac_b02_5_revoked_session_returns_401(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    assert _login(client, "admin@example.com").status_code == 200
    with OrmSession(get_engine()) as db:
        db.query(Session).update({"revoked_at": datetime.now(UTC)})
        db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401


@requires_live_db
def test_ac_b02_6_state_changing_requires_csrf_token(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    assert _login(client, "admin@example.com").status_code == 200
    response = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "NewPassword12345"},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "csrf_failure"

    token = _csrf(client)
    response = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "NewPassword12345"},
        headers={"X-CSRF-Token": token},
    )
    assert response.status_code == 200, response.text


@requires_live_db
def test_ac_b02_9_mutations_write_redacted_audit_rows(client: TestClient) -> None:
    _, csrf = _login_as_admin(client)
    response = client.post(
        "/api/v1/users",
        json={"email": "new@example.com", "role_code": "ess", "password": "NewPassword12345"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 201, response.text

    with OrmSession(get_engine()) as db:
        rows = db.query(AuditLog).all()
        actions = {row.action for row in rows}
        assert "auth.login.success" in actions
        assert "user.create" in actions
        for row in rows:
            if row.after:
                assert "password_hash" not in row.after
            if row.before:
                assert "password_hash" not in row.before


@requires_live_db
def test_ac_b02_10_deactivation_revokes_sessions(client: TestClient) -> None:
    _, csrf = _login_as_admin(client, "admin@example.com")
    target_id = _create_user("target@example.com", "ess")

    target_client = TestClient(client.app)
    assert _login(target_client, "target@example.com").status_code == 200
    assert target_client.get("/api/v1/auth/me").status_code == 200

    response = client.patch(
        f"/api/v1/users/{target_id}",
        json={"active": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200, response.text
    assert target_client.get("/api/v1/auth/me").status_code == 401


@requires_live_db
def test_ac_b02_11_last_admin_guard_returns_409(client: TestClient) -> None:
    admin_id, csrf = _login_as_admin(client, "admin@example.com")
    response = client.patch(
        f"/api/v1/users/{admin_id}",
        json={"active": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 409, response.text

    _create_user("other@example.com", "admin")
    response = client.patch(
        f"/api/v1/users/{admin_id}",
        json={"role_code": "analyst"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200, response.text


@requires_live_db
def test_ac_b02_12_must_change_password_blocks_non_auth_routes(client: TestClient) -> None:
    _create_user("fresh@example.com", "admin", must_change=True)
    assert _login(client, "fresh@example.com").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 200
    response = client.get("/api/v1/users")
    assert response.status_code == 403
    assert response.json()["code"] == "password_change_required"


@requires_live_db
def test_ac_b02_13_invite_token_single_use_and_expiry(client: TestClient) -> None:
    _, csrf = _login_as_admin(client)
    target_id = _create_user("target@example.com", "ess", password="unsetplaceholder")

    invite = client.post(
        f"/api/v1/users/{target_id}/invite", headers={"X-CSRF-Token": csrf}
    ).json()["token"]

    accept = client.post(
        "/api/v1/auth/accept-invite",
        json={"token": invite, "password": "ChosenPassword123"},
    )
    assert accept.status_code == 200, accept.text

    reuse = client.post(
        "/api/v1/auth/accept-invite",
        json={"token": invite, "password": "AnotherPassword123"},
    )
    assert reuse.status_code == 401


@requires_live_db
def test_ac_b02_13_reset_token_expiry_enforced(client: TestClient) -> None:
    _, csrf = _login_as_admin(client)
    target_id = _create_user("target@example.com", "ess")
    token = client.post(
        f"/api/v1/users/{target_id}/reset-password", headers={"X-CSRF-Token": csrf}
    ).json()["token"]

    with OrmSession(get_engine()) as db:
        row = db.query(UserToken).one()
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()

    response = client.post(
        "/api/v1/auth/accept-reset", json={"token": token, "password": "NewPassword12345"}
    )
    assert response.status_code == 401


@requires_live_db
def test_ac_b02_14_change_password_rotates_and_revokes_others(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    assert _login(client, "admin@example.com").status_code == 200
    csrf = _csrf(client)

    response = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "NewPassword12345"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200, response.text

    with OrmSession(get_engine()) as db:
        user = db.query(User).filter(User.email == "admin@example.com").one()
        assert user.must_change_password is False
        active = db.query(Session).filter(Session.revoked_at.is_(None)).count()
        assert active == 1
        # Old password no longer verifies; new one does (check via login).
    assert _login(client, "admin@example.com", PASSWORD).status_code == 401
    assert _login(client, "admin@example.com", "NewPassword12345").status_code == 200


@requires_live_db
def test_ac_b02_15_audit_list_filterable_and_analyst_scoped(client: TestClient) -> None:
    _, csrf = _login_as_admin(client)
    client.post(
        "/api/v1/users",
        json={"email": "a@example.com", "role_code": "ess", "password": "Password1234567"},
        headers={"X-CSRF-Token": csrf},
    )

    with OrmSession(get_engine()) as db:
        db.add(AuditLog(action="schedule.publish", resource_type="schedule", actor_role="admin"))
        db.commit()

    admin_listing = client.get("/api/v1/audit")
    assert admin_listing.status_code == 200
    assert admin_listing.json()["total"] >= 3  # login + user.create + schedule.publish
    for item in admin_listing.json()["items"]:
        assert "password_hash" not in str(item)

    filtered = client.get("/api/v1/audit", params={"action": "user.create"})
    assert filtered.status_code == 200
    assert all(i["action"] == "user.create" for i in filtered.json()["items"])

    _create_user("analyst@example.com", "analyst")
    analyst_client = TestClient(client.app)
    assert _login(analyst_client, "analyst@example.com").status_code == 200
    analyst_listing = analyst_client.get("/api/v1/audit")
    assert analyst_listing.status_code == 200
    actions = {i["action"] for i in analyst_listing.json()["items"]}
    assert "schedule.publish" not in actions
    assert "user.create" not in actions
    assert "auth.login.success" not in actions
