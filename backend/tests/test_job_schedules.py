# SPDX-License-Identifier: Apache-2.0
"""V06-S5 job schedule unit tests (no DB)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from libreschedule.errors import ProblemError
from libreschedule.models import JobSchedule
from libreschedule.services.job_schedules import (
    SCHEDULE_KINDS,
    compute_next_run,
    next_cron_run,
    next_interval_run,
    validate_schedule_fields,
)


def test_schedule_kind_allowlist() -> None:
    assert {"forecast.run", "demand.generate", "reports.export"}.issubset(SCHEDULE_KINDS)
    with pytest.raises(ProblemError) as exc:
        validate_schedule_fields(
            kind="backup.create",
            schedule_type="interval",
            cron_expr=None,
            interval_minutes=60,
            timezone="UTC",
            misfire_policy="skip",
        )
    assert exc.value.status == 422


def test_invalid_cron_and_timezone_rejected() -> None:
    with pytest.raises(ProblemError):
        validate_schedule_fields(
            kind="forecast.run",
            schedule_type="cron",
            cron_expr="not a cron",
            interval_minutes=None,
            timezone="UTC",
            misfire_policy="skip",
        )
    with pytest.raises(ProblemError):
        validate_schedule_fields(
            kind="forecast.run",
            schedule_type="cron",
            cron_expr="0 2 * * *",
            interval_minutes=None,
            timezone="Mars/Olympus",
            misfire_policy="skip",
        )


def test_interval_next_run_is_deterministic() -> None:
    after = datetime(2026, 1, 2, 10, 0, tzinfo=UTC)
    assert next_interval_run(30, after=after) == datetime(2026, 1, 2, 10, 30, tzinfo=UTC)
    assert next_interval_run(30, after=after) == datetime(2026, 1, 2, 10, 30, tzinfo=UTC)


def test_cron_next_run_is_deterministic() -> None:
    # 02:00 UTC daily
    after = datetime(2026, 1, 2, 1, 59, tzinfo=UTC)
    n1 = next_cron_run("0 2 * * *", "UTC", after=after)
    n2 = next_cron_run("0 2 * * *", "UTC", after=after)
    assert n1 == n2 == datetime(2026, 1, 2, 2, 0, tzinfo=UTC)


def test_compute_next_run_interval() -> None:
    sched = JobSchedule(
        name="t",
        kind="forecast.run",
        schedule_type="interval",
        interval_minutes=15,
        cron_expr=None,
        timezone="UTC",
        misfire_policy="skip",
    )

    after = datetime(2026, 1, 2, 0, 0, tzinfo=UTC)
    assert compute_next_run(sched, after=after) == datetime(2026, 1, 2, 0, 15, tzinfo=UTC)
