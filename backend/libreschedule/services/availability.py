# SPDX-License-Identifier: Apache-2.0
"""Availability validation and overlap rules (B08)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.errors import ProblemError
from libreschedule.models.availability import AvailabilityOverride, AvailabilityRule, RuleKind
from libreschedule.models.workforce import Employee


def validate_rule_kind(value: str) -> RuleKind:
    try:
        return RuleKind(value)
    except ValueError:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"Invalid kind: {value}",
            errors=[{"field": "kind", "code": "invalid_kind"}],
        ) from None


def validate_weekday(value: int) -> int:
    if value < 1 or value > 7:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="weekday must be between 1 (Mon) and 7 (Sun)",
            errors=[{"field": "weekday", "code": "invalid_weekday"}],
        )
    return value


def validate_window(
    *, start_time: time | None, end_time: time | None, field_prefix: str = ""
) -> None:
    if (start_time is None) != (end_time is None):
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="start_time and end_time must both be set or both be null",
            errors=[{"field": f"{field_prefix}start_time", "code": "invalid_time_window"}],
        )
    if start_time is not None and end_time is not None and start_time >= end_time:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="start_time must be before end_time",
            errors=[{"field": f"{field_prefix}start_time", "code": "invalid_time_window"}],
        )


def ensure_employee(db: OrmSession, employee_id: int) -> Employee:
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise ProblemError(status=404, code="not_found", detail="Employee not found.")
    return emp


def _windows_overlap(
    a_start: time | None, a_end: time | None, b_start: time | None, b_end: time | None
) -> bool:
    # Full-day (null,null) overlaps anything.
    if a_start is None or a_end is None or b_start is None or b_end is None:
        return True
    # Overlap unless disjoint.
    return not (a_end <= b_start or b_end <= a_start)


def _is_exact_window(
    a_start: time | None, a_end: time | None, b_start: time | None, b_end: time | None
) -> bool:
    return a_start == b_start and a_end == b_end


@dataclass(frozen=True)
class Overlap:
    rule_id: int
    weekday: int
    kind: str
    start_time: time | None
    end_time: time | None


def find_overlapping_rule(
    *,
    db: OrmSession,
    employee_id: int,
    weekday: int,
    kind: RuleKind,
    start_time: time | None,
    end_time: time | None,
    exclude_rule_id: int | None = None,
) -> Overlap | None:
    stmt = select(AvailabilityRule).where(
        AvailabilityRule.employee_id == employee_id,
        AvailabilityRule.weekday == weekday,
        AvailabilityRule.kind == kind,
    )
    if exclude_rule_id is not None:
        stmt = stmt.where(AvailabilityRule.id != exclude_rule_id)
    # Coarse prefilter: can't prefilter time easily with nulls; small per-employee set.
    for row in db.scalars(stmt):
        if _windows_overlap(start_time, end_time, row.start_time, row.end_time):
            return Overlap(
                rule_id=row.id,
                weekday=row.weekday,
                kind=row.kind.value,
                start_time=row.start_time,
                end_time=row.end_time,
            )
    return None


def validate_rule_no_overlap(
    *,
    db: OrmSession,
    employee_id: int,
    weekday: int,
    kind: RuleKind,
    start_time: time | None,
    end_time: time | None,
    exclude_rule_id: int | None = None,
) -> None:
    overlap = find_overlapping_rule(
        db=db,
        employee_id=employee_id,
        weekday=weekday,
        kind=kind,
        start_time=start_time,
        end_time=end_time,
        exclude_rule_id=exclude_rule_id,
    )
    if overlap is None:
        return
    if _is_exact_window(start_time, end_time, overlap.start_time, overlap.end_time):
        raise ProblemError(
            status=409,
            code="conflict",
            detail="Availability rule already exists",
            errors=[{"field": "start_time", "code": "conflict"}],
        )
    raise ProblemError(
        status=409,
        code="overlap",
        detail="Availability rule overlaps an existing same-day window",
        errors=[
            {
                "field": "start_time",
                "code": "overlap",
                "conflicting_rule_id": overlap.rule_id,
                "conflicting_start_time": overlap.start_time.isoformat()
                if overlap.start_time
                else None,
                "conflicting_end_time": overlap.end_time.isoformat() if overlap.end_time else None,
            }
        ],
    )


def validate_override_no_overlap(
    *,
    db: OrmSession,
    employee_id: int,
    override_date: date,
    kind: RuleKind,
    start_time: time | None,
    end_time: time | None,
    exclude_override_id: int | None = None,
) -> None:
    # Uniqueness is (employee_id, date, kind) so at most one same-kind override exists.
    stmt = select(AvailabilityOverride).where(
        AvailabilityOverride.employee_id == employee_id,
        AvailabilityOverride.date == override_date,
        AvailabilityOverride.kind == kind,
    )
    if exclude_override_id is not None:
        stmt = stmt.where(AvailabilityOverride.id != exclude_override_id)
    row = db.scalar(stmt)
    if row is None:
        return
    # Same kind on same date exists - treat as conflict (exact unique key).
    raise ProblemError(
        status=409,
        code="conflict",
        detail="Availability override already exists for this date and kind",
        errors=[
            {
                "field": "date",
                "code": "conflict",
                "conflicting_override_id": row.id,
            }
        ],
    )


@dataclass(frozen=True)
class EffectiveWindow:
    kind: str
    start_time: time | None
    end_time: time | None
    source: str  # "override" | "rule"
    note: str | None = None


def resolve_effective_availability(
    *, db: OrmSession, employee_id: int, on_date: date
) -> list[EffectiveWindow]:
    """Resolve effective availability for an employee on a date.

    Date override(s) take precedence over weekday rules. No rules/override => empty list
    meaning "no preference" (available for scheduling). Deterministic ordering.
    """
    overrides = list(
        db.scalars(
            select(AvailabilityOverride)
            .where(
                AvailabilityOverride.employee_id == employee_id,
                AvailabilityOverride.date == on_date,
            )
            .order_by(
                AvailabilityOverride.kind.asc(), AvailabilityOverride.start_time.asc().nullsfirst()
            )
        )
    )
    if overrides:
        return [
            EffectiveWindow(
                kind=o.kind.value,
                start_time=o.start_time,
                end_time=o.end_time,
                source="override",
                note=o.note,
            )
            for o in overrides
        ]

    weekday = on_date.isoweekday()  # 1=Mon..7=Sun
    rules = list(
        db.scalars(
            select(AvailabilityRule)
            .where(AvailabilityRule.employee_id == employee_id, AvailabilityRule.weekday == weekday)
            .order_by(AvailabilityRule.kind.asc(), AvailabilityRule.start_time.asc().nullsfirst())
        )
    )
    return [
        EffectiveWindow(
            kind=r.kind.value,
            start_time=r.start_time,
            end_time=r.end_time,
            source="rule",
            note=None,
        )
        for r in rules
    ]
