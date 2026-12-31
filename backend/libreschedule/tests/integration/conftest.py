# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import os
import time
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.jobs import clear_registry, register_builtin_handlers
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.main import create_app
from libreschedule.models import User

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
    clear_registry()
    register_builtin_handlers()
    if os.environ.get("DATABASE_URL"):
        with get_engine().begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE audit_log, user_tokens, sessions, signup_requests, import_rows, "
                    "import_batches, jobs, time_off_days, time_off_requests, time_off_types, "
                    "availability_overrides, availability_rules, "
                    "pattern_assignments, employee_skills, employees, "
                    "shift_pattern_slots, shift_patterns, shift_templates, shift_blocks, "
                    "teams, job_roles, skills, sites, users "
                    "RESTART IDENTITY CASCADE"
                )
            )
    yield
    clear_registry()


@pytest.fixture(autouse=True)
def _reset_rate_limiters() -> Iterator[None]:
    auth_module._ip_limiter = None
    auth_module._account_limiter = None
    yield
    auth_module._ip_limiter = None
    auth_module._account_limiter = None


@pytest.fixture()
def app():
    os.environ.setdefault("SESSION_SECRET_KEY", "0" * 64)
    return create_app()


@pytest.fixture()
def client(app) -> Iterator[TestClient]:
    with TestClient(app, base_url="https://testserver") as c:
        yield c


def bootstrap_admin(email: str = "admin@example.com") -> User:
    with OrmSession(get_engine()) as db:
        u = User(email=email, password_hash=hash_password(PASSWORD), role_code="admin", active=True)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u


def login(client: TestClient, email: str, password: str = PASSWORD) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text


def login_admin(client: TestClient, email: str = "admin@example.com") -> dict[str, str]:
    bootstrap_admin(email)
    login(client, email)
    token = client.cookies.get("ls_csrf") or ""
    return {"X-CSRF-Token": token}


def csrf(client: TestClient) -> dict[str, str]:
    token = client.cookies.get("ls_csrf") or ""
    return {"X-CSRF-Token": token}


def poll_job(client: TestClient, job_id: int, timeout: float = 15.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/v1/jobs/{job_id}")
        if r.status_code == 200:
            data = r.json()
            if data["status"] in {"succeeded", "failed", "cancelled"}:
                return data
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} did not finish")


def upload_csv(
    client: TestClient, headers: dict[str, str], filename: str, content: str
) -> dict[str, Any]:
    r = client.post(
        "/api/v1/imports/uploads",
        files={"file": (filename, content.encode("utf-8"), "text/csv")},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()["batch"]


def run_import(
    client: TestClient,
    headers: dict[str, str],
    *,
    import_type: str,
    csv_text: str,
    allow_partial: bool = False,
    deactivate_missing: bool = False,
    confirm_duplicate: bool = False,
) -> dict[str, Any]:
    batch = upload_csv(client, headers, f"{import_type}.csv", csv_text)
    bid = batch["id"]
    r = client.post(
        f"/api/v1/imports/{bid}/type",
        json={"type": import_type, "confirm_duplicate": confirm_duplicate},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    # mapping: auto
    r = client.post(f"/api/v1/imports/{bid}/validate", headers=headers)
    assert r.status_code == 200, r.text
    batch = r.json()
    if batch.get("validate_job_id"):
        poll_job(client, batch["validate_job_id"])
    r = client.post(f"/api/v1/imports/{bid}/dry-run", headers=headers)
    assert r.status_code == 200, r.text
    batch = r.json()
    if batch.get("dry_run_job_id"):
        poll_job(client, batch["dry_run_job_id"])
    r = client.post(
        f"/api/v1/imports/{bid}/commit",
        json={
            "confirm": True,
            "allow_partial": allow_partial,
            "deactivate_missing": deactivate_missing,
        },
        headers={**headers, "Idempotency-Key": f"test-{bid}-{import_type}-{time.time()}"},
    )
    assert r.status_code == 200, r.text
    batch = r.json()
    if batch.get("commit_job_id"):
        poll_job(client, batch["commit_job_id"])
    r = client.get(f"/api/v1/imports/{bid}")
    assert r.status_code == 200, r.text
    return r.json()
