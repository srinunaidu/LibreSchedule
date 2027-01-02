# SPDX-License-Identifier: Apache-2.0
"""B14 integration tests: demand history upsert/copy/purge/import/RBAC."""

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
                    "TRUNCATE demand_history, holidays, settings, "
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
            "window_start": "08:00",
            "window_end": "16:00",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


@requires_live_db
def test_demand_upsert_idempotent_and_audit(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf)
    team_id = _mk_team(client, csrf, site_id)
    role_id = _mk_role(client, csrf)
    block_id = _mk_block(client, csrf, site_id)

    payload = {
        "team_id": team_id,
        "job_role_id": role_id,
        "shift_block_id": block_id,
        "date": "2026-01-05",
        "required_headcount": 3,
    }
    r = client.post("/api/v1/demand/upsert", json=payload, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["created"] is True
    row_id = body["item"]["id"]

    # idempotent same value
    r2 = client.post("/api/v1/demand/upsert", json=payload, headers={"X-CSRF-Token": csrf})
    assert r2.status_code == 200, r2.text
    assert r2.json()["skipped"] is True
    assert r2.json()["item"]["id"] == row_id

    # list
    r3 = client.get(
        f"/api/v1/demand?site_id={site_id}&team_id={team_id}&date_from=2026-01-01&date_to=2026-01-31"
    )
    assert r3.status_code == 200
    assert r3.json()["total"] == 1

    # audit written
    with OrmSession(get_engine()) as db:
        n = int(
            db.execute(
                text("SELECT count(*) FROM audit_log WHERE action LIKE 'demand_history.%'")
            ).scalar_one()
        )
        assert n >= 1


@requires_live_db
def test_demand_site_mismatch_and_bounds(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    s1 = _mk_site(client, csrf, "S1")
    s2 = _mk_site(client, csrf, "S2")
    team1 = _mk_team(client, csrf, s1, "T1")
    role_id = _mk_role(client, csrf, "R1")
    block2 = _mk_block(client, csrf, s2, "B2")

    # site mismatch
    r = client.post(
        "/api/v1/demand/upsert",
        json={
            "team_id": team1,
            "job_role_id": role_id,
            "shift_block_id": block2,
            "date": "2026-01-05",
            "required_headcount": 1,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 400, r.text
    assert r.json()["code"] == "site_mismatch"

    # bounds
    block1 = _mk_block(client, csrf, s1, "B1")
    r2 = client.post(
        "/api/v1/demand/upsert",
        json={
            "team_id": team1,
            "job_role_id": role_id,
            "shift_block_id": block1,
            "date": "2026-01-05",
            "required_headcount": 1001,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r2.status_code == 422, r2.text


@requires_live_db
def test_demand_copy_week_idempotent(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf)
    team_id = _mk_team(client, csrf, site_id)
    role_id = _mk_role(client, csrf)
    block_id = _mk_block(client, csrf, site_id)

    # seed source week (2026-01-05 is a Monday)
    r = client.post(
        "/api/v1/demand/bulk-upsert",
        json={
            "site_id": site_id,
            "items": [
                {
                    "team_id": team_id,
                    "job_role_id": role_id,
                    "shift_block_id": block_id,
                    "date": "2026-01-05",
                    "required_headcount": 2,
                },
                {
                    "team_id": team_id,
                    "job_role_id": role_id,
                    "shift_block_id": block_id,
                    "date": "2026-01-06",
                    "required_headcount": 4,
                },
            ],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    assert r.json()["created"] == 2

    copy_payload = {
        "site_id": site_id,
        "team_id": team_id,
        "source_week_start": "2026-01-05",
        "target_week_start": "2026-01-12",
    }
    r2 = client.post("/api/v1/demand/copy-week", json=copy_payload, headers={"X-CSRF-Token": csrf})
    assert r2.status_code == 200, r2.text
    assert r2.json()["created"] == 2

    # idempotent rerun
    r3 = client.post("/api/v1/demand/copy-week", json=copy_payload, headers={"X-CSRF-Token": csrf})
    assert r3.status_code == 200, r3.text
    assert r3.json()["skipped"] == 2
    assert r3.json()["created"] == 0

    # no duplicates
    r4 = client.get(
        f"/api/v1/demand?site_id={site_id}&team_id={team_id}&date_from=2026-01-12&date_to=2026-01-18"
    )
    assert r4.status_code == 200
    assert r4.json()["total"] == 2


@requires_live_db
def test_demand_rbac_ess_denied(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("ess@example.com", "ess")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf)
    team_id = _mk_team(client, csrf, site_id)
    role_id = _mk_role(client, csrf)
    block_id = _mk_block(client, csrf, site_id)

    # login as ESS
    _login(client, "ess@example.com")
    r = client.get(f"/api/v1/demand?site_id={site_id}")
    assert r.status_code == 403, r.text

    r2 = client.post(
        "/api/v1/demand/upsert",
        json={
            "team_id": team_id,
            "job_role_id": role_id,
            "shift_block_id": block_id,
            "date": "2026-01-05",
            "required_headcount": 1,
        },
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert r2.status_code == 403, r2.text


@requires_live_db
def test_demand_import_adapter_idempotent() -> None:
    from datetime import time

    from libreschedule.services.imports import DemandHistoryAdapter

    with OrmSession(get_engine()) as db:
        from libreschedule.models import JobRole, ShiftBlock, Site, Team

        site = Site(code="S1", name="Site 1", timezone="UTC")
        db.add(site)
        db.flush()
        team = Team(site_id=site.id, code="T1", name="Team 1")
        role = JobRole(code="R1", name="Role 1")
        block = ShiftBlock(
            site_id=site.id,
            code="B1",
            name="Block 1",
            window_start=time(8, 0),
            window_end=time(16, 0),
        )
        db.add_all([team, role, block])
        db.commit()

    adapter = DemandHistoryAdapter()
    row = {
        "date": "2026-01-05",
        "team_code": "T1",
        "role_code": "R1",
        "block_code": "B1",
        "required_headcount": "3",
    }
    with OrmSession(get_engine()) as db:
        action, payload, err = adapter.dry_run_row(db, row)
        assert err is None
        assert action == "create"
        action2, info = adapter.apply_row(db, row)
        assert action2 == "create"
        db.commit()

    with OrmSession(get_engine()) as db:
        action3, payload3, err3 = adapter.dry_run_row(db, row)
        assert err3 is None
        assert action3 == "skip"
        action4, _ = adapter.apply_row(db, row)
        assert action4 == "skip"
        n = int(db.execute(text("SELECT count(*) FROM demand_history")).scalar_one())
        assert n == 1


@requires_live_db
def test_demand_interval_upsert_list_generate_and_rbac(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    _create_user("ess@example.com", "ess")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    site_id = _mk_site(client, csrf, "S1")
    team_id = _mk_team(client, csrf, site_id, "T1")
    role_id = _mk_role(client, csrf, "R1")
    block_id = _mk_block(client, csrf, site_id, "B1")  # 08:00-16:00

    # seed daily demand
    r = client.post(
        "/api/v1/demand/bulk-upsert",
        json={
            "site_id": site_id,
            "items": [
                {
                    "team_id": team_id,
                    "job_role_id": role_id,
                    "shift_block_id": block_id,
                    "date": "2026-01-05",
                    "required_headcount": 3,
                }
            ],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text

    # interval bulk upsert
    r = client.post(
        "/api/v1/demand/intervals/bulk-upsert",
        json={
            "site_id": site_id,
            "items": [
                {
                    "team_id": team_id,
                    "job_role_id": role_id,
                    "shift_block_id": block_id,
                    "date": "2026-01-05",
                    "interval_start_minutes": 480,
                    "required_headcount": 2,
                }
            ],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    assert r.json()["created"] == 1

    # list intervals
    r = client.get(
        f"/api/v1/demand/intervals?site_id={site_id}&team_id={team_id}&date_from=2026-01-05&date_to=2026-01-05"
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["interval_start_minutes"] == 480
    assert body["items"][0]["required_headcount"] == 2

    # invalid interval start
    r = client.post(
        "/api/v1/demand/intervals/bulk-upsert",
        json={
            "site_id": site_id,
            "items": [
                {
                    "team_id": team_id,
                    "job_role_id": role_id,
                    "shift_block_id": block_id,
                    "date": "2026-01-05",
                    "interval_start_minutes": 45,
                    "required_headcount": 1,
                }
            ],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422, r.text

    # site mismatch
    s2 = _mk_site(client, csrf, "S2")
    team2 = _mk_team(client, csrf, s2, "T2")
    r = client.post(
        "/api/v1/demand/intervals/bulk-upsert",
        json={
            "site_id": s2,
            "items": [
                {
                    "team_id": team2,
                    "job_role_id": role_id,
                    "shift_block_id": block_id,
                    "date": "2026-01-05",
                    "interval_start_minutes": 480,
                    "required_headcount": 1,
                }
            ],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 400, r.text
    assert r.json()["code"] == "site_mismatch"

    # generate from daily (deterministic, idempotent)
    gen_payload = {
        "site_id": site_id,
        "team_id": team_id,
        "date_from": "2026-01-05",
        "date_to": "2026-01-05",
        "interval_minutes": 60,
        "source": "daily",
        "dry_run": False,
    }
    r = client.post("/api/v1/demand/generate", json=gen_payload, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    g1 = r.json()
    assert g1["generated_rows"] == 8  # 08:00-16:00 => 8 hourly slots
    assert g1["total"] == 8
    assert g1["dry_run"] is False

    r = client.post("/api/v1/demand/generate", json=gen_payload, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    g2 = r.json()
    assert g2["created"] == 0
    assert g2["updated"] == 0 or g2["skipped"] >= 0
    assert g2["total"] == 8
    # deterministic counts
    assert g2["generated_rows"] == g1["generated_rows"]

    # list shows generated rows (8 slots)
    r = client.get(
        f"/api/v1/demand/intervals?site_id={site_id}&team_id={team_id}&date_from=2026-01-05&date_to=2026-01-05&page_size=100"
    )
    assert r.status_code == 200
    assert r.json()["total"] == 8
    starts = [it["interval_start_minutes"] for it in r.json()["items"]]
    assert starts == sorted(starts)
    assert all(it["required_headcount"] == 3 for it in r.json()["items"])

    # audit
    with OrmSession(get_engine()) as db:
        n = int(
            db.execute(
                text("SELECT count(*) FROM audit_log WHERE action LIKE 'demand_interval.%'")
            ).scalar_one()
        )
        assert n >= 2

    # RBAC: ESS denied
    client2 = TestClient(client.app)
    _login(client2, "ess@example.com")
    csrf2 = _csrf(client2)
    r = client2.get(f"/api/v1/demand/intervals?site_id={site_id}&team_id={team_id}")
    assert r.status_code == 403
    r = client2.post("/api/v1/demand/generate", json=gen_payload, headers={"X-CSRF-Token": csrf2})
    assert r.status_code == 403
