# SPDX-License-Identifier: Apache-2.0
"""B05 unit tests: org validation helpers."""

from __future__ import annotations

from datetime import time

import pytest
from libreschedule.errors import ProblemError
from libreschedule.services.org import (
    ensure_same_site,
    validate_shift_block_window,
    validate_shift_template,
    validate_timezone,
)


def test_validate_timezone_accepts_iana() -> None:
    assert validate_timezone("America/New_York") == "America/New_York"
    assert validate_timezone("Europe/Berlin") == "Europe/Berlin"
    assert validate_timezone("UTC") == "UTC"


def test_validate_timezone_rejects_unknown() -> None:
    with pytest.raises(ProblemError) as exc:
        validate_timezone("Mars/Olympus_Mons")
    assert exc.value.status == 422
    assert exc.value.code == "validation_error"


def test_shift_template_non_midnight_ok() -> None:
    # 09:00-17:00 = 480 min span, minus 30 min break => 450
    validate_shift_template(
        start_time=time(9, 0),
        end_time=time(17, 0),
        duration_minutes=450,
        break_minutes=30,
        crosses_midnight=False,
    )


def test_shift_template_non_midnight_end_before_start_rejected() -> None:
    with pytest.raises(ProblemError) as exc:
        validate_shift_template(
            start_time=time(17, 0),
            end_time=time(9, 0),
            duration_minutes=480,
            break_minutes=30,
            crosses_midnight=False,
        )
    assert exc.value.code == "validation_error"


def test_shift_template_duration_mismatch() -> None:
    with pytest.raises(ProblemError) as exc:
        validate_shift_template(
            start_time=time(9, 0),
            end_time=time(17, 0),
            duration_minutes=479,
            break_minutes=30,
            crosses_midnight=False,
        )
    assert "duration_mismatch" in str(exc.value.errors)


def test_shift_template_overnight_ok() -> None:
    # 22:00 -> 06:00 = 8h span, 30 min break => 450
    validate_shift_template(
        start_time=time(22, 0),
        end_time=time(6, 0),
        duration_minutes=450,
        break_minutes=30,
        crosses_midnight=True,
    )


def test_shift_template_overnight_mismatch() -> None:
    with pytest.raises(ProblemError):
        validate_shift_template(
            start_time=time(22, 0),
            end_time=time(6, 0),
            duration_minutes=481,
            break_minutes=0,
            crosses_midnight=True,
        )


def test_shift_template_break_bounds() -> None:
    with pytest.raises(ProblemError):
        validate_shift_template(
            start_time=time(9, 0),
            end_time=time(10, 0),
            duration_minutes=60,
            break_minutes=60,
            crosses_midnight=False,
        )
    with pytest.raises(ProblemError):
        validate_shift_template(
            start_time=time(9, 0),
            end_time=time(10, 0),
            duration_minutes=60,
            break_minutes=-1,
            crosses_midnight=False,
        )


def test_shift_template_duration_bounds() -> None:
    with pytest.raises(ProblemError):
        validate_shift_template(
            start_time=time(9, 0),
            end_time=time(9, 1),
            duration_minutes=0,
            break_minutes=0,
            crosses_midnight=False,
        )
    with pytest.raises(ProblemError):
        validate_shift_template(
            start_time=time(0, 0),
            end_time=time(0, 0),
            duration_minutes=1441,
            break_minutes=0,
            crosses_midnight=True,
        )


def test_shift_template_24h_edge() -> None:
    # full day: 00:00 -> 00:00 crossing is 24h span
    validate_shift_template(
        start_time=time(0, 0),
        end_time=time(0, 0),
        duration_minutes=1440,
        break_minutes=0,
        crosses_midnight=True,
    )


def test_shift_block_window_allows_midnight_crossing() -> None:
    validate_shift_block_window(window_start=time(22, 0), window_end=time(6, 0))  # crosses midnight


def test_shift_block_window_rejects_zero_length() -> None:
    with pytest.raises(ProblemError):
        validate_shift_block_window(window_start=time(9, 0), window_end=time(9, 0))


def test_ensure_same_site() -> None:
    ensure_same_site(resource_site_id=1, expected_site_id=1, field="shift_block_id")
    with pytest.raises(ProblemError) as exc:
        ensure_same_site(resource_site_id=2, expected_site_id=1, field="shift_block_id")
    assert exc.value.code == "site_mismatch"
