# SPDX-License-Identifier: Apache-2.0
"""Org configuration validation and helpers (B05)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from libreschedule.errors import ProblemError


def validate_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"Invalid IANA timezone: {value}",
            errors=[
                {
                    "field": "timezone",
                    "code": "invalid_timezone",
                    "message": "Unknown IANA timezone",
                }
            ],
        ) from None
    return value


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def validate_shift_template(
    *,
    start_time: time,
    end_time: time,
    duration_minutes: int,
    break_minutes: int,
    crosses_midnight: bool,
) -> None:
    if duration_minutes <= 0 or duration_minutes > 1440:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="duration_minutes must be between 1 and 1440",
            errors=[{"field": "duration_minutes", "code": "invalid_duration"}],
        )
    if break_minutes < 0 or break_minutes >= duration_minutes:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="break_minutes must be >= 0 and < duration_minutes",
            errors=[{"field": "break_minutes", "code": "invalid_break"}],
        )

    start_m = _minutes(start_time)
    end_m = _minutes(end_time)
    if not crosses_midnight:
        if end_m <= start_m:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="end_time must be after start_time when crosses_midnight is false",
                errors=[{"field": "end_time", "code": "end_before_start"}],
            )
        span = end_m - start_m
    else:
        # overnight span: end is next day
        span = (24 * 60 - start_m) + end_m
        if span <= 0 or span > 24 * 60:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Invalid overnight shift span",
                errors=[{"field": "duration_minutes", "code": "invalid_overnight_span"}],
            )
    expected = span - break_minutes
    if duration_minutes != expected:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"duration_minutes must equal shift span minus break ({expected})",
            errors=[
                {
                    "field": "duration_minutes",
                    "code": "duration_mismatch",
                    "message": f"Expected {expected}",
                }
            ],
        )


def validate_shift_block_window(*, window_start: time, window_end: time) -> None:
    # Owner decision 2: window_end <= window_start is allowed (crosses midnight).
    # No extra flag. Only reject degenerate zero-length same-time? A 00:00-00:00 would be ambiguous.
    if window_start == window_end:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="window_start and window_end must not be identical",
            errors=[{"field": "window_end", "code": "zero_length_window"}],
        )


def ensure_same_site(*, resource_site_id: int, expected_site_id: int, field: str) -> None:
    if resource_site_id != expected_site_id:
        raise ProblemError(
            status=422,
            code="site_mismatch",
            detail=f"{field} belongs to a different site",
            errors=[{"field": field, "code": "site_mismatch"}],
        )


def local_date_for(utc_dt: datetime, tz_name: str) -> date:
    """Resolve a UTC instant to the site's local date (AC-24)."""
    return utc_dt.astimezone(ZoneInfo(tz_name)).date()


def week_start_monday(local_d: date) -> date:
    """Monday 00:00 site-local week boundary (ISO week, foundation §9/AC-24)."""
    return local_d - timedelta(days=local_d.weekday())
