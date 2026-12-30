# SPDX-License-Identifier: Apache-2.0
"""AC-24: DST/timezone fixtures (foundation)."""

from __future__ import annotations

from datetime import UTC, datetime

from libreschedule.services.org import local_date_for, validate_timezone, week_start_monday


def test_ac24_timezone_validation_accepts_iana() -> None:
    validate_timezone("America/New_York")
    validate_timezone("Europe/Berlin")


def test_ac24_new_york_spring_forward() -> None:
    # 2026-03-08 spring forward: 02:00 jumps to 03:00 local.
    # 06:59 UTC is 01:59 EST (before), 07:01 UTC is 03:01 EDT (after).
    before = datetime(2026, 3, 8, 6, 59, tzinfo=UTC)
    after = datetime(2026, 3, 8, 7, 1, tzinfo=UTC)
    assert local_date_for(before, "America/New_York").isoformat() == "2026-03-08"
    assert local_date_for(after, "America/New_York").isoformat() == "2026-03-08"
    # Week boundary: 2026-03-08 is a Sunday -> Monday start is 2026-03-02
    assert week_start_monday(local_date_for(before, "America/New_York")).isoformat() == "2026-03-02"


def test_ac24_new_york_fall_back() -> None:
    # 2026-11-01 fall back: 02:00 repeats. 05:30 UTC=01:30 EDT, 06:30 UTC=01:30 EST.
    before = datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    after = datetime(2026, 11, 1, 6, 30, tzinfo=UTC)
    d_before = local_date_for(before, "America/New_York")
    d_after = local_date_for(after, "America/New_York")
    assert d_before.isoformat() == "2026-11-01"
    assert d_after.isoformat() == "2026-11-01"
    # Monday week start for Sunday 2026-11-01 is 2026-10-26
    assert week_start_monday(d_after).isoformat() == "2026-10-26"


def test_ac24_berlin_spring_forward() -> None:
    # 2026-03-29 spring forward in Europe/Berlin (CET->CEST at 02:00 -> 03:00).
    before = datetime(2026, 3, 29, 0, 59, tzinfo=UTC)  # 01:59 CET
    after = datetime(2026, 3, 29, 1, 1, tzinfo=UTC)  # 03:01 CEST
    assert local_date_for(before, "Europe/Berlin").isoformat() == "2026-03-29"
    assert local_date_for(after, "Europe/Berlin").isoformat() == "2026-03-29"
    # 2026-03-29 is Sunday -> week start Monday 2026-03-23
    assert week_start_monday(local_date_for(after, "Europe/Berlin")).isoformat() == "2026-03-23"


def test_ac24_berlin_fall_back() -> None:
    # 2026-10-25 fall back (CEST->CET at 03:00 -> 02:00).
    before = datetime(2026, 10, 25, 0, 30, tzinfo=UTC)  # 02:30 CEST
    after = datetime(2026, 10, 25, 1, 30, tzinfo=UTC)  # 02:30 CET
    assert local_date_for(before, "Europe/Berlin").isoformat() == "2026-10-25"
    assert local_date_for(after, "Europe/Berlin").isoformat() == "2026-10-25"
    assert week_start_monday(local_date_for(after, "Europe/Berlin")).isoformat() == "2026-10-19"
