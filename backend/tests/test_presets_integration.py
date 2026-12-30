# SPDX-License-Identifier: Apache-2.0
"""B10 integration tests: presets apply cleanly and idempotently."""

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
@pytest.mark.parametrize("code", ["office-mon-fri", "24x7-shift-ops", "retail-7day"])
def test_preset_applies_cleanly_and_is_idempotent(client: TestClient, code: str) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")

    preset = client.get(f"/api/v1/setup/presets/{code}")
    assert preset.status_code == 200
    doc = preset.json()

    # dry-run valid
    r = client.post("/api/v1/config/validate", json=doc, headers={"X-CSRF-Token": _csrf(client)})
    assert r.status_code == 200, r.text
    assert r.json()["errors"] == []

    # apply
    r = client.post(
        "/api/v1/setup/apply",
        json=doc,
        headers={"X-CSRF-Token": _csrf(client), "Idempotency-Key": f"preset-{code}-1"},
    )
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["errors"] == []
    assert b["created"] > 0

    # re-apply idempotent
    r2 = client.post(
        "/api/v1/setup/apply",
        json=doc,
        headers={"X-CSRF-Token": _csrf(client), "Idempotency-Key": f"preset-{code}-2"},
    )
    assert r2.status_code == 200, r2.text
    b2 = r2.json()
    assert b2["created"] == 0
    assert b2["updated"] == 0
    assert b2["errors"] == []
