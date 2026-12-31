# SPDX-License-Identifier: Apache-2.0
"""B12 import engine tests (unit + DB-gated integration)."""

from __future__ import annotations

import io
import os
import time
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.jobs import clear_registry, register_builtin_handlers
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.main import create_app
from libreschedule.models import Site, User
from libreschedule.services.imports import (
    parse_file,
    suggest_mapping,
    template_columns,
)
from sqlalchemy import select, text
from sqlalchemy.orm import Session as OrmSession

requires_live_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="DATABASE_URL not set; skipping live PostgreSQL integration test",
)

PASSWORD = "CorrectHorseBatteryStaple"


def _unit_headers() -> None:
    pass


# ---------- unit tests (no DB) ----------


def test_template_columns_sites() -> None:
    cols = template_columns("sites")
    assert cols[0] == "site_code*"
    assert "timezone*" in cols


def test_suggest_mapping_normalizes_headers() -> None:
    mapping = suggest_mapping(["Site Code", "Name", "Timezone", "Address"], "sites")
    assert mapping["site_code"] == "Site Code"
    assert mapping["timezone"] == "Timezone"


def test_parse_csv_bom_and_basic(tmp_path: object) -> None:
    from pathlib import Path

    p = Path(str(tmp_path)) / "sites.csv"
    p.write_bytes(b"\xef\xbb\xbfsite_code,name,timezone,address\nS1,Site 1,UTC,\n")
    headers, rows = parse_file(p)
    assert headers[0] == "site_code"
    assert rows[0]["site_code"] == "S1"
    assert rows[0]["timezone"] == "UTC"


def test_parse_xlsx_basic(tmp_path: object) -> None:
    from pathlib import Path

    from openpyxl import Workbook

    p = Path(str(tmp_path)) / "sites.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["site_code", "name", "timezone", "address"])
    ws.append(["S2", "Site 2", "UTC", ""])
    wb.save(p)
    headers, rows = parse_file(p)
    assert "site_code" in headers
    assert rows[0]["name"] == "Site 2"


# ---------- integration tests ----------

pytestmark_integration = pytest.mark.integration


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
                    "import_batches, jobs, users, sites, teams "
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
        return int(user.id)


def _login(client: TestClient, email: str, password: str = PASSWORD) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    csrf = client.get("/api/v1/auth/csrf")
    assert csrf.status_code == 200, csrf.text
    client.headers["X-CSRF-Token"] = csrf.json()["csrf_token"]


def _upload_csv(
    client: TestClient,
    name: str = "sites.csv",
    content: bytes = b"site_code,name,timezone,address\nS1,Site 1,UTC,\n",
) -> dict[str, Any]:
    r = client.post(
        "/api/v1/imports/uploads",
        files={"file": (name, io.BytesIO(content), "text/csv")},
    )
    assert r.status_code == 200, r.text
    data: dict[str, Any] = r.json()
    return data


def _run_job(job_id: int) -> None:
    # Execute handler directly for deterministic tests.
    from libreschedule.core.jobs import get_handler
    from libreschedule.models import Job

    with OrmSession(get_engine()) as db:
        job = db.get(Job, job_id)
        assert job is not None
        handler = get_handler(job.kind)
        assert handler is not None
        # mimic runner minimal context
        from libreschedule.core.jobs import JobContext

        ctx = JobContext(db=db, job=job, worker_id="test")
        result = handler(ctx, job)
        job.status = "succeeded"
        job.result = result
        db.commit()


