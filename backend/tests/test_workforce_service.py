# SPDX-License-Identifier: Apache-2.0
"""B06 unit tests for workforce validation rules."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from libreschedule.errors import ProblemError
from libreschedule.services.workforce import (
    _ranges_overlap,
    validate_employee_hours,
    validate_employment_status,
)


def test_hours_bounds_ok() -> None:
    validate_employee_hours(contracted=Decimal("40"), maximum=Decimal("40"))
    validate_employee_hours(contracted=Decimal("1"), maximum=Decimal("168"))


@pytest.mark.parametrize(
    "contracted,maximum",
    [
        (Decimal("0"), Decimal("40")),
        (Decimal("-1"), Decimal("40")),
        (Decimal("41"), Decimal("40")),
        (Decimal("40"), Decimal("169")),
    ],
)
def test_hours_bounds_reject(contracted: Decimal, maximum: Decimal) -> None:
    with pytest.raises(ProblemError) as ei:
        validate_employee_hours(contracted=contracted, maximum=maximum)
    assert ei.value.code == "validation_error"


def test_employment_status_validation() -> None:
    assert validate_employment_status("active").value == "active"
    with pytest.raises(ProblemError) as ei:
        validate_employment_status("bogus")
    assert ei.value.code == "validation_error"


def test_ranges_overlap_inclusive_and_open_ended() -> None:
    # touching is overlap (inclusive)
    assert _ranges_overlap(
        date(2026, 1, 1), date(2026, 1, 10), date(2026, 1, 10), date(2026, 1, 20)
    )
    # disjoint
    assert not _ranges_overlap(
        date(2026, 1, 1), date(2026, 1, 9), date(2026, 1, 10), date(2026, 1, 20)
    )
    # open-ended overlaps future
    assert _ranges_overlap(date(2026, 1, 1), None, date(2027, 1, 1), date(2027, 2, 1))
    # contained
    assert _ranges_overlap(
        date(2026, 1, 1), date(2026, 12, 31), date(2026, 6, 1), date(2026, 6, 30)
    )
    # new ends before existing starts
    assert not _ranges_overlap(date(2026, 1, 1), date(2026, 1, 31), date(2026, 2, 1), None)
