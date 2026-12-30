# SPDX-License-Identifier: Apache-2.0
"""Unit tests for B09 time-off pure rules."""

from __future__ import annotations

from datetime import date

import pytest
from libreschedule.errors import ProblemError
from libreschedule.models.time_off import PartialDay, TimeOffStatus
from libreschedule.services.time_off import (
    assert_transition,
    iter_days,
    validate_dates,
)


def test_iter_days_inclusive() -> None:
    assert iter_days(date(2026, 1, 1), date(2026, 1, 3)) == [
        date(2026, 1, 1),
        date(2026, 1, 2),
        date(2026, 1, 3),
    ]


def test_validate_dates_rejects_end_before_start() -> None:
    with pytest.raises(ProblemError) as exc:
        validate_dates(
            start_date=date(2026, 1, 5),
            end_date=date(2026, 1, 4),
            partial_day=PartialDay.FULL,
        )
    assert exc.value.code == "validation_error"


def test_validate_dates_rejects_partial_multi_day() -> None:
    with pytest.raises(ProblemError) as exc:
        validate_dates(
            start_date=date(2026, 1, 5),
            end_date=date(2026, 1, 6),
            partial_day=PartialDay.AM,
        )
    assert exc.value.code == "validation_error"
    errors = exc.value.errors
    assert errors is not None
    assert errors[0]["code"] == "partial_day_single_date_only"


def test_validate_dates_allows_partial_single_day() -> None:
    validate_dates(
        start_date=date(2026, 1, 5),
        end_date=date(2026, 1, 5),
        partial_day=PartialDay.PM,
    )


@pytest.mark.parametrize(
    ("current", "target", "ok"),
    [
        (TimeOffStatus.SUBMITTED, TimeOffStatus.APPROVED, True),
        (TimeOffStatus.SUBMITTED, TimeOffStatus.DECLINED, True),
        (TimeOffStatus.SUBMITTED, TimeOffStatus.CANCELLED, True),
        (TimeOffStatus.APPROVED, TimeOffStatus.CANCELLED, True),
        (TimeOffStatus.APPROVED, TimeOffStatus.APPROVED, False),
        (TimeOffStatus.APPROVED, TimeOffStatus.DECLINED, False),
        (TimeOffStatus.DECLINED, TimeOffStatus.APPROVED, False),
        (TimeOffStatus.DECLINED, TimeOffStatus.CANCELLED, False),
        (TimeOffStatus.CANCELLED, TimeOffStatus.APPROVED, False),
        (TimeOffStatus.SUBMITTED, TimeOffStatus.SUBMITTED, False),
    ],
)
def test_transition_matrix(current: TimeOffStatus, target: TimeOffStatus, ok: bool) -> None:
    if ok:
        assert_transition(current, target)
    else:
        with pytest.raises(ProblemError) as exc:
            assert_transition(current, target)
        assert exc.value.status == 409
        assert exc.value.code == "invalid_transition"
