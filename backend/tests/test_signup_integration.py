# SPDX-License-Identifier: Apache-2.0
"""B03a signup + admin approval integration tests (live PostgreSQL)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.api.v1 import signup as signup_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models import AuditLog, SignupRequest, User
from sqlalchemy import select, text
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
                text(
                    "TRUNCATE audit_log, user_tokens, sessions, signup_requests, users "
                    "RESTART IDENTITY CASCADE"
                )
            )
    yield


@pytest.fixture(autouse=True)
def _reset_rate_limiters() -> Iterator[None]:
    auth_module._ip_limiter = None
    auth_module._account_limiter = None
    signup_module._signup_ip_minute = None
    signup_module._signup_ip_hour = None
    yield
    auth_module._ip_limiter = None
    auth_module._account_limiter = None
    signup_module._signup_ip_minute = None
    signup_module._signup_ip_hour = None


def _create_user(email: str, role: str = "admin", *, password: str = PASSWORD) -> int:
    with OrmSession(get_engine()) as db:
        user = User(
            email=email,
            display_name=email,
            password_hash=hash_password(password),
            role_code=role,
            active=True,
            must_change_password=False,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user.id


def _login(client: TestClient, email: str, password: str = PASSWORD) -> Any:
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _csrf(client: TestClient) -> str:
    return str(client.get("/api/v1/auth/csrf").json()["csrf_token"])


def _public_csrf(client: TestClient) -> str:
    # No session: endpoint returns token and sets ls_csrf cookie.
    resp = client.get("/api/v1/auth/csrf")
    assert resp.status_code == 200
    return str(resp.json()["csrf_token"])


def _signup_payload(email: str = "new@example.com") -> dict[str, str]:
    return {"email": email, "display_name": "New Person", "password": PASSWORD}


@requires_live_db
def test_signup_creates_pending_and_is_enumeration_safe(client: TestClient) -> None:
    csrf = _public_csrf(client)
    r1 = client.post(
        "/api/v1/auth/signup",
        json=_signup_payload("new@example.com"),
        headers={"X-CSRF-Token": csrf},
    )
    assert r1.status_code == 202
    body1 = r1.json()
    assert body1["status"] == "received"
    assert isinstance(body1["request_id"], int)

    # Duplicate pending: same 202 shape, no leak.
    r2 = client.post(
        "/api/v1/auth/signup",
        json=_signup_payload("new@example.com"),
        headers={"X-CSRF-Token": csrf},
    )
    assert r2.status_code == 202
    body2 = r2.json()
    assert body2["status"] == "received"
    assert body2["request_id"] == body1["request_id"]

    # Existing user email: same 202 shape.
    _create_user("taken@example.com", "ess")
    r3 = client.post(
        "/api/v1/auth/signup",
        json=_signup_payload("taken@example.com"),
        headers={"X-CSRF-Token": csrf},
    )
    assert r3.status_code == 202
    assert r3.json()["status"] == "received"
    assert isinstance(r3.json()["request_id"], int)

    # No password hash in any response.
    for r in (r1, r2, r3):
        assert "password_hash" not in r.text

    with OrmSession(get_engine()) as db:
        rows = list(db.scalars(select(SignupRequest)).all())
        assert len(rows) == 2  # one for new@example.com, one for taken@example.com
        assert all(r.password_hash.startswith("$argon2") for r in rows)


@requires_live_db
def test_signup_requires_csrf_and_rate_limits(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Missing CSRF.
    r = client.post("/api/v1/auth/signup", json=_signup_payload("a@example.com"))
    assert r.status_code == 403
    assert r.json()["code"] == "csrf_failure"

    # Rate limit (5/min).
    csrf = _public_csrf(client)
    for i in range(5):
        ok = client.post(
            "/api/v1/auth/signup",
            json=_signup_payload(f"u{i}@example.com"),
            headers={"X-CSRF-Token": csrf},
        )
        assert ok.status_code == 202
    limited = client.post(
        "/api/v1/auth/signup",
        json=_signup_payload("u99@example.com"),
        headers={"X-CSRF-Token": csrf},
    )
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


@requires_live_db
def test_approve_creates_user_audits_and_is_single_use(client: TestClient) -> None:
    csrf_public = _public_csrf(client)
    signup = client.post(
        "/api/v1/auth/signup",
        json=_signup_payload("approve@example.com"),
        headers={"X-CSRF-Token": csrf_public},
    )
    assert signup.status_code == 202
    request_id = signup.json()["request_id"]

    _create_user("admin@example.com", "admin")
    login = _login(client, "admin@example.com")
    assert login.status_code == 200
    csrf = _csrf(client)

    approve = client.post(
        f"/api/v1/admin/signup-requests/{request_id}/approve",
        json={"role_code": "ess"},
        headers={"X-CSRF-Token": csrf},
    )
    assert approve.status_code == 200
    body = approve.json()
    assert body["status"] == "approved"
    assert body["resolved_user_id"] is not None

    # User can log in with original password.
    # Use a fresh client to avoid session confusion.
    with TestClient(client.app) as c2:
        login2 = _login(c2, "approve@example.com", PASSWORD)
        assert login2.status_code == 200
        assert login2.json()["user"]["email"] == "approve@example.com"
        assert login2.json()["user"]["role_code"] == "ess"

    # Single-use.
    again = client.post(
        f"/api/v1/admin/signup-requests/{request_id}/approve",
        json={"role_code": "ess"},
        headers={"X-CSRF-Token": csrf},
    )
    assert again.status_code == 409

    with OrmSession(get_engine()) as db:
        actions = list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)).all())
        assert "signup_request.submitted" in actions
        assert "signup_request.approved" in actions
        assert "user.create" in actions
        # No password hash in audit payloads
        rows = list(db.scalars(select(AuditLog)).all())
        for row in rows:
            blob = str(row.before) + str(row.after)
            assert "password_hash" not in blob


@requires_live_db
def test_reject_is_single_use_and_allows_rerequest(client: TestClient) -> None:
    csrf_public = _public_csrf(client)
    signup = client.post(
        "/api/v1/auth/signup",
        json=_signup_payload("rej@example.com"),
        headers={"X-CSRF-Token": csrf_public},
    )
    request_id = signup.json()["request_id"]

    _create_user("admin2@example.com", "admin")
    assert _login(client, "admin2@example.com").status_code == 200
    csrf = _csrf(client)

    reject = client.post(
        f"/api/v1/admin/signup-requests/{request_id}/reject",
        json={"review_reason": "Not eligible"},
        headers={"X-CSRF-Token": csrf},
    )
    assert reject.status_code == 200
    assert reject.json()["status"] == "rejected"

    # Single-use.
    again = client.post(
        f"/api/v1/admin/signup-requests/{request_id}/reject",
        json={"review_reason": "again"},
        headers={"X-CSRF-Token": csrf},
    )
    assert again.status_code == 409

    # Re-request after rejection allowed.
    with TestClient(client.app) as c2:
        csrf2 = _public_csrf(c2)
        again_signup = c2.post(
            "/api/v1/auth/signup",
            json=_signup_payload("rej@example.com"),
            headers={"X-CSRF-Token": csrf2},
        )
        assert again_signup.status_code == 202
        assert again_signup.json()["request_id"] != request_id


@requires_live_db
def test_pending_cannot_login(client: TestClient) -> None:
    csrf_public = _public_csrf(client)
    r = client.post(
        "/api/v1/auth/signup",
        json=_signup_payload("pending@example.com"),
        headers={"X-CSRF-Token": csrf_public},
    )
    assert r.status_code == 202

    with TestClient(client.app) as c2:
        login = _login(c2, "pending@example.com", PASSWORD)
        assert login.status_code == 401
        assert login.json()["code"] == "invalid_credentials"


@requires_live_db
def test_smtp_send_on_approve_and_failure_does_not_block(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from libreschedule.config import get_settings

    # Enable SMTP but make send fail.
    monkeypatch.setenv("SMTP_ENABLED", "true")
    monkeypatch.setenv("SMTP_HOST", "localhost")
    monkeypatch.setenv("SMTP_PORT", "2525")
    monkeypatch.setenv("SMTP_FROM", "noreply@example.test")
    get_settings.cache_clear()

    sent: list[dict[str, str]] = []

    def fake_send(msg: object) -> object:
        from email.message import EmailMessage

        from libreschedule.core.mailer import MailResult

        assert isinstance(msg, EmailMessage)
        sent.append({"to": str(msg["To"]), "subject": str(msg["Subject"])})
        return MailResult(ok=False, detail="SMTPConnectionError")

    monkeypatch.setattr("libreschedule.core.mailer._send", fake_send)

    csrf_public = _public_csrf(client)
    signup = client.post(
        "/api/v1/auth/signup",
        json=_signup_payload("mail@example.com"),
        headers={"X-CSRF-Token": csrf_public},
    )
    assert signup.status_code == 202
    request_id = signup.json()["request_id"]
    # Signup sends a best-effort confirmation and still succeeds if mail fails.
    assert len(sent) == 1
    assert sent[0]["to"] == "mail@example.com"
    assert "received" in sent[0]["subject"].lower()

    # Duplicate pending request returns the same 202 and does not resend.
    duplicate = client.post(
        "/api/v1/auth/signup",
        json=_signup_payload("mail@example.com"),
        headers={"X-CSRF-Token": csrf_public},
    )
    assert duplicate.status_code == 202
    assert duplicate.json()["request_id"] == request_id
    assert len(sent) == 1

    _create_user("admin3@example.com", "admin")
    assert _login(client, "admin3@example.com").status_code == 200
    csrf = _csrf(client)

    approve = client.post(
        f"/api/v1/admin/signup-requests/{request_id}/approve",
        json={"role_code": "ess"},
        headers={"X-CSRF-Token": csrf},
    )
    # Approval succeeds despite mail failure.
    assert approve.status_code == 200
    assert approve.json()["status"] == "approved"
    assert len(sent) == 2
    assert sent[1]["to"] == "mail@example.com"
    assert "approved" in sent[1]["subject"].lower()

    # User was created.
    with TestClient(client.app) as c2:
        login = _login(c2, "mail@example.com", PASSWORD)
        assert login.status_code == 200

    with OrmSession(get_engine()) as db:
        actions = list(
            db.scalars(
                select(AuditLog.action).where(
                    AuditLog.action.in_(
                        ["signup_request.confirmation_email", "signup_request.approval_email"]
                    )
                )
            ).all()
        )
        assert sorted(actions) == [
            "signup_request.approval_email",
            "signup_request.confirmation_email",
        ]

    get_settings.cache_clear()
