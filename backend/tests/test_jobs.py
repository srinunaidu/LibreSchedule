# SPDX-License-Identifier: Apache-2.0
"""B04 unit tests (no DB)."""

from __future__ import annotations

from libreschedule.core.jobs import (
    analyst_can_access_kind,
    backoff_seconds,
    can_read_job,
    clear_registry,
    is_registered_kind,
    register_builtin_handlers,
    sanitize_error,
)
from libreschedule.models import Job, JobStatus


def setup_function() -> None:
    clear_registry()


def teardown_function() -> None:
    clear_registry()


def test_backoff_bounds_and_jitter() -> None:
    for attempts in range(1, 10):
        for _ in range(20):
            v = backoff_seconds(attempts)
            raw = min(300.0, 5.0 * (2 ** attempts))
            assert raw * 0.8 <= v <= raw * 1.2


def test_backoff_capped_at_300() -> None:
    v = backoff_seconds(20)
    assert 240.0 <= v <= 360.0
    # cap base is 300 so max is 360
    assert v <= 360.0


def test_sanitize_error_strips_and_caps() -> None:
    assert sanitize_error("  hello\nworld  ") == "hello world"
    assert sanitize_error("") == "error"
    long = "x" * 1000
    assert len(sanitize_error(long)) == 500


def test_registry_register_and_lookup() -> None:
    assert not is_registered_kind("test.sleep")
    register_builtin_handlers()
    assert is_registered_kind("test.sleep")
    # idempotent
    register_builtin_handlers()
    assert is_registered_kind("test.sleep")


def test_analyst_kind_allowlist() -> None:
    for kind in ["import.foo", "forecast.run", "schedule.generate", "solver.run", "org.rebuild"]:
        assert analyst_can_access_kind(kind), kind
    for kind in ["backup.nightly", "system.cleanup", "unknown.task"]:
        assert not analyst_can_access_kind(kind), kind


def test_can_read_job_scope() -> None:
    job = Job(kind="import.csv", status=JobStatus.QUEUED.value, created_by=10)
    assert can_read_job(role_code="admin", user_id=1, job=job)
    assert can_read_job(role_code="analyst", user_id=10, job=job)  # creator
    assert can_read_job(role_code="analyst", user_id=99, job=job)  # allowed kind
    assert not can_read_job(role_code="ess", user_id=10, job=job)

    admin_job = Job(kind="backup.nightly", status=JobStatus.QUEUED.value, created_by=1)
    assert can_read_job(role_code="admin", user_id=2, job=admin_job)
    assert not can_read_job(role_code="analyst", user_id=2, job=admin_job)
    # analyst creator can see their own even if kind odd? owner decision says "jobs they created"
    assert can_read_job(role_code="analyst", user_id=1, job=admin_job)
