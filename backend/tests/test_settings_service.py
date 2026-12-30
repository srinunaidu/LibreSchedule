# SPDX-License-Identifier: Apache-2.0
"""B07 unit tests: settings key/validation/defaults."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.errors import ProblemError
from libreschedule.services.settings import (
    KNOWN_KEYS,
    default_for,
    ensure_known_key,
    validate_value,
)
from sqlalchemy import text
from sqlalchemy.orm import Session as OrmSession


def test_known_keys_whitelist() -> None:
    assert "workweek" in KNOWN_KEYS
    assert "org" in KNOWN_KEYS
    assert "schedule.defaults" in KNOWN_KEYS
    for key in KNOWN_KEYS:
        ensure_known_key(key)
    with pytest.raises(ProblemError) as exc:
        ensure_known_key("nope")
    assert exc.value.status == 404
    assert exc.value.code == "not_found"


def test_default_return_when_missing_shape() -> None:
    d = default_for("workweek")
    assert d["week_start"] == "mon"
    assert d["workdays"] == [1, 2, 3, 4, 5]
    # default is valid
    assert validate_value("workweek", d) == d


def test_strict_unknown_field_rejected() -> None:
    with pytest.raises(ProblemError) as exc:
        validate_value("workweek", {"week_start": "mon", "workdays": [1, 2], "extra": True})
    assert exc.value.status == 422
    assert exc.value.code == "validation_error"
    assert any(e["field"] == "extra" for e in (exc.value.errors or []))


def test_wrong_type_rejected() -> None:
    with pytest.raises(ProblemError) as exc:
        validate_value("schedule.defaults", {"horizon_weeks": "four"})
    assert exc.value.status == 422
    assert exc.value.code == "validation_error"


def test_unknown_enum_rejected() -> None:
    with pytest.raises(ProblemError) as exc:
        validate_value("forecast.defaults", {"method": "magic"})
    assert exc.value.status == 422


def test_value_must_be_object() -> None:
    with pytest.raises(ProblemError) as exc:
        validate_value("org", ["not", "an", "object"])
    assert exc.value.status == 422
    assert exc.value.errors and exc.value.errors[0]["field"] == "value"


def test_workweek_validation_rules() -> None:
    # duplicates rejected
    with pytest.raises(ProblemError):
        validate_value("workweek", {"week_start": "mon", "workdays": [1, 1, 2]})
    # out of range rejected
    with pytest.raises(ProblemError):
        validate_value("workweek", {"week_start": "mon", "workdays": [0, 2]})
    # sorted/unique accepted
    v = validate_value("workweek", {"week_start": "mon", "workdays": [5, 1, 3]})
    assert v["workdays"] == [1, 3, 5]


def test_all_defaults_validate() -> None:
    for key in KNOWN_KEYS:
        d = default_for(key)
        assert validate_value(key, d) == d


# --- DB-gated: upsert updates updated_by ---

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
def test_upsert_updates_updated_by(client: TestClient) -> None:
    admin_id = _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)

    r = client.put(
        "/api/v1/settings/workweek",
        json={"value": {"week_start": "mon", "workdays": [1, 2, 3, 4, 5]}},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["key"] == "workweek"
    assert body["is_default"] is False
    assert body["updated_by"] == admin_id
    assert body["value"]["workdays"] == [1, 2, 3, 4, 5]
