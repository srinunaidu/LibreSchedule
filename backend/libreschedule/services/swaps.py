# SPDX-License-Identifier: Apache-2.0
"""Swap/giveaway/open-shift claim service (B22)."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as OrmSession

from libreschedule.core.audit import write_audit
from libreschedule.core.jobs import JobContext, register_handler
from libreschedule.errors import ProblemError
from libreschedule.models.auth import User
from libreschedule.models.availability import AvailabilityOverride, AvailabilityRule, RuleKind
from libreschedule.models.org import ShiftTemplate
from libreschedule.models.schedule import Schedule, ScheduleAssignment, ScheduleStatus
from libreschedule.models.setting import Setting
from libreschedule.models.swap import SwapKind, SwapRequest, SwapStatus
from libreschedule.models.time_off import PartialDay, TimeOffDay, TimeOffRequest, TimeOffStatus
from libreschedule.models.workforce import Employee, EmployeeSkill
from libreschedule.services.notifications import _employee_user_ids, notify
from libreschedule.services.schedule import (
    get_schedule_or_404,
    new_version_from_published,
    week_end,
)
from libreschedule.services.settings import default_for

logger = logging.getLogger(__name__)

# Terminal/blocked statuses
TERMINAL = {SwapStatus.APPROVED, SwapStatus.DECLINED, SwapStatus.WITHDRAWN, SwapStatus.EXPIRED}


def utcnow() -> datetime:
    return datetime.now(UTC)


def _get_swap_or_404(db: OrmSession, swap_id: int) -> SwapRequest:
    row = db.get(SwapRequest, swap_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Swap request not found.")
    return row


def _get_employee_for_user(db: OrmSession, *, user_id: int) -> Employee:
    # session user must be linked to an active employee

    user = db.get(User, user_id)
    if user is None or user.employee_id is None:
        raise ProblemError(
            status=403, code="forbidden", detail="Session user is not linked to an employee."
        )
    emp = db.get(Employee, int(user.employee_id))
    if emp is None or emp.archived_at is not None:
        raise ProblemError(status=403, code="forbidden", detail="Employee record is not active.")
    return emp


def _swap_expiry_hours(db: OrmSession) -> int:
    # reuse settings pattern; default 48
    row = db.get(Setting, "schedule.defaults")
    value = row.value if row is not None else default_for("schedule.defaults")
    if not isinstance(value, dict):
        value = default_for("schedule.defaults")
    hours = value.get("swap_expiry_hours", 48)
    try:
        h = int(hours)
    except Exception:
        h = 48
    if h < 1:
        h = 48
    if h > 24 * 14:
        h = 24 * 14
    return h


def _compute_expires_at(db: OrmSession, *, assignment_date: date) -> datetime:
    hours = _swap_expiry_hours(db)
    expiry = utcnow() + timedelta(hours=hours)
    # cap before shift start (start of assignment day in UTC as conservative bound)
    shift_cap = datetime.combine(assignment_date, datetime.min.time(), tzinfo=UTC)
    if shift_cap < expiry:
        expiry = shift_cap
    # never in the past by more than a second; if already past, keep as-is (will expire)
    return expiry


def _ensure_published_schedule(schedule: Schedule) -> None:
    if schedule.status != ScheduleStatus.PUBLISHED:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Schedule is not published.",
            errors=[
                {
                    "field": "schedule_id",
                    "code": "not_published",
                    "message": "Swap requests require a published schedule.",
                }
            ],
        )


def _ensure_not_terminal(req: SwapRequest) -> None:
    if req.status in TERMINAL:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Swap request is in a terminal state.",
            errors=[
                {
                    "field": "status",
                    "code": "invalid_transition",
                    "message": f"status is {req.status}",
                }
            ],
        )


def _check_transition(req: SwapRequest, allowed: set[SwapStatus]) -> None:
    if req.status not in allowed:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Invalid swap request transition.",
            errors=[
                {
                    "field": "status",
                    "code": "invalid_transition",
                    "message": f"cannot transition from {req.status}",
                }
            ],
        )


def _load_assignment_or_422(
    db: OrmSession, assignment_id: int, *, label: str
) -> ScheduleAssignment:
    a = db.get(ScheduleAssignment, assignment_id)
    if a is None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"{label} not found.",
            errors=[{"field": label, "code": "invalid", "message": "Assignment not found"}],
        )
    return a


def create_swap_request(
    db: OrmSession,
    *,
    actor_user_id: int,
    requester_assignment_id: int,
    kind: SwapKind,
    target_employee_id: int | None,
    target_assignment_id: int | None,
    reason: str | None,
) -> SwapRequest:
    requester = _get_employee_for_user(db, user_id=actor_user_id)
    requester_assignment = _load_assignment_or_422(
        db, requester_assignment_id, label="requester_assignment_id"
    )
    schedule = get_schedule_or_404(db, requester_assignment.schedule_id)
    _ensure_published_schedule(schedule)

    # session owns requester assignment
    if requester_assignment.employee_id != requester.id:
        raise ProblemError(
            status=403,
            code="forbidden",
            detail="You do not own this assignment.",
        )

    if kind == SwapKind.GIVEAWAY:
        if target_assignment_id is not None:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Giveaway cannot specify target_assignment_id.",
                errors=[
                    {
                        "field": "target_assignment_id",
                        "code": "invalid",
                        "message": "Must be null for giveaway",
                    }
                ],
            )
        # target_employee_id optional (directed giveaway) - allowed
        if target_employee_id == requester.id:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Target employee must differ from requester.",
                errors=[
                    {
                        "field": "target_employee_id",
                        "code": "invalid",
                        "message": "Cannot target self",
                    }
                ],
            )
        target_assignment = None
    else:
        # swap
        if target_employee_id is None or target_assignment_id is None:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Swap requires target_employee_id and target_assignment_id.",
                errors=[
                    {
                        "field": "target_assignment_id",
                        "code": "required",
                        "message": "Required for swap",
                    }
                ],
            )
        if target_employee_id == requester.id:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Target employee must differ from requester.",
                errors=[
                    {
                        "field": "target_employee_id",
                        "code": "invalid",
                        "message": "Cannot target self",
                    }
                ],
            )
        target_assignment = _load_assignment_or_422(
            db, target_assignment_id, label="target_assignment_id"
        )
        if target_assignment.schedule_id != schedule.id:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Target assignment belongs to a different schedule.",
                errors=[
                    {
                        "field": "target_assignment_id",
                        "code": "wrong_schedule",
                        "message": "Must be in same schedule",
                    }
                ],
            )
        if target_assignment.employee_id != target_employee_id:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Target assignment does not belong to target employee.",
                errors=[
                    {
                        "field": "target_assignment_id",
                        "code": "mismatch",
                        "message": "Assignment owner mismatch",
                    }
                ],
            )
        # same site/week context implied by same schedule; ensure target is in same site
        target_emp = db.get(Employee, target_employee_id)
        if target_emp is None or target_emp.site_id != requester.site_id:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Target employee must be in the same site.",
                errors=[
                    {
                        "field": "target_employee_id",
                        "code": "wrong_site",
                        "message": "Target must be same site",
                    }
                ],
            )

    expires_at = _compute_expires_at(db, assignment_date=requester_assignment.date)
    req = SwapRequest(
        schedule_id=schedule.id,
        requester_employee_id=requester.id,
        requester_assignment_id=requester_assignment.id,
        target_employee_id=target_employee_id,
        target_assignment_id=target_assignment.id if target_assignment else None,
        kind=kind,
        status=SwapStatus.OPEN,
        reason=reason,
        expires_at=expires_at,
    )
    db.add(req)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Could not create swap request."
        ) from exc

    _notify_swap(db, req=req, event="swap.create")
    return req


def create_open_shift_claim(
    db: OrmSession, *, actor_user_id: int, assignment_id: int
) -> SwapRequest:
    """Claim a published open-shift assignment (employee_id NULL).

    Creates a giveaway-typed request owned by the claimant and immediately runs
    constraint check -> pending_approval (AC-B22-5/6, Q1 approval required).
    """
    claimant = _get_employee_for_user(db, user_id=actor_user_id)
    assignment = _load_assignment_or_422(db, assignment_id, label="assignment_id")
    schedule = get_schedule_or_404(db, assignment.schedule_id)
    _ensure_published_schedule(schedule)

    if assignment.employee_id is not None:
        raise ProblemError(
            status=409,
            code="assignment_not_open",
            detail="Assignment is not an open shift.",
        )
    # eligibility: same site
    if claimant.site_id != schedule.site_id:
        raise ProblemError(status=403, code="forbidden", detail="Claimant is not in the same site.")

    # prevent duplicate open claim by same claimant for same assignment
    existing = db.scalar(
        select(SwapRequest).where(
            SwapRequest.requester_assignment_id == assignment.id,
            SwapRequest.requester_employee_id == claimant.id,
            SwapRequest.kind == SwapKind.GIVEAWAY,
            SwapRequest.status.in_(
                [SwapStatus.OPEN, SwapStatus.ACCEPTED, SwapStatus.PENDING_APPROVAL]
            ),
        )
    )
    if existing is not None:
        return existing

    expires_at = _compute_expires_at(db, assignment_date=assignment.date)
    req = SwapRequest(
        schedule_id=schedule.id,
        requester_employee_id=claimant.id,
        requester_assignment_id=assignment.id,
        target_employee_id=claimant.id,  # owner decision: record claimant at accept/claim
        target_assignment_id=None,
        kind=SwapKind.GIVEAWAY,
        status=SwapStatus.OPEN,
        reason=None,
        expires_at=expires_at,
    )
    db.add(req)
    db.flush()
    # accept + constraint check -> pending_approval
    req.status = SwapStatus.ACCEPTED
    req.accepted_at = utcnow()
    req.updated_at = utcnow()
    db.flush()
    _run_constraint_check_or_409(db, req)
    req.status = SwapStatus.PENDING_APPROVAL
    req.updated_at = utcnow()
    db.flush()
    _notify_swap(db, req=req, event="swap.claim")
    return req


def list_my_swap_requests(db: OrmSession, *, employee_id: int) -> list[SwapRequest]:
    stmt = (
        select(SwapRequest)
        .where(
            or_(
                SwapRequest.requester_employee_id == employee_id,
                SwapRequest.target_employee_id == employee_id,
            )
        )
        .order_by(SwapRequest.created_at.desc(), SwapRequest.id.desc())
    )
    return list(db.scalars(stmt).all())


def list_swap_requests(
    db: OrmSession,
    *,
    status: SwapStatus | None,
    site_id: int | None,
    week_start: date | None,
    kind: SwapKind | None,
    limit: int,
    offset: int,
) -> tuple[list[SwapRequest], int]:
    stmt = select(SwapRequest).join(Schedule, Schedule.id == SwapRequest.schedule_id)
    count_stmt = (
        select(func.count())
        .select_from(SwapRequest)
        .join(Schedule, Schedule.id == SwapRequest.schedule_id)
    )
    if status is not None:
        stmt = stmt.where(SwapRequest.status == status)
        count_stmt = count_stmt.where(SwapRequest.status == status)
    if site_id is not None:
        stmt = stmt.where(Schedule.site_id == site_id)
        count_stmt = count_stmt.where(Schedule.site_id == site_id)
    if week_start is not None:
        stmt = stmt.where(Schedule.week_start == week_start)
        count_stmt = count_stmt.where(Schedule.week_start == week_start)
    if kind is not None:
        stmt = stmt.where(SwapRequest.kind == kind)
        count_stmt = count_stmt.where(SwapRequest.kind == kind)
    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(SwapRequest.created_at.desc(), SwapRequest.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return rows, total


def withdraw_swap_request(db: OrmSession, *, req: SwapRequest, actor_user_id: int) -> SwapRequest:
    requester = _get_employee_for_user(db, user_id=actor_user_id)
    if req.requester_employee_id != requester.id:
        raise ProblemError(status=403, code="forbidden", detail="Not your swap request.")
    _check_transition(req, {SwapStatus.OPEN})
    req.status = SwapStatus.WITHDRAWN
    req.updated_at = utcnow()
    db.flush()
    _notify_swap(db, req=req, event="swap.withdraw")
    return req


def accept_swap_request(db: OrmSession, *, req: SwapRequest, actor_user_id: int) -> SwapRequest:
    """Target/eligible claimant accepts a swap or giveaway.

    On success moves to PENDING_APPROVAL after constraint check. On constraint
    failure raises 409 and leaves request OPEN (transaction rollback).
    """
    actor = _get_employee_for_user(db, user_id=actor_user_id)
    _check_transition(req, {SwapStatus.OPEN})
    schedule = get_schedule_or_404(db, req.schedule_id)
    _ensure_published_schedule(schedule)

    if req.kind == SwapKind.SWAP:
        if req.target_employee_id != actor.id:
            raise ProblemError(status=403, code="forbidden", detail="Not the target of this swap.")
        # target assignment must still belong to target
        if req.target_assignment_id is None:
            raise ProblemError(status=409, code="invalid_transition", detail="Swap target missing.")
    else:
        # giveaway: directed or open pickup
        if req.target_employee_id is not None and req.target_employee_id != actor.id:
            raise ProblemError(
                status=403,
                code="forbidden",
                detail="This giveaway is directed to another employee.",
            )
        if req.requester_employee_id == actor.id:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Requester cannot claim their own giveaway.",
                errors=[
                    {"field": "actor", "code": "invalid", "message": "Cannot claim own giveaway"}
                ],
            )
        # eligibility: same site
        if actor.site_id != schedule.site_id:
            raise ProblemError(status=403, code="forbidden", detail="Not eligible for this site.")
        # record claimant as target_employee_id (owner decision)
        req.target_employee_id = actor.id

    # eligibility checks (skill/role/conflict) before constraint check
    _check_claim_eligibility(db, req=req, claimant=actor)

    # accept -> constraint check -> pending_approval atomically
    req.status = SwapStatus.ACCEPTED
    req.accepted_at = utcnow()
    req.updated_at = utcnow()
    db.flush()

    _run_constraint_check_or_409(db, req)

    req.status = SwapStatus.PENDING_APPROVAL
    req.updated_at = utcnow()
    db.flush()
    _notify_swap(db, req=req, event="swap.accept")
    return req


def _check_claim_eligibility(db: OrmSession, *, req: SwapRequest, claimant: Employee) -> None:
    """Basic eligibility: active, same site, no conflicting same-day assignment."""
    if claimant.archived_at is not None:
        raise ProblemError(
            status=409, code="swap_constraint_violation", detail="Employee is not active."
        )
    schedule = db.get(Schedule, req.schedule_id)
    if schedule is None or claimant.site_id != schedule.site_id:
        raise ProblemError(
            status=409, code="swap_constraint_violation", detail="Employee not in site."
        )
    # assignment being taken
    assignment = db.get(ScheduleAssignment, req.requester_assignment_id)
    if assignment is None:
        raise ProblemError(status=404, code="not_found", detail="Assignment not found.")

    # Swap: claimant takes requester's assignment and gives up their own.
    # Giveaway/claim: claimant takes requester's assignment.
    # No conflicting same-day assignment on claimant work date (except swap give-up).
    claimant_work_date = assignment.date
    conflict = db.scalar(
        select(ScheduleAssignment.id).where(
            ScheduleAssignment.schedule_id == schedule.id,
            ScheduleAssignment.employee_id == claimant.id,
            ScheduleAssignment.date == claimant_work_date,
            ScheduleAssignment.id != (req.target_assignment_id or -1),
        )
    )
    if conflict is not None:
        raise ProblemError(
            status=409,
            code="swap_constraint_violation",
            detail="Claimant already has an assignment on that date.",
            errors=[
                {
                    "code": "one_shift_per_day",
                    "message": "Conflicting same-day assignment",
                    "employee_id": claimant.id,
                    "date": str(claimant_work_date),
                }
            ],
        )

    # required skill check if configured on shift template
    tmpl = db.get(ShiftTemplate, assignment.shift_template_id)
    if tmpl is not None and tmpl.required_skill_id is not None:
        has = db.scalar(
            select(EmployeeSkill.employee_id).where(
                EmployeeSkill.employee_id == claimant.id,
                EmployeeSkill.skill_id == tmpl.required_skill_id,
            )
        )
        if has is None:
            raise ProblemError(
                status=409,
                code="swap_constraint_violation",
                detail="Claimant is missing required skill.",
                errors=[
                    {
                        "code": "missing_skill",
                        "message": "Required skill missing",
                        "employee_id": claimant.id,
                        "skill_id": tmpl.required_skill_id,
                    }
                ],
            )

    # For swap, also check requester can take target's assignment (skill + no conflict)
    if req.kind == SwapKind.SWAP and req.target_assignment_id is not None:
        target_assignment = db.get(ScheduleAssignment, req.target_assignment_id)
        if target_assignment is not None:
            # requester takes target_assignment.date
            req_conflict = db.scalar(
                select(ScheduleAssignment.id).where(
                    ScheduleAssignment.schedule_id == schedule.id,
                    ScheduleAssignment.employee_id == req.requester_employee_id,
                    ScheduleAssignment.date == target_assignment.date,
                    ScheduleAssignment.id != req.requester_assignment_id,
                )
            )
            if req_conflict is not None:
                raise ProblemError(
                    status=409,
                    code="swap_constraint_violation",
                    detail="Requester already has an assignment on target date.",
                    errors=[
                        {
                            "code": "one_shift_per_day",
                            "message": "Conflicting same-day assignment",
                            "employee_id": req.requester_employee_id,
                            "date": str(target_assignment.date),
                        }
                    ],
                )
            target_tmpl = db.get(ShiftTemplate, target_assignment.shift_template_id)
            if target_tmpl is not None and target_tmpl.required_skill_id is not None:
                has2 = db.scalar(
                    select(EmployeeSkill.employee_id).where(
                        EmployeeSkill.employee_id == req.requester_employee_id,
                        EmployeeSkill.skill_id == target_tmpl.required_skill_id,
                    )
                )
                if has2 is None:
                    raise ProblemError(
                        status=409,
                        code="swap_constraint_violation",
                        detail="Requester is missing required skill for target shift.",
                        errors=[
                            {
                                "code": "missing_skill",
                                "message": "Required skill missing",
                                "employee_id": req.requester_employee_id,
                                "skill_id": target_tmpl.required_skill_id,
                            }
                        ],
                    )


def _time_off_blocks(partial_day: PartialDay, shift_start: int, shift_end: int) -> bool:
    # same semantics as solver: full blocks always; AM blocks early; PM blocks late
    if partial_day == PartialDay.FULL:
        return True
    # AM: blocks shifts starting before 13:00 (heuristic aligned with solver/simple)
    if partial_day == PartialDay.AM:
        return shift_start < 13 * 60
    if partial_day == PartialDay.PM:
        return shift_end > 13 * 60
    return True


def _is_available(
    *,
    weekday_rules: list[AvailabilityRule],
    date_overrides: list[AvailabilityOverride],
    shift_start: int,
    shift_end: int,
) -> bool:
    def covers(ws: int | None, we: int | None) -> bool:
        if ws is None or we is None:
            return True
        return ws <= shift_start and shift_end <= we

    def overlaps(ws: int | None, we: int | None) -> bool:
        if ws is None or we is None:
            return True
        return shift_start < we and ws < shift_end

    if date_overrides:
        for ov in date_overrides:
            if ov.kind == RuleKind.UNAVAILABLE and overlaps(
                _tmin(ov.start_time), _tmin(ov.end_time)
            ):
                return False
        avail_ovs = [ov for ov in date_overrides if ov.kind == RuleKind.AVAILABLE]
        if avail_ovs:
            return any(covers(_tmin(ov.start_time), _tmin(ov.end_time)) for ov in avail_ovs)
        return True
    if not weekday_rules:
        return True
    for r in weekday_rules:
        if r.kind == RuleKind.UNAVAILABLE and overlaps(_tmin(r.start_time), _tmin(r.end_time)):
            return False
    avail_rules = [r for r in weekday_rules if r.kind == RuleKind.AVAILABLE]
    if avail_rules:
        return any(covers(_tmin(r.start_time), _tmin(r.end_time)) for r in avail_rules)
    return True


def _tmin(t: Any) -> int | None:
    if t is None:
        return None
    return int(t.hour) * 60 + int(t.minute)


def _shift_window(tmpl: ShiftTemplate) -> tuple[int, int]:
    start = _tmin(tmpl.start_time) or 0
    end = start + int(tmpl.duration_minutes)
    return start, end


def _paid_minutes(tmpl: ShiftTemplate) -> int:
    return max(0, int(tmpl.duration_minutes) - int(tmpl.break_minutes or 0))


def _load_setting_value(db: OrmSession, key: str) -> dict[str, Any]:
    row = db.get(Setting, key)
    value = row.value if row is not None else default_for(key)
    if not isinstance(value, dict):
        value = default_for(key)
    return dict(value)


def _collect_affected_assignments(
    db: OrmSession, req: SwapRequest
) -> list[tuple[int, ScheduleAssignment, ScheduleAssignment | None]]:
    """Return list of (employee_id, assignment_they_will_work, assignment_they_give_up_or_None)."""
    requester_assignment = db.get(ScheduleAssignment, req.requester_assignment_id)
    if requester_assignment is None:
        raise ProblemError(status=404, code="not_found", detail="Requester assignment not found.")
    out: list[tuple[int, ScheduleAssignment, ScheduleAssignment | None]] = []
    if req.kind == SwapKind.SWAP:
        if req.target_employee_id is None or req.target_assignment_id is None:
            raise ProblemError(status=409, code="invalid_transition", detail="Swap target missing.")
        target_assignment = db.get(ScheduleAssignment, req.target_assignment_id)
        if target_assignment is None:
            raise ProblemError(status=404, code="not_found", detail="Target assignment not found.")
        # target takes requester's assignment, gives up target assignment
        out.append((req.target_employee_id, requester_assignment, target_assignment))
        # requester takes target assignment, gives up requester assignment
        out.append((req.requester_employee_id, target_assignment, requester_assignment))
    else:
        # giveaway/open-shift claim: claimant (target_employee_id) takes requester assignment
        if req.target_employee_id is None:
            raise ProblemError(
                status=409,
                code="invalid_transition",
                detail="No claimant recorded for giveaway.",
            )
        out.append((req.target_employee_id, requester_assignment, None))
    return out


def _run_constraint_check_or_409(db: OrmSession, req: SwapRequest) -> None:
    affected = _collect_affected_assignments(db, req)
    errors: list[dict[str, Any]] = []
    schedule = db.get(Schedule, req.schedule_id)
    if schedule is None:
        raise ProblemError(status=404, code="not_found", detail="Schedule not found.")

    settings = _load_setting_value(db, "schedule.constraints")
    max_consecutive = int(settings.get("max_consecutive_days", 6) or 6)

    for emp_id, will_work, gives_up in affected:
        tmpl = db.get(ShiftTemplate, will_work.shift_template_id)
        if tmpl is None:
            errors.append(
                {
                    "code": "invalid_shift",
                    "message": "Shift template missing",
                    "employee_id": emp_id,
                }
            )
            continue
        shift_start, shift_end = _shift_window(tmpl)

        # availability
        weekday_rules = list(
            db.scalars(
                select(AvailabilityRule).where(
                    AvailabilityRule.employee_id == emp_id,
                    AvailabilityRule.weekday == will_work.date.isoweekday(),
                )
            ).all()
        )
        overrides = list(
            db.scalars(
                select(AvailabilityOverride).where(
                    AvailabilityOverride.employee_id == emp_id,
                    AvailabilityOverride.date == will_work.date,
                )
            ).all()
        )
        if not _is_available(
            weekday_rules=weekday_rules,
            date_overrides=overrides,
            shift_start=shift_start,
            shift_end=shift_end,
        ):
            errors.append(
                {
                    "code": "availability_conflict",
                    "message": "Employee is not available for this shift.",
                    "employee_id": emp_id,
                    "date": str(will_work.date),
                }
            )

        # approved time off
        to_day = db.scalar(
            select(TimeOffDay).where(
                TimeOffDay.employee_id == emp_id,
                TimeOffDay.date == will_work.date,
                TimeOffDay.status == TimeOffStatus.APPROVED,
            )
        )
        if to_day is not None:
            to_req = db.get(TimeOffRequest, to_day.request_id)
            partial = to_req.partial_day if to_req is not None else PartialDay.FULL
            if _time_off_blocks(partial, shift_start, shift_end):
                errors.append(
                    {
                        "code": "time_off_conflict",
                        "message": "Employee has approved time off.",
                        "employee_id": emp_id,
                        "date": str(will_work.date),
                    }
                )

        # overlap / one-shift-per-day (excluding the assignment being given up)
        conflicts = list(
            db.scalars(
                select(ScheduleAssignment).where(
                    ScheduleAssignment.schedule_id == schedule.id,
                    ScheduleAssignment.employee_id == emp_id,
                    ScheduleAssignment.date == will_work.date,
                )
            ).all()
        )
        for c in conflicts:
            if gives_up is not None and c.id == gives_up.id:
                continue
            if (
                c.id == will_work.id
                and req.kind == SwapKind.GIVEAWAY
                and will_work.employee_id is None
            ):
                # open shift being claimed - it's the same row, will be assigned
                continue
            # any other assignment on same day is a conflict
            if c.id == will_work.id:
                continue
            errors.append(
                {
                    "code": "one_shift_per_day",
                    "message": "Employee already has an assignment on that date.",
                    "employee_id": emp_id,
                    "date": str(will_work.date),
                }
            )

        # max hours / week
        emp = db.get(Employee, emp_id)
        max_hours = None
        if emp is not None and emp.max_hours_per_week is not None:
            max_hours = float(emp.max_hours_per_week)
        else:
            # fallback to setting? not specified; skip if unknown
            max_hours = None
        if max_hours is not None:
            week_assignments = list(
                db.scalars(
                    select(ScheduleAssignment).where(
                        ScheduleAssignment.schedule_id == schedule.id,
                        ScheduleAssignment.employee_id == emp_id,
                    )
                ).all()
            )
            total_minutes = 0
            seen_ids: set[int] = set()
            for a in week_assignments:
                if gives_up is not None and a.id == gives_up.id:
                    continue
                if a.id in seen_ids:
                    continue
                seen_ids.add(a.id)
                t = db.get(ShiftTemplate, a.shift_template_id)
                if t is not None:
                    total_minutes += _paid_minutes(t)
            # add the new assignment if not already counted
            if will_work.id not in seen_ids and not (
                gives_up is not None and will_work.id == gives_up.id
            ):
                # open-shift claim: same row (currently unassigned) - count it
                total_minutes += _paid_minutes(tmpl)
            if total_minutes > int(round(max_hours * 60)):
                errors.append(
                    {
                        "code": "max_hours_per_week",
                        "message": "Max weekly hours exceeded.",
                        "employee_id": emp_id,
                        "week_start": str(schedule.week_start),
                    }
                )

        # max consecutive days
        if max_consecutive > 0:
            week_assignments = list(
                db.scalars(
                    select(ScheduleAssignment).where(
                        ScheduleAssignment.schedule_id == schedule.id,
                        ScheduleAssignment.employee_id == emp_id,
                    )
                ).all()
            )
            worked_days = {
                a.date
                for a in week_assignments
                if not (gives_up is not None and a.id == gives_up.id)
            }
            worked_days.add(will_work.date)
            # also consider days outside this schedule? conservative: check within week window
            ws = schedule.week_start
            we = week_end(ws)
            max_streak = 0
            streak = 0
            cur = ws
            while cur <= we:
                if cur in worked_days:
                    streak += 1
                    if streak > max_streak:
                        max_streak = streak
                else:
                    streak = 0
                cur = cur + timedelta(days=1)
            if max_streak > max_consecutive:
                errors.append(
                    {
                        "code": "max_consecutive_days",
                        "message": "Max consecutive days exceeded.",
                        "employee_id": emp_id,
                        "week_start": str(schedule.week_start),
                    }
                )

    if errors:
        raise ProblemError(
            status=409,
            code="swap_constraint_violation",
            detail="Swap violates hard constraints.",
            errors=errors,
        )


def _find_draft_assignment(
    db: OrmSession,
    *,
    draft: Schedule,
    source_assignment: ScheduleAssignment,
    expected_employee_id: int | None,
) -> ScheduleAssignment | None:
    # match by date + shift_template + expected employee; fallback by source assignment attributes
    stmt = select(ScheduleAssignment).where(
        ScheduleAssignment.schedule_id == draft.id,
        ScheduleAssignment.date == source_assignment.date,
        ScheduleAssignment.shift_template_id == source_assignment.shift_template_id,
    )
    if expected_employee_id is None:
        stmt = stmt.where(ScheduleAssignment.employee_id.is_(None))
    else:
        stmt = stmt.where(ScheduleAssignment.employee_id == expected_employee_id)
    rows = list(db.scalars(stmt).all())
    if len(rows) == 1:
        return rows[0]
    # if multiple, try to pick one not already used by matching locked/source? just pick first
    return rows[0] if rows else None


def _apply_swap_to_draft(db: OrmSession, *, req: SwapRequest, draft: Schedule) -> dict[str, Any]:
    """Apply approved swap/giveaway/claim to draft schedule. Returns change summary."""
    summary: dict[str, Any] = {"kind": req.kind, "draft_schedule_id": draft.id, "changes": []}
    requester_assignment = db.get(ScheduleAssignment, req.requester_assignment_id)
    if requester_assignment is None:
        raise ProblemError(status=404, code="not_found", detail="Requester assignment not found.")

    if req.kind == SwapKind.SWAP:
        target_assignment = (
            db.get(ScheduleAssignment, req.target_assignment_id)
            if req.target_assignment_id
            else None
        )
        if target_assignment is None or req.target_employee_id is None:
            raise ProblemError(status=409, code="invalid_transition", detail="Swap target missing.")
        draft_req = _find_draft_assignment(
            db,
            draft=draft,
            source_assignment=requester_assignment,
            expected_employee_id=req.requester_employee_id,
        )
        draft_tgt = _find_draft_assignment(
            db,
            draft=draft,
            source_assignment=target_assignment,
            expected_employee_id=req.target_employee_id,
        )
        if draft_req is None or draft_tgt is None:
            raise ProblemError(
                status=409,
                code="swap_apply_conflict",
                detail="Could not locate matching assignments in draft schedule.",
            )
        before: dict[str, Any] = {
            "requester_assignment": {"id": draft_req.id, "employee_id": draft_req.employee_id},
            "target_assignment": {"id": draft_tgt.id, "employee_id": draft_tgt.employee_id},
        }
        # swap employees
        draft_req.employee_id = req.target_employee_id
        draft_tgt.employee_id = req.requester_employee_id
        draft_req.source = "swap"
        draft_tgt.source = "swap"
        draft_req.updated_at = utcnow()
        draft_tgt.updated_at = utcnow()
        db.add(draft_req)
        db.add(draft_tgt)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise ProblemError(
                status=409,
                code="swap_apply_conflict",
                detail="Swap could not be applied to draft (conflict).",
            ) from exc
        summary["changes"].append(
            {
                "before": before,
                "after": {
                    "requester_assignment": {
                        "id": draft_req.id,
                        "employee_id": draft_req.employee_id,
                    },
                    "target_assignment": {"id": draft_tgt.id, "employee_id": draft_tgt.employee_id},
                },
            }
        )
        return summary

    # giveaway / open-shift claim
    if req.target_employee_id is None:
        raise ProblemError(
            status=409, code="invalid_transition", detail="No claimant for giveaway."
        )
    expected_emp = requester_assignment.employee_id  # None for open shift, requester for giveaway
    draft_row = _find_draft_assignment(
        db, draft=draft, source_assignment=requester_assignment, expected_employee_id=expected_emp
    )
    if draft_row is None:
        # if already applied (idempotent-ish) - look for claimant already assigned
        already = _find_draft_assignment(
            db,
            draft=draft,
            source_assignment=requester_assignment,
            expected_employee_id=req.target_employee_id,
        )
        if already is not None:
            summary["changes"].append({"noop": True, "assignment_id": already.id})
            return summary
        raise ProblemError(
            status=409,
            code="swap_apply_conflict",
            detail="Could not locate matching assignment in draft schedule.",
        )
    before_gw: dict[str, Any] = {
        "assignment_id": draft_row.id,
        "employee_id": draft_row.employee_id,
    }
    draft_row.employee_id = req.target_employee_id
    draft_row.source = "swap"
    draft_row.updated_at = utcnow()
    db.add(draft_row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ProblemError(
            status=409,
            code="swap_apply_conflict",
            detail="Claim/giveaway could not be applied to draft (conflict).",
        ) from exc
    summary["changes"].append(
        {
            "before": before_gw,
            "after": {"assignment_id": draft_row.id, "employee_id": draft_row.employee_id},
        }
    )
    return summary


def approve_swap_request(
    db: OrmSession, *, req: SwapRequest, actor_user_id: int, decision_note: str | None
) -> tuple[SwapRequest, Schedule, dict[str, Any]]:
    _check_transition(req, {SwapStatus.PENDING_APPROVAL})
    schedule = get_schedule_or_404(db, req.schedule_id)
    _ensure_published_schedule(schedule)

    # create or reuse draft (B16 idempotent)
    draft = new_version_from_published(
        db, published=schedule, actor_user_id=actor_user_id, idempotent=True
    )
    # B16 new_version_from_published may mark published as superseded (existing behavior).
    # We rely on B16 service semantics; no direct published-row edits here.
    # B16 owns the versioning behavior; this uses it as-is.
    # Publish archives on publish; new_version marks superseded per B16.
    # Contract requires create/reuse draft via B16 service.
    # We'll proceed using the service as-is.

    apply_summary = _apply_swap_to_draft(db, req=req, draft=draft)

    req.status = SwapStatus.APPROVED
    req.decided_by = actor_user_id
    req.decided_at = utcnow()
    req.decision_note = decision_note
    req.updated_at = utcnow()
    db.flush()
    _notify_swap(db, req=req, event="swap.approve")
    return req, draft, apply_summary


def decline_swap_request(
    db: OrmSession, *, req: SwapRequest, actor_user_id: int, decision_note: str | None
) -> SwapRequest:
    _check_transition(req, {SwapStatus.PENDING_APPROVAL})
    req.status = SwapStatus.DECLINED
    req.decided_by = actor_user_id
    req.decided_at = utcnow()
    req.decision_note = decision_note
    req.updated_at = utcnow()
    db.flush()
    _notify_swap(db, req=req, event="swap.decline")
    return req


def expire_swap_requests(db: OrmSession, *, now: datetime | None = None) -> int:
    """Expire overdue open/accepted requests. Returns count expired."""
    now = now or utcnow()
    rows = list(
        db.scalars(
            select(SwapRequest).where(
                SwapRequest.status.in_([SwapStatus.OPEN, SwapStatus.ACCEPTED]),
                SwapRequest.expires_at.is_not(None),
                SwapRequest.expires_at <= now,
            )
        ).all()
    )
    count = 0
    for req in rows:
        before_status = req.status
        req.status = SwapStatus.EXPIRED
        req.updated_at = now
        db.add(req)
        write_audit(
            db,
            action="swap.expire",
            resource_type="swap_request",
            resource_id=int(req.id),
            before={"status": before_status},
            after={"status": SwapStatus.EXPIRED},
        )
        count += 1
        try:
            _notify_swap(db, req=req, event="swap.expire")
        except Exception:
            logger.exception("swap expire notify failed (id=%s)", req.id)
    if count:
        db.flush()
    return count


def _handle_swap_expire(ctx: JobContext, _job: Any) -> dict[str, Any]:
    expired = expire_swap_requests(ctx.db, now=utcnow())
    return {"expired": expired}


def register_swap_handlers() -> None:
    register_handler("swap.expire", _handle_swap_expire)


def _notify_swap(db: OrmSession, *, req: SwapRequest, event: str) -> None:
    """Best-effort notification fanout for swap events."""
    try:
        schedule = db.get(Schedule, req.schedule_id)
        link = "/me/swaps"
        payload = {
            "kind": event,
            "swap_request_id": req.id,
            "schedule_id": req.schedule_id,
            "site_id": schedule.site_id if schedule else None,
            "week_start": schedule.week_start.isoformat() if schedule else None,
            "swap_kind": req.kind,
            "status": req.status,
        }
        title_map = {
            "swap.create": "Swap request created",
            "swap.accept": "Swap request accepted",
            "swap.approve": "Swap request approved",
            "swap.decline": "Swap request declined",
            "swap.withdraw": "Swap request withdrawn",
            "swap.expire": "Swap request expired",
            "swap.claim": "Open shift claim submitted",
        }
        title = title_map.get(event, "Swap update")
        body = f"Swap request #{req.id} ({req.kind}) is {req.status}."

        recipient_emp_ids: set[int] = set()
        # requester always
        recipient_emp_ids.add(int(req.requester_employee_id))
        # target/claimant if present
        if req.target_employee_id is not None:
            recipient_emp_ids.add(int(req.target_employee_id))

        # Notify requester/target; admin/analyst notified below for pending states.
        user_map = _employee_user_ids(db, recipient_emp_ids)
        for _emp_id, user_id in user_map.items():
            notify(
                db,
                user_id=user_id,
                kind=event,
                title=title,
                body=body,
                link=link,
                payload=payload,
                send_email=True,
            )

        # Also notify Admin/Analyst for decision-scope events (AC-B22-8).
        if event in {"swap.accept", "swap.claim", "swap.create"} and req.status in {
            SwapStatus.PENDING_APPROVAL,
            SwapStatus.OPEN,
        }:
            # notify active admins/analysts
            admin_users: list[int] = list(
                db.scalars(
                    select(User.id).where(
                        User.role_code.in_(["admin", "analyst"]),
                        User.active.is_(True),
                    )
                ).all()
            )
            existing = set(user_map.values())
            for uid in admin_users:
                if int(uid) in existing:
                    continue
                notify(
                    db,
                    user_id=int(uid),
                    kind=event,
                    title=title,
                    body=body,
                    link="/admin/swaps",
                    payload=payload,
                )
    except Exception:
        logger.exception("swap notification failed (req_id=%s event=%s)", req.id, event)


def list_swap_candidates(
    db: OrmSession,
    *,
    actor_user_id: int,
    schedule_id: int,
    date_filter: date | None = None,
    shift_template_id: int | None = None,
) -> list[dict[str, Any]]:
    """Minimal target view (AC-B22-4). No PII beyond display name/team name."""
    actor = _get_employee_for_user(db, user_id=actor_user_id)
    schedule = get_schedule_or_404(db, schedule_id)
    _ensure_published_schedule(schedule)
    if schedule.site_id != actor.site_id:
        raise ProblemError(status=404, code="not_found", detail="Schedule not found.")

    stmt = (
        select(ScheduleAssignment, Employee, ShiftTemplate)
        .join(Employee, Employee.id == ScheduleAssignment.employee_id)
        .join(ShiftTemplate, ShiftTemplate.id == ScheduleAssignment.shift_template_id)
        .where(
            ScheduleAssignment.schedule_id == schedule.id,
            ScheduleAssignment.employee_id.is_not(None),
            ScheduleAssignment.employee_id != actor.id,
        )
    )
    if date_filter is not None:
        stmt = stmt.where(ScheduleAssignment.date == date_filter)
    if shift_template_id is not None:
        stmt = stmt.where(ScheduleAssignment.shift_template_id == shift_template_id)

    rows = db.execute(
        stmt.order_by(ScheduleAssignment.date.asc(), ScheduleAssignment.id.asc())
    ).all()
    out: list[dict[str, Any]] = []
    for assignment, emp, tmpl in rows:
        # team name
        team_name = None
        if emp.team_id is not None:
            from libreschedule.models.org import Team

            team = db.get(Team, emp.team_id)
            team_name = team.name if team else None
        display_name = f"{emp.first_name} {emp.last_name}".strip() or f"Employee {emp.id}"
        out.append(
            {
                "employee_id": emp.id,
                "employee_display_name": display_name,
                "team_name": team_name,
                "date": assignment.date,
                "shift_template_name": tmpl.name,
                "assignment_id": assignment.id,
            }
        )
    return out


def list_open_shifts(
    db: OrmSession, *, actor_user_id: int, schedule_id: int | None = None
) -> dict[str, Any]:
    """Published open assignments (employee_id null) + open giveaways for actor's site."""
    actor = _get_employee_for_user(db, user_id=actor_user_id)

    # open shift assignments from published schedules in actor's site
    open_stmt = (
        select(ScheduleAssignment, Schedule, ShiftTemplate)
        .join(Schedule, Schedule.id == ScheduleAssignment.schedule_id)
        .join(ShiftTemplate, ShiftTemplate.id == ScheduleAssignment.shift_template_id)
        .where(
            Schedule.status == ScheduleStatus.PUBLISHED,
            Schedule.site_id == actor.site_id,
            ScheduleAssignment.employee_id.is_(None),
        )
    )
    if schedule_id is not None:
        open_stmt = open_stmt.where(Schedule.id == schedule_id)
    open_rows = db.execute(
        open_stmt.order_by(ScheduleAssignment.date.asc(), ScheduleAssignment.id.asc())
    ).all()
    open_shifts = [
        {
            "assignment_id": a.id,
            "schedule_id": s.id,
            "date": a.date.isoformat(),
            "shift_template_id": a.shift_template_id,
            "shift_template_name": t.name,
            "week_start": s.week_start.isoformat(),
        }
        for a, s, t in open_rows
    ]

    # Open giveaways: open, same site, unclaimed or directed to actor.
    gw_stmt = (
        select(SwapRequest, Schedule, ScheduleAssignment, ShiftTemplate)
        .join(Schedule, Schedule.id == SwapRequest.schedule_id)
        .join(ScheduleAssignment, ScheduleAssignment.id == SwapRequest.requester_assignment_id)
        .join(ShiftTemplate, ShiftTemplate.id == ScheduleAssignment.shift_template_id)
        .where(
            SwapRequest.kind == SwapKind.GIVEAWAY,
            SwapRequest.status == SwapStatus.OPEN,
            Schedule.status == ScheduleStatus.PUBLISHED,
            Schedule.site_id == actor.site_id,
            or_(
                SwapRequest.target_employee_id.is_(None),
                SwapRequest.target_employee_id == actor.id,
            ),
            SwapRequest.requester_employee_id != actor.id,
        )
    )
    if schedule_id is not None:
        gw_stmt = gw_stmt.where(Schedule.id == schedule_id)
    gw_rows = db.execute(gw_stmt.order_by(SwapRequest.created_at.desc())).all()
    giveaways = [
        {
            "swap_request_id": r.id,
            "schedule_id": s.id,
            "assignment_id": a.id,
            "date": a.date.isoformat(),
            "shift_template_id": a.shift_template_id,
            "shift_template_name": t.name,
            "week_start": s.week_start.isoformat(),
            "requester_employee_id": r.requester_employee_id,
        }
        for r, s, a, t in gw_rows
    ]

    return {"open_shifts": open_shifts, "giveaways": giveaways}
