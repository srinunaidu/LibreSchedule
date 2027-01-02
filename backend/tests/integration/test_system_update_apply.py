# SPDX-License-Identifier: Apache-2.0
"""OPS-1 portal-triggered update integration tests (live PostgreSQL)."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.services import system_ops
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
                    "TRUNCATE jobs, audit_log, user_tokens, sessions, users RESTART IDENTITY CASCADE"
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
        return int(user.id)


def _login(client: TestClient, email: str) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text


@requires_live_db
def test_update_apply_requires_admin_csrf_and_audits(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = _create_user("admin@example.com", "admin")
    analyst = _create_user("analyst@example.com", "analyst")
    ess = _create_user("ess@example.com", "ess")
    _ = admin

    # disabled by default -> 409
    _login(client, "admin@example.com")
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    r = client.post("/api/v1/system/update/apply", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 409
    assert "disabled" in r.json()["detail"].lower()

    # enable and mock updater call (no real HTTP/token leak)
    monkeypatch.setattr(system_ops.get_settings(), "update_apply_enabled", True)
    monkeypatch.setattr(system_ops.get_settings(), "updater_url", "http://127.0.0.1:9123")
    monkeypatch.setattr(system_ops.get_settings(), "updater_token", "secret-token")
    calls: list[tuple[str, str]] = []

    def fake_call(method: str, path: str, *, timeout: float | None = None) -> dict:
        calls.append((method, path))
        return {"status": "running", "run_id": "r1"}

    monkeypatch.setattr(system_ops, "_call_updater", fake_call)

    # Analyst/ESS forbidden
    _login(client, "analyst@example.com")
    csrf_a = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    r = client.post("/api/v1/system/update/apply", headers={"X-CSRF-Token": csrf_a})
    assert r.status_code == 403

    _login(client, "ess@example.com")
    csrf_e = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    r = client.post("/api/v1/system/update/apply", headers={"X-CSRF-Token": csrf_e})
    assert r.status_code == 403

    # Admin CSRF required
    _login(client, "admin@example.com")
    r = client.post("/api/v1/system/update/apply")
    assert r.status_code in (403, 401)

    # Admin can trigger -> 202 job
    csrf2 = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    r = client.post("/api/v1/system/update/apply", headers={"X-CSRF-Token": csrf2})
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["kind"] == "system_update"
    assert body["status"] in {"queued", "running", "succeeded", "failed"}
    assert "secret-token" not in str(body).lower()

    # latest endpoint
    r2 = client.get("/api/v1/system/update/apply/latest")
    assert r2.status_code == 200
    latest = r2.json()
    assert latest["id"] == body["id"]
    assert "secret-token" not in str(latest).lower()

    # audit recorded (requested)
    with OrmSession(get_engine()) as db:
        rows = db.execute(
            text("SELECT action, after FROM audit_log WHERE action = 'system_update.requested' ORDER BY id")
        ).all()
        assert len(rows) >= 1
        assert "secret-token" not in str(rows[0][1]).lower()

    # second trigger while active -> 409
    csrf3 = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    r3 = client.post("/api/v1/system/update/apply", headers={"X-CSRF-Token": csrf3})
    assert r3.status_code == 409


@requires_live_db
def test_release_notes_endpoint_redacts_and_returns_shape(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _create_user("admin2@example.com", "admin")
    _login(client, "admin2@example.com")

    monkeypatch.setattr(
        system_ops,
        "get_release_notes",
        lambda repo=None: {
            "repo": "srinunaidu/LibreSchedule",
            "tag": "v1.2.3",
            "name": "Release",
            "body": "Notes here",
            "html_url": "https://github.com/srinunaidu/LibreSchedule/releases/tag/v1.2.3",
            "published_at": "2026-12-30T00:00:00Z",
            "status": "ok",
            "error": None,
        },
    )
    r = client.get("/api/v1/system/update/release-notes")
    assert r.status_code == 200
    body = r.json()
    assert body["tag"] == "v1.2.3"
    assert body["body"] == "Notes here"
    assert "token" not in str(body).lower()
