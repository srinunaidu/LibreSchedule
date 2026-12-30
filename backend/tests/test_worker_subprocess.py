# SPDX-License-Identifier: Apache-2.0
"""B04 subprocess worker integration tests (AC-B04-5/9)."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterator

import pytest
from libreschedule.core.jobs import (
    clear_registry,
    enqueue_job,
    get_job_or_404,
    register_builtin_handlers,
)
from libreschedule.db import get_engine
from sqlalchemy import text
from sqlalchemy.orm import Session as OrmSession

pytestmark = pytest.mark.integration

requires_live_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="DATABASE_URL not set; skipping live PostgreSQL integration test",
)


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


def _worker_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "WORKER_POLL_SECONDS": "0.2",
            "JOB_HEARTBEAT_SECONDS": "1",
            "JOB_STALE_SECONDS": "2",
            "JOB_CANCEL_GRACE_SECONDS": "15",
        }
    )
    return env


@requires_live_db
def test_subprocess_worker_processes_job() -> None:
    with OrmSession(get_engine()) as db:
        job = enqueue_job(db, kind="test.sleep", payload={"steps": 1, "seconds": 0.01})
        db.commit()
        job_id = job.id

    proc = subprocess.Popen(
        [sys.executable, "-m", "libreschedule.worker"],
        env=_worker_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.time() + 30
        status = None
        while time.time() < deadline:
            with OrmSession(get_engine()) as db:
                j = get_job_or_404(db, job_id)
                status = j.status
                if status == "succeeded":
                    break
            time.sleep(0.2)
        assert status == "succeeded"
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
            proc.wait(timeout=5)


@requires_live_db
def test_killed_worker_job_reclaimed_by_new_worker() -> None:
    # Long-running job
    with OrmSession(get_engine()) as db:
        job = enqueue_job(db, kind="test.sleep", payload={"steps": 200, "seconds": 0.2})
        db.commit()
        job_id = job.id

    proc = subprocess.Popen(
        [sys.executable, "-m", "libreschedule.worker"],
        env=_worker_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        # wait for running
        deadline = time.time() + 20
        while time.time() < deadline:
            with OrmSession(get_engine()) as db:
                j = get_job_or_404(db, job_id)
                if j.status == "running":
                    break
            time.sleep(0.1)
        with OrmSession(get_engine()) as db:
            assert get_job_or_404(db, job_id).status == "running"
        # kill hard
        proc.kill()
        proc.wait(timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)

    # Start a new worker; it should reclaim stale (stale_seconds=2) and finish.
    proc2 = subprocess.Popen(
        [sys.executable, "-m", "libreschedule.worker"],
        env=_worker_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.time() + 60
        status = None
        while time.time() < deadline:
            with OrmSession(get_engine()) as db:
                j = get_job_or_404(db, job_id)
                status = j.status
                if status in {"succeeded", "failed", "cancelled"}:
                    break
            time.sleep(0.2)
        # It should recover (reclaimed and then executed) within the window.
        assert status == "succeeded"
    finally:
        proc2.send_signal(signal.SIGTERM)
        try:
            proc2.wait(timeout=10)
        except Exception:
            proc2.kill()
            proc2.wait(timeout=5)
