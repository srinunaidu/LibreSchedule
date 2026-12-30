# SPDX-License-Identifier: Apache-2.0
"""Workforce validation and overlap rules (B06)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.errors import ProblemError
from libreschedule.models.org import ShiftPattern, Team
from libreschedule.models.workforce import Employee, EmploymentStatus, PatternAssignment

MAX_HOURS = Decimal("168.00")


def _dec(v: Decimal | float | int | str) -> Decimal:
    return Decimal(str(v))


def validate_employee_hours(
    *, contracted: Decimal | float | int | str, maximum: Decimal | float | int | str
) -> None:
    c = _dec(contracted)
    m = _dec(maximum)
    if not (Decimal("0") < c <= m <= MAX_HOURS):
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="contracted_hours_per_week must be > 0 and <= max_hours_per_week <= 168",
            errors=[{"field": "contracted_hours_per_week", "code": "invalid_hours_bounds"}],
        )


def validate_employment_status(value: str) -> EmploymentStatus:
    try:
        return EmploymentStatus(value)
    except ValueError:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"Invalid employment_status: {value}",
            errors=[{"field": "employment_status", "code": "invalid_status"}],
        ) from None


def ensure_team_site(*, db: OrmSession, team_id: int | None, site_id: int) -> Team | None:
    if team_id is None:
        return None
    team = db.get(Team, team_id)
    if team is None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Unknown team_id",
            errors=[{"field": "team_id", "code": "unknown_reference"}],
        )
    if team.site_id != site_id:
        raise ProblemError(
            status=422,
            code="site_mismatch",
            detail="team belongs to a different site",
            errors=[{"field": "team_id", "code": "site_mismatch"}],
        )
    return team


def ensure_employee_refs(
    *, db: OrmSession, site_id: int, team_id: int | None, job_role_id: int
) -> None:
    from libreschedule.models.org import JobRole, Site

    site = db.get(Site, site_id)
    if site is None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Unknown site_id",
            errors=[{"field": "site_id", "code": "unknown_reference"}],
        )
    role = db.get(JobRole, job_role_id)
    if role is None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Unknown job_role_id",
            errors=[{"field": "job_role_id", "code": "unknown_reference"}],
        )
    ensure_team_site(db=db, team_id=team_id, site_id=site_id)


@dataclass(frozen=True)
class Overlap:
    assignment_id: int
    effective_from: date
    effective_to: date | None


def _ranges_overlap(a_from: date, a_to: date | None, b_from: date, b_to: date | None) -> bool:
    # inclusive ranges, None = +infinity
    # overlap if a_from <= b_to and b_from <= a_to
    left_ok = not (a_to is not None and b_from > a_to)
    right_ok = not (b_to is not None and a_from > b_to)
    return left_ok and right_ok


def find_overlapping_assignment(
    *,
    db: OrmSession,
    employee_id: int,
    effective_from: date,
    effective_to: date | None,
    exclude_assignment_id: int | None = None,
) -> Overlap | None:
    stmt = select(PatternAssignment).where(PatternAssignment.employee_id == employee_id)
    if exclude_assignment_id is not None:
        stmt = stmt.where(PatternAssignment.id != exclude_assignment_id)
    # coarse SQL prefilter: overlap candidate when ranges may intersect
    conds = []
    # existing ends before new starts => no overlap
    # so overlap candidate when NOT(existing_to < effective_from)
    conds.append(
        or_(
            PatternAssignment.effective_to.is_(None),
            PatternAssignment.effective_to >= effective_from,
        )
    )
    if effective_to is not None:
        conds.append(PatternAssignment.effective_from <= effective_to)
    stmt = stmt.where(and_(*conds)).order_by(PatternAssignment.effective_from.asc()).limit(1)
    row = db.scalar(stmt)
    if row is None:
        return None
    if _ranges_overlap(effective_from, effective_to, row.effective_from, row.effective_to):
        return Overlap(
            assignment_id=row.id, effective_from=row.effective_from, effective_to=row.effective_to
        )
    return None


def validate_pattern_assignment(
    *,
    db: OrmSession,
    employee: Employee,
    pattern_id: int,
    effective_from: date,
    effective_to: date | None,
    exclude_assignment_id: int | None = None,
) -> ShiftPattern:
    if effective_to is not None and effective_from > effective_to:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="effective_from must be <= effective_to",
            errors=[{"field": "effective_to", "code": "invalid_effective_range"}],
        )
    pattern = db.get(ShiftPattern, pattern_id)
    if pattern is None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Unknown pattern_id",
            errors=[{"field": "pattern_id", "code": "unknown_reference"}],
        )
    if pattern.site_id != employee.site_id:
        raise ProblemError(
            status=422,
            code="site_mismatch",
            detail="pattern belongs to a different site",
            errors=[{"field": "pattern_id", "code": "site_mismatch"}],
        )
    overlap = find_overlapping_assignment(
        db=db,
        employee_id=employee.id,
        effective_from=effective_from,
        effective_to=effective_to,
        exclude_assignment_id=exclude_assignment_id,
    )
    if overlap is not None:
        raise ProblemError(
            status=409,
            code="pattern_assignment_overlap",
            detail="Pattern assignment overlaps an existing assignment",
            errors=[
                {
                    "field": "effective_from",
                    "code": "pattern_assignment_overlap",
                    "conflicting_assignment_id": overlap.assignment_id,
                    "conflicting_effective_from": overlap.effective_from.isoformat(),
                    "conflicting_effective_to": overlap.effective_to.isoformat()
                    if overlap.effective_to
                    else None,
                }
            ],
        )
    return pattern


def ensure_employee(db: OrmSession, employee_id: int) -> Employee:
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise ProblemError(status=404, code="not_found", detail="Employee not found.")
    return emp
