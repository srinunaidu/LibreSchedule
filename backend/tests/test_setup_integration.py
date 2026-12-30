# SPDX-License-Identifier: Apache-2.0
"""B10 integration tests: setup status/complete, config export/apply, presets, RBAC."""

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
def test_setup_status_complete_and_rbac(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    _create_user("ess@example.com", "ess")

    _login(client, "admin@example.com")
    r = client.get("/api/v1/setup/status")
    assert r.status_code == 200
    assert r.json() == {"configured": False, "setup_completed": False, "has_sites": False}

    # complete
    r = client.post("/api/v1/setup/complete", headers={"X-CSRF-Token": _csrf(client)})
    assert r.status_code == 200
    assert r.json()["setup_completed"] is True

    r = client.get("/api/v1/setup/status")
    assert r.json()["configured"] is True
    assert r.json()["setup_completed"] is True

    # audit
    with OrmSession(get_engine()) as db:
        n = int(
            db.execute(
                text("SELECT count(*) FROM audit_log WHERE action='setup.complete'")
            ).scalar_one()
        )
    assert n == 1

    # RBAC
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "analyst@example.com")
    assert client.get("/api/v1/setup/status").status_code == 403
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "ess@example.com")
    assert client.get("/api/v1/setup/status").status_code == 403


@requires_live_db
def test_config_export_apply_roundtrip_idempotent_and_no_secrets(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")

    # seed via preset apply
    preset = client.get("/api/v1/setup/presets/office-mon-fri")
    assert preset.status_code == 200
    doc = preset.json()

    r = client.post(
        "/api/v1/setup/apply",
        json=doc,
        headers={"X-CSRF-Token": _csrf(client), "Idempotency-Key": "setup-apply-1"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["errors"] == []
    assert body["created"] > 0
    assert body["dry_run"] is False

    # export
    r = client.get("/api/v1/config/export")
    assert r.status_code == 200, r.text
    exported = r.json()
    assert exported["version"] == "libreschedule-config.v1"
    # no secrets/PII keys
    dumped = str(exported)
    for secret in (
        "password_hash",
        "token_hash",
        "csrf_token_hash",
        "SESSION_SECRET",
        "ENCRYPTION_KEY",
    ):
        assert secret not in dumped

    # second apply of same export is no-op
    r2 = client.post(
        "/api/v1/setup/apply",
        json=exported,
        headers={"X-CSRF-Token": _csrf(client), "Idempotency-Key": "setup-apply-2"},
    )
    assert r2.status_code == 200, r2.text
    b2 = r2.json()
    assert b2["created"] == 0
    assert b2["updated"] == 0
    assert b2["errors"] == []

    # row counts unchanged after third apply
    with OrmSession(get_engine()) as db:
        counts1 = {
            "sites": int(db.execute(text("SELECT count(*) FROM sites")).scalar_one()),
            "teams": int(db.execute(text("SELECT count(*) FROM teams")).scalar_one()),
            "job_roles": int(db.execute(text("SELECT count(*) FROM job_roles")).scalar_one()),
            "shift_blocks": int(db.execute(text("SELECT count(*) FROM shift_blocks")).scalar_one()),
            "shift_templates": int(
                db.execute(text("SELECT count(*) FROM shift_templates")).scalar_one()
            ),
            "shift_patterns": int(
                db.execute(text("SELECT count(*) FROM shift_patterns")).scalar_one()
            ),
        }
    r3 = client.post(
        "/api/v1/config/apply",
        json=exported,
        headers={"X-CSRF-Token": _csrf(client), "Idempotency-Key": "test-config-apply-1"},
    )
    assert r3.status_code == 200
    with OrmSession(get_engine()) as db:
        counts2 = {
            "sites": int(db.execute(text("SELECT count(*) FROM sites")).scalar_one()),
            "teams": int(db.execute(text("SELECT count(*) FROM teams")).scalar_one()),
            "job_roles": int(db.execute(text("SELECT count(*) FROM job_roles")).scalar_one()),
            "shift_blocks": int(db.execute(text("SELECT count(*) FROM shift_blocks")).scalar_one()),
            "shift_templates": int(
                db.execute(text("SELECT count(*) FROM shift_templates")).scalar_one()
            ),
            "shift_patterns": int(
                db.execute(text("SELECT count(*) FROM shift_patterns")).scalar_one()
            ),
        }
    assert counts1 == counts2

    # audit entries
    with OrmSession(get_engine()) as db:
        n = int(
            db.execute(
                text("SELECT count(*) FROM audit_log WHERE action='config.apply'")
            ).scalar_one()
        )
        assert n >= 2
        n2 = int(
            db.execute(
                text("SELECT count(*) FROM audit_log WHERE action='config.export'")
            ).scalar_one()
        )
        assert n2 >= 1


@requires_live_db
def test_config_dry_run_no_mutation_and_invalid_schema(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    preset = client.get("/api/v1/setup/presets/office-mon-fri").json()

    # dry run
    r = client.post(
        "/api/v1/setup/apply?dry_run=true",
        json=preset,
        headers={"X-CSRF-Token": _csrf(client), "Idempotency-Key": "setup-apply-dry-1"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["dry_run"] is True
    assert body["created"] > 0
    # no rows written
    with OrmSession(get_engine()) as db:
        sites = int(db.execute(text("SELECT count(*) FROM sites")).scalar_one())
    assert sites == 0

    # invalid schema
    bad = {"version": "nope"}
    r = client.post("/api/v1/config/validate", json=bad, headers={"X-CSRF-Token": _csrf(client)})
    assert r.status_code == 422
    j = r.json()
    assert j["code"] == "validation_error"
    assert any(e.get("field") == "version" for e in j.get("errors", []))

    # invalid timezone
    bad2 = dict(preset)
    bad2["sites"] = [{"code": "X", "name": "X", "timezone": "Not/AZone", "address": None}]
    r = client.post(
        "/api/v1/setup/apply?dry_run=true",
        json=bad2,
        headers={"X-CSRF-Token": _csrf(client), "Idempotency-Key": "setup-apply-dry-2"},
    )
    assert r.status_code == 422
    j = r.json()
    assert j["code"] == "validation_error"

@requires_live_db
def test_setup_apply_requires_idempotency_key(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    preset = client.get("/api/v1/setup/presets/office-mon-fri").json()
    r = client.post("/api/v1/setup/apply", json=preset, headers={"X-CSRF-Token": _csrf(client)})
    assert r.status_code == 400
    j = r.json()
    assert j["code"] == "idempotency_key_required"
