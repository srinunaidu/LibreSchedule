# SPDX-License-Identifier: Apache-2.0
"""V06-S3 integration: forecast model registry + per-scope selection."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.main import app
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
                    "TRUNCATE forecast_evaluations, forecasts, forecast_overrides, forecast_runs, "
                    "demand_history, holidays, settings, "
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


@pytest.fixture()
def client() -> Iterator[TestClient]:
    app.dependency_overrides.clear()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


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


def _csrf(client: TestClient) -> str:
    return str(client.get("/api/v1/auth/csrf").json()["csrf_token"])


@requires_live_db
def test_models_endpoint_and_unknown_model_rejected(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)

    r = client.get("/api/v1/forecasts/models")
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert any(m["model_id"] == "dow_median_trend" for m in items)
    m = next(x for x in items if x["model_id"] == "dow_median_trend")
    assert m["supports_p10_p90"] is True
    assert "min_history" in m

    # unknown model -> 422 unknown_forecast_model
    r2 = client.post(
        "/api/v1/forecasts/runs",
        json={"site_id": None, "horizon_weeks": 2, "model_id": "nope"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "bad-model-1"},
    )
    assert r2.status_code == 422, r2.text
    assert r2.json()["code"] == "unknown_forecast_model"


@requires_live_db
def test_model_selection_settings_rbac_and_audit(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    # admin sets selection
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    payload = {"value": {"global_model_id": "dow_median_trend", "sites": {}, "teams": {}}}
    r = client.put(
        "/api/v1/settings/forecast.model_selection",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    assert r.json()["value"]["global_model_id"] == "dow_median_trend"

    # analyst can read
    client2 = TestClient(app)
    _login(client2, "analyst@example.com")
    rr = client2.get("/api/v1/settings/forecast.model_selection")
    assert rr.status_code == 200
    assert rr.json()["value"]["global_model_id"] == "dow_median_trend"
    # analyst cannot update
    csrf2 = _csrf(client2)
    bad = client2.put(
        "/api/v1/settings/forecast.model_selection",
        json=payload,
        headers={"X-CSRF-Token": csrf2},
    )
    assert bad.status_code == 403

    # audit recorded
    with OrmSession(get_engine()) as db:
        row = db.execute(
            text(
                "SELECT action, resource_type FROM audit_log "
                "WHERE action='settings.update' ORDER BY id DESC LIMIT 1"
            )
        ).first()
        assert row is not None
        assert row[0] == "settings.update"
        assert row[1] == "setting"


@requires_live_db
def test_run_stores_model_id_and_scope(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)

    # set global selection
    client.put(
        "/api/v1/settings/forecast.model_selection",
        json={"value": {"global_model_id": "dow_median_trend", "sites": {}, "teams": {}}},
        headers={"X-CSRF-Token": csrf},
    )

    r = client.post(
        "/api/v1/forecasts/runs",
        json={"site_id": None, "horizon_weeks": 1, "model_id": "dow_median_trend"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "model-run-1"},
    )
    assert r.status_code == 200, r.text
    run = r.json()["run"]
    assert run["model_id"] == "dow_median_trend"
    assert run["selection_scope"] == "run_override"
    assert run["params"]["model_id"] == "dow_median_trend"
    assert run["params"]["selection_scope"] == "run_override"
    assert run["params"]["engine_version"]


@requires_live_db
def test_default_model_is_dow_median_trend(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)

    r = client.post(
        "/api/v1/forecasts/runs",
        json={"site_id": None, "horizon_weeks": 1},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "default-model-1"},
    )
    assert r.status_code == 200, r.text
    run = r.json()["run"]
    assert run["model_id"] == "dow_median_trend"
    assert run["params"]["model_id"] == "dow_median_trend"
    assert run["params"]["engine_version"] == "b15-dow-trend-v1"
