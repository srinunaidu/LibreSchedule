# SPDX-License-Identifier: Apache-2.0
"""V06-S2 integration tests: demand templates CRUD/apply/import."""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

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
                    "TRUNCATE demand_template_rows, demand_templates, "
                    "demand_history_intervals, demand_history, "
                    "shift_blocks, teams, job_roles, sites, "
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


def _mk_team(client: TestClient, csrf: str, site_id: int, code: str = "T1") -> int:
    r = client.post(
        "/api/v1/org/teams",
        json={"site_id": site_id, "code": code, "name": "Team " + code},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_role(client: TestClient, csrf: str, code: str = "R1") -> int:
    r = client.post(
        "/api/v1/org/job-roles",
        json={"code": code, "name": "Role " + code},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _mk_block(client: TestClient, csrf: str, site_id: int, code: str = "B1") -> int:
    r = client.post(
        "/api/v1/org/shift-blocks",
        json={
            "site_id": site_id,
            "code": code,
            "name": "Block " + code,
            "start_local_time": "08:00:00",
            "end_local_time": "16:00:00",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _seed_refs(client: TestClient, csrf: str) -> dict[str, int]:
    site_id = _mk_site(client, csrf)
    return {
        "site_id": site_id,
        "team_id": _mk_team(client, csrf, site_id),
        "role_id": _mk_role(client, csrf),
        "block_id": _mk_block(client, csrf, site_id),
    }


def _template_payload(refs: dict[str, int], name: str = "Weekday baseline") -> dict[str, Any]:
    return {
        "site_id": refs["site_id"],
        "team_id": refs["team_id"],
        "name": name,
        "rows": [
            {
                "day_of_week": 0,
                "job_role_id": refs["role_id"],
                "shift_block_id": refs["block_id"],
                "interval_start_minutes": None,
                "required_headcount": 3,
            },
            {
                "day_of_week": 1,
                "job_role_id": refs["role_id"],
                "shift_block_id": refs["block_id"],
                "interval_start_minutes": 480,
                "required_headcount": 2,
            },
        ],
    }


@requires_live_db
def test_demand_template_crud_and_validation() -> None:
    _create_user("admin@example.com", "admin")
    _create_user("ess@example.com", "employee")
    with TestClient(__import__("libreschedule.main", fromlist=["app"]).app) as client:
        _login(client, "admin@example.com")
        csrf = _csrf(client)
        refs = _seed_refs(client, csrf)

        # AC-V06-S2.1 create/read
        r = client.post(
            "/api/v1/demand/templates",
            json=_template_payload(refs),
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200, r.text
        t = r.json()
        assert t["name"] == "Weekday baseline"
        assert len(t["rows"]) == 2
        tid = t["id"]

        r = client.get(f"/api/v1/demand/templates/{tid}")
        assert r.status_code == 200
        assert r.json()["id"] == tid

        # list
        r = client.get("/api/v1/demand/templates", params={"site_id": refs["site_id"]})
        assert r.status_code == 200
        assert r.json()["total"] == 1

        # AC-V06-S2.1 update
        r = client.put(
            f"/api/v1/demand/templates/{tid}",
            json={"name": "Updated"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200
        assert r.json()["name"] == "Updated"

        # duplicate grain rejected
        bad = _template_payload(refs, name="Bad")
        bad["rows"] = [bad["rows"][0], bad["rows"][0]]
        r = client.post("/api/v1/demand/templates", json=bad, headers={"X-CSRF-Token": csrf})
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "validation_error"

        # unknown ref rejected
        bad2 = _template_payload(refs, name="Bad2")
        bad2["rows"][0]["job_role_id"] = 999999
        r = client.post("/api/v1/demand/templates", json=bad2, headers={"X-CSRF-Token": csrf})
        assert r.status_code == 404

        # archive
        r = client.post(f"/api/v1/demand/templates/{tid}/archive", headers={"X-CSRF-Token": csrf})
        assert r.status_code == 200
        assert r.json()["active"] is False

        # AC-V06-S2.4 ESS denied
        _login(client, "ess@example.com")
        r = client.get("/api/v1/demand/templates")
        assert r.status_code == 403


@requires_live_db
def test_demand_template_apply_dry_run_and_idempotent() -> None:
    _create_user("admin@example.com", "admin")
    with TestClient(__import__("libreschedule.main", fromlist=["app"]).app) as client:
        _login(client, "admin@example.com")
        csrf = _csrf(client)
        refs = _seed_refs(client, csrf)

        r = client.post(
            "/api/v1/demand/templates",
            json=_template_payload(refs),
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200, r.text
        tid = r.json()["id"]

        # AC-V06-S2.2 dry-run
        r = client.post(
            f"/api/v1/demand/templates/{tid}/apply",
            json={"date_from": "2026-01-05", "date_to": "2026-01-06", "dry_run": True},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200, r.text
        preview = r.json()
        assert preview["dry_run"] is True
        assert preview["total"] == 3  # Mon: 1 daily + 1 interval, Tue: 1 interval
        assert preview["created"] == 3
        assert preview["daily_rows"] == 1
        assert preview["interval_rows"] == 2

        # apply
        r = client.post(
            f"/api/v1/demand/templates/{tid}/apply",
            json={"date_from": "2026-01-05", "date_to": "2026-01-06", "dry_run": False},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200, r.text
        applied = r.json()
        assert applied["dry_run"] is False
        assert applied["created"] == 3
        assert applied["updated"] == 0

        # re-apply no duplicates (idempotent)
        r = client.post(
            f"/api/v1/demand/templates/{tid}/apply",
            json={"date_from": "2026-01-05", "date_to": "2026-01-06", "dry_run": False},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200, r.text
        re = r.json()
        assert re["created"] == 0
        assert re["skipped"] == 3

        # verify rows exist
        r = client.get("/api/v1/demand", params={"site_id": refs["site_id"]})
        assert r.status_code == 200
        assert r.json()["total"] == 1
        r = client.get("/api/v1/demand/intervals", params={"site_id": refs["site_id"]})
        assert r.status_code == 200
        assert r.json()["total"] == 2


@requires_live_db
def test_demand_template_import_type_template_download() -> None:
    # AC-V06-S2.3 downloadable example template
    _create_user("admin@example.com", "admin")
    with TestClient(__import__("libreschedule.main", fromlist=["app"]).app) as client:
        _login(client, "admin@example.com")
        r = client.get("/api/v1/imports/templates/demand_template", params={"format": "csv"})
        assert r.status_code == 200
        assert "template_name" in r.text
        assert "day_of_week" in r.text
