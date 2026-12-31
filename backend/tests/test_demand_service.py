# SPDX-License-Identifier: Apache-2.0
"""B14 unit tests: demand validation helpers."""

from __future__ import annotations

from datetime import date

import pytest
from libreschedule.errors import ProblemError
from libreschedule.services.demand import (
    DemandGrain,
    retention_cutoff,
    validate_headcount,
    validate_no_duplicate_grains,
)


def test_validate_headcount_bounds() -> None:
    validate_headcount(0)
    validate_headcount(1000)
    with pytest.raises(ProblemError) as exc:
        validate_headcount(-1)
    assert exc.value.status == 422
    with pytest.raises(ProblemError) as exc2:
        validate_headcount(1001)
    assert exc2.value.status == 422


def test_validate_no_duplicate_grains() -> None:
    grains = [
        DemandGrain(
            team_id=1,
            job_role_id=2,
            shift_block_id=3,
            date=date(2026, 1, 5),
            required_headcount=1,
        ),
        DemandGrain(
            team_id=1,
            job_role_id=2,
            shift_block_id=3,
            date=date(2026, 1, 5),
            required_headcount=2,
        ),
    ]
    with pytest.raises(ProblemError) as exc:
        validate_no_duplicate_grains(grains)
    assert exc.value.status == 422
    assert exc.value.code == "validation_error"


def test_retention_cutoff_three_years() -> None:
    assert retention_cutoff(today=date(2026, 12, 31)) == date(2023, 12, 31)
