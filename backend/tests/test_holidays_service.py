# SPDX-License-Identifier: Apache-2.0
"""B07 DB-gated tests: holiday validation/conflict/filter rules."""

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
def test_holiday_duplicate_unknown_site_and_name_validation(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf)

    # unknown site
    r = client.post(
        "/api/v1/holidays",
        json={"site_id": 999999, "date": "2026-12-25", "name": "X"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"

    # empty name
    r = client.post(
        "/api/v1/holidays",
        json={"site_id": site_id, "date": "2026-12-25", "name": "   "},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"

    # create ok
    r = client.post(
        "/api/v1/holidays",
        json={"site_id": site_id, "date": "2026-12-25", "name": "Christmas"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201

    # duplicate (site,date)
    r = client.post(
        "/api/v1/holidays",
        json={"site_id": site_id, "date": "2026-12-25", "name": "Xmas"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409
    assert r.json()["code"] == "conflict"


@requires_live_db
def test_holiday_date_range_filter(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf)
    for d, name in [
        ("2026-01-01", "New Year"),
        ("2026-07-04", "July 4"),
        ("2026-12-25", "Christmas"),
    ]:
        r = client.post(
            "/api/v1/holidays",
            json={"site_id": site_id, "date": d, "name": name},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 201

    r = client.get(f"/api/v1/holidays?site_id={site_id}&date_from=2026-06-01&date_to=2026-12-31")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2
    assert [i["name"] for i in body["items"]] == ["July 4", "Christmas"]