@pytest.mark.integration
@requires_live_db
def test_import_happy_path_sites_and_idempotent_rerun() -> None:
    app = create_app()
    with TestClient(app, base_url="https://testserver") as client:
        _create_user("admin-import@example.com", "admin")
        _login(client, "admin-import@example.com")

        up = _upload_csv(client)
        batch = up["batch"]
        batch_id = int(batch["id"])

        r = client.post(
            f"/api/v1/imports/{batch_id}/type",
            json={"type": "sites", "confirm_duplicate": False},
        )
        assert r.status_code == 200, r.text

        r = client.post(f"/api/v1/imports/{batch_id}/validate")
        assert r.status_code == 200, r.text
        batch = r.json()
        _run_job(int(batch["validate_job_id"]))

        r = client.get(f"/api/v1/imports/{batch_id}")
        assert r.status_code == 200
        assert r.json()["error_count"] == 0
        assert r.json()["status"] == "validated"

        r = client.post(f"/api/v1/imports/{batch_id}/dry-run")
        assert r.status_code == 200
        _run_job(int(r.json()["dry_run_job_id"]))
        r = client.get(f"/api/v1/imports/{batch_id}")
        assert r.json()["status"] == "dry_run_ready"

        r = client.post(
            f"/api/v1/imports/{batch_id}/commit",
            json={"confirm": True, "allow_partial": False, "idempotency_key": "k1"},
            headers={"Idempotency-Key": "k1"},
        )
        assert r.status_code == 200, r.text
        _run_job(int(r.json()["commit_job_id"]))

        r = client.get(f"/api/v1/imports/{batch_id}")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "committed"
        assert body["error_count"] == 0

        # DB effect
        with OrmSession(get_engine()) as db:
            site = db.scalar(select(Site).where(Site.code == "S1"))
            assert site is not None
            assert site.name == "Site 1"

        # idempotent re-run: re-commit same committed batch is no-op
        r2 = client.post(
            f"/api/v1/imports/{batch_id}/commit",
            json={"confirm": True, "allow_partial": False, "idempotency_key": "k1"},
            headers={"Idempotency-Key": "k1"},
        )
        assert r2.status_code == 200
        assert r2.json()["status"] == "committed"


@pytest.mark.integration
@requires_live_db
def test_import_bad_file_and_rbac_users_type() -> None:
    app = create_app()
    with TestClient(app, base_url="https://testserver") as client:
        _create_user("admin2@example.com", "admin")
        _login(client, "admin2@example.com")

        # bad file (missing header / empty)
        r = client.post(
            "/api/v1/imports/uploads",
            files={"file": ("empty.csv", io.BytesIO(b""), "text/csv")},
        )
        assert r.status_code == 400

        # upload good file
        up = _upload_csv(
            client,
            name="users.csv",
            content=b"email,role_code\nx@example.com,admin\n",
        )
        batch_id = int(up["batch"]["id"])

        # Analyst cannot users type
        _create_user("analyst@example.com", "analyst")
        # login as analyst (new client)
    with TestClient(app, base_url="https://testserver") as analyst:
        _login(analyst, "analyst@example.com")
        r = analyst.post(
            f"/api/v1/imports/{batch_id}/type",
            json={"type": "users", "confirm_duplicate": False},
        )
        assert r.status_code == 403


@pytest.mark.integration
@requires_live_db
def test_import_perf_10k_sites_validate_and_commit() -> None:
    """AC-B12-9: 10k rows validate <=60s, commit <=120s (DB-gated)."""
    lines = ["site_code,name,timezone,address"]
    for i in range(10000):
        lines.append(f"S{i:05d},Site {i},UTC,Addr {i}")
    content = ("\n".join(lines) + "\n").encode("utf-8")

    app = create_app()
    with TestClient(app, base_url="https://testserver") as client:
        _create_user("perf-import@example.com", "admin")
        _login(client, "perf-import@example.com")

        up = _upload_csv(client, name="sites_10k.csv", content=content)
        batch_id = int(up["batch"]["id"])
        r = client.post(
            f"/api/v1/imports/{batch_id}/type",
            json={"type": "sites", "confirm_duplicate": False},
        )
        assert r.status_code == 200, r.text

        r = client.post(f"/api/v1/imports/{batch_id}/validate")
        assert r.status_code == 200, r.text
        t0 = time.monotonic()
        _run_job(int(r.json()["validate_job_id"]))
        validate_s = time.monotonic() - t0
        r = client.get(f"/api/v1/imports/{batch_id}")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "validated"
        assert body["error_count"] == 0
        assert validate_s <= 60

        r = client.post(f"/api/v1/imports/{batch_id}/dry-run")
        assert r.status_code == 200
        _run_job(int(r.json()["dry_run_job_id"]))

        r = client.post(
            f"/api/v1/imports/{batch_id}/commit",
            json={"confirm": True, "allow_partial": False, "idempotency_key": "perf-k1"},
            headers={"Idempotency-Key": "perf-k1"},
        )
        assert r.status_code == 200, r.text
        t1 = time.monotonic()
        _run_job(int(r.json()["commit_job_id"]))
        commit_s = time.monotonic() - t1
        r = client.get(f"/api/v1/imports/{batch_id}")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "committed"
        assert commit_s <= 120
