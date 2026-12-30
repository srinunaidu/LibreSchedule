# SPDX-License-Identifier: Apache-2.0
"""B04 jobs queue + worker integration tests (live PostgreSQL)."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.jobs import (
    clear_registry,
    enqueue_job,
    get_job_or_404,
    reclaim_stale_jobs,
    register_builtin_handlers,
    register_handler,
)
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models import AuditLog, Job, User
from libreschedule.worker.runner import Worker
from sqlalchemy import select, text
from sqlalchemy.orm import Session as OrmSession

pytestmark = pytest.mark.integration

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
                    "TRUNCATE audit_log, user_tokens, sessions, signup_requests, jobs, users "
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
        return user.id


def _login(client: TestClient, email: str, password: str = PASSWORD) -> None:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text


def _csrf(client: TestClient) -> str:
    resp = client.get("/api/v1/auth/csrf")
    assert resp.status_code == 200
    return str(resp.json()["csrf_token"])


def _make_worker() -> Worker:
    return Worker(
        worker_id="test-worker",
        poll_seconds=0.1,
        heartbeat_seconds=1.0,
        stale_seconds=2.0,
        cancel_grace_seconds=15.0,
    )


def _run_one(worker: Worker) -> None:
    engine = get_engine()
    with OrmSession(engine) as db:
        reclaim_stale_jobs(db, stale_seconds=worker.stale_seconds)
        db.commit()
    with OrmSession(engine) as db:
        from libreschedule.core.jobs import claim_next_job

        job = claim_next_job(db, worker_id=worker.worker_id)
        db.commit()
    if job is not None:
        worker._execute_job(engine, job.id)


@requires_live_db
def test_enqueue_idempotent_returns_same_job() -> None:
    with OrmSession(get_engine()) as db:
        j1 = enqueue_job(db, kind="test.sleep", payload={"steps": 1}, idempotency_key="k1")
        db.commit()
        j1_id = j1.id
    with OrmSession(get_engine()) as db:
        j2 = enqueue_job(db, kind="test.sleep", payload={"steps": 1}, idempotency_key="k1")
        db.commit()
        assert j2.id == j1_id
    with OrmSession(get_engine()) as db:
        count = len(list(db.scalars(select(Job)).all()))
        assert count == 1


@requires_live_db
def test_enqueue_run_success() -> None:
    with OrmSession(get_engine()) as db:
        job = enqueue_job(db, kind="test.sleep", payload={"steps": 2, "seconds": 0.01})
        db.commit()
        job_id = job.id
    worker = _make_worker()
    _run_one(worker)
    with OrmSession(get_engine()) as db:
        done = get_job_or_404(db, job_id)
        assert done.status == "succeeded"
        assert done.progress_pct == 100
        assert done.result is not None
        assert done.result["ok"] is True


@requires_live_db
def test_retry_then_success_and_exhaust_fail() -> None:
    # fails once then succeeds
    with OrmSession(get_engine()) as db:
        job = enqueue_job(
            db,
            kind="test.sleep",
            payload={"steps": 1, "seconds": 0.01, "fail_times": 1},
            max_attempts=3,
        )
        db.commit()
        job_id = job.id
    worker = _make_worker()
    _run_one(worker)  # attempt 1 fails -> requeued
    with OrmSession(get_engine()) as db:
        j = get_job_or_404(db, job_id)
        assert j.status == "queued"
        assert j.attempts == 1
        assert j.error
        # make it runnable now
        j.run_after = j.created_at
        db.commit()
    _run_one(worker)  # attempt 2 succeeds
    with OrmSession(get_engine()) as db:
        j = get_job_or_404(db, job_id)
        assert j.status == "succeeded"
        assert j.attempts == 2

    # exhaust
    with OrmSession(get_engine()) as db:
        bad = enqueue_job(
            db, kind="test.sleep", payload={"steps": 1, "fail_times": 99}, max_attempts=2
        )
        db.commit()
        bad_id = bad.id
    _run_one(worker)
    with OrmSession(get_engine()) as db:
        j = get_job_or_404(db, bad_id)
        assert j.status == "queued"
        j.run_after = j.created_at
        db.commit()
    _run_one(worker)
    with OrmSession(get_engine()) as db:
        j = get_job_or_404(db, bad_id)
        assert j.status == "failed"
        assert j.attempts == 2
        assert j.error


@requires_live_db
def test_cancel_queued_and_running_cooperative() -> None:
    # queued cancel
    with OrmSession(get_engine()) as db:
        job = enqueue_job(db, kind="test.sleep", payload={"steps": 1})
        db.commit()
        job_id = job.id
    with OrmSession(get_engine()) as db:
        j = get_job_or_404(db, job_id)
        from libreschedule.core.jobs import request_cancel

        request_cancel(db, j)
        db.commit()
    with OrmSession(get_engine()) as db:
        j = get_job_or_404(db, job_id)
        assert j.status == "cancelled"

    # running cooperative cancel
    with OrmSession(get_engine()) as db:
        job2 = enqueue_job(db, kind="test.sleep", payload={"steps": 100, "seconds": 0.1})
        db.commit()
        job2_id = job2.id

    # run in background thread/process-like via subprocess? easier: start worker in thread
    import threading

    worker = _make_worker()
    t = threading.Thread(target=_run_one, args=(worker,), daemon=True)
    t.start()
    # wait until running
    deadline = time.time() + 10
    while time.time() < deadline:
        with OrmSession(get_engine()) as db:
            j = get_job_or_404(db, job2_id)
            if j.status == "running":
                break
        time.sleep(0.05)
    with OrmSession(get_engine()) as db:
        j = get_job_or_404(db, job2_id)
        assert j.status == "running"
        from libreschedule.core.jobs import request_cancel

        request_cancel(db, j)
        db.commit()
    t.join(timeout=15)
    with OrmSession(get_engine()) as db:
        j = get_job_or_404(db, job2_id)
        assert j.status == "cancelled"
        assert j.cancel_requested is True


@requires_live_db
def test_reclaim_stale_running_job() -> None:
    # Simulate a killed worker: claim/set running then never heartbeat.
    with OrmSession(get_engine()) as db:
        job = enqueue_job(db, kind="test.sleep", payload={"steps": 1, "seconds": 0.01})
        db.commit()
        job_id = job.id
    with OrmSession(get_engine()) as db:
        from libreschedule.core.jobs import claim_next_job

        claimed = claim_next_job(db, worker_id="dead-worker")
        assert claimed is not None
        # make it look stale
        assert claimed.heartbeat_at is not None
        assert claimed.locked_at is not None
        claimed.heartbeat_at = claimed.heartbeat_at.replace(year=2000)
        claimed.locked_at = claimed.locked_at.replace(year=2000)
        db.commit()
    with OrmSession(get_engine()) as db:
        n = reclaim_stale_jobs(db, stale_seconds=1)
        db.commit()
        assert n == 1
    with OrmSession(get_engine()) as db:
        j = get_job_or_404(db, job_id)
        assert j.status == "queued"
        assert j.attempts == 1  # was incremented by claim
        assert "stale" in (j.error or "")


@requires_live_db
def test_jobs_api_rbac_and_cancel_semantics(client: TestClient) -> None:
    admin_id = _create_user("admin@example.com", "admin")
    analyst_id = _create_user("analyst@example.com", "analyst")
    ess_id = _create_user("ess@example.com", "ess")
    _ = admin_id, analyst_id, ess_id

    # create jobs
    with OrmSession(get_engine()) as db:
        import_job = enqueue_job(db, kind="import.validate", payload={}, created_by=analyst_id)
        # need to register kind
        db.rollback()
    # register kinds for enqueue
    register_handler("import.validate", lambda ctx, job: {"ok": True})
    register_handler("backup.nightly", lambda ctx, job: {"ok": True})
    with OrmSession(get_engine()) as db:
        import_job = enqueue_job(db, kind="import.validate", payload={}, created_by=analyst_id)
        backup_job = enqueue_job(db, kind="backup.nightly", payload={}, created_by=admin_id)
        db.commit()
        import_id = import_job.id
        backup_id = backup_job.id

    # ESS denied
    _login(client, "ess@example.com")
    resp = client.get(f"/api/v1/jobs/{import_id}")
    assert resp.status_code == 403

    # Analyst can read allowed kind
    _login(client, "analyst@example.com")
    resp = client.get(f"/api/v1/jobs/{import_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["kind"] == "import.validate"
    assert body["status"] == "queued"

    # Analyst cannot see admin-only kind (404 hidden)
    resp = client.get(f"/api/v1/jobs/{backup_id}")
    assert resp.status_code == 404

    # Cancel requires CSRF
    resp = client.post(f"/api/v1/jobs/{import_id}/cancel")
    assert resp.status_code == 403

    # Cancel with CSRF works
    token = _csrf(client)
    resp = client.post(f"/api/v1/jobs/{import_id}/cancel", headers={"X-CSRF-Token": token})
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"

    # Idempotent cancel
    resp = client.post(f"/api/v1/jobs/{import_id}/cancel", headers={"X-CSRF-Token": token})
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"

    # invalid transition for succeeded
    with OrmSession(get_engine()) as db:
        j = get_job_or_404(db, backup_id)
        j.status = "succeeded"
        db.commit()
    _login(client, "admin@example.com")
    token = _csrf(client)
    resp = client.post(f"/api/v1/jobs/{backup_id}/cancel", headers={"X-CSRF-Token": token})
    assert resp.status_code == 409
    assert resp.json()["code"] == "invalid_transition"

    # audit recorded
    with OrmSession(get_engine()) as db:
        audits = list(db.scalars(select(AuditLog).where(AuditLog.action == "job.cancel")).all())
        assert len(audits) >= 1
        assert audits[0].resource_type == "job"
