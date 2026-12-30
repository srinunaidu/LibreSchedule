# SPDX-License-Identifier: Apache-2.0
"""Time-off domain logic (B09)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as OrmSession

from libreschedule.errors import ProblemError
from libreschedule.models.notification import Notification
from libreschedule.models.time_off import (
    PartialDay,
    TimeOffDay,
    TimeOffRequest,
    TimeOffStatus,
    TimeOffType,
)
from libreschedule.models.workforce import Employee


def utcnow() -> datetime:
    return datetime.now(UTC)


def ensure_employee(db: OrmSession, employee_id: int) -> Employee:
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise ProblemError(status=404, code="not_found", detail="Employee not found.")
    return emp


def ensure_time_off_type(db: OrmSession, type_id: int) -> TimeOffType:
    row = db.get(TimeOffType, type_id)
    if row is None or row.archived_at is not None:
        raise ProblemError(status=404, code="not_found", detail="Time-off type not found.")
    return row


def validate_dates(*, start_date: date, end_date: date, partial_day: PartialDay) -> None:
    if end_date < start_date:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="end_date must be on or after start_date.",
            errors=[{"field": "end_date", "code": "invalid_date_range"}],
        )
    if partial_day != PartialDay.FULL and start_date != end_date:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Partial-day time off is only allowed for a single-day request.",
            errors=[{"field": "partial_day", "code": "partial_day_single_date_only"}],
        )


def iter_days(start_date: date, end_date: date) -> list[date]:
    days: list[date] = []
    cur = start_date
    while cur <= end_date:
        days.append(cur)
        cur += timedelta(days=1)
    return days


# State machine: (from -> allowed targets)
_ALLOWED: dict[TimeOffStatus, set[TimeOffStatus]] = {
    TimeOffStatus.SUBMITTED: {
        TimeOffStatus.APPROVED,
        TimeOffStatus.DECLINED,
        TimeOffStatus.CANCELLED,
    },
    TimeOffStatus.APPROVED: {TimeOffStatus.CANCELLED},
    TimeOffStatus.DECLINED: set(),
    TimeOffStatus.CANCELLED: set(),
}


def assert_transition(current: TimeOffStatus, target: TimeOffStatus) -> None:
    if target not in _ALLOWED.get(current, set()):
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail=f"Cannot transition time-off request from {current.value} to {target.value}.",
            errors=[
                {
                    "code": "invalid_transition",
                    "from": current.value,
                    "to": target.value,
                }
            ],
        )


def _published_conflict_exists(db: OrmSession, *, employee_id: int, days: list[date]) -> bool:
    """Defensive B16-boundary check.

    Returns True only when schedule assignment tables exist AND a published
    assignment overlaps. Before B16 ships there are no schedule tables, so this
    is a no-op (returns False).
    """
    if not days:
        return False
    # Detect table existence without depending on B16 models.
    exists = db.execute(
        text("SELECT to_regclass('public.schedule_assignments') IS NOT NULL")
    ).scalar()
    if not exists:
        return False
    # Conservative defensive query: look for a published assignment on an affected
    # date for the employee. Schema is owned by B16; we probe common column names.
    # If the schema differs, we fail closed ONLY when we can positively confirm a
    # conflict; unexpected schema errors are treated as no-conflict to avoid
    # blocking B09 on B16 (contract decision 1).
    try:
        row = db.execute(
            text(
                """
                SELECT 1
                FROM schedule_assignments sa
                JOIN schedules s ON s.id = sa.schedule_id
                WHERE sa.employee_id = :employee_id
                  AND sa.date = ANY(:days)
                  AND s.status = 'published'
                LIMIT 1
                """
            ),
            {"employee_id": employee_id, "days": days},
        ).first()
    except Exception:
        # Unknown B16 schema / missing columns — no-op per contract decision.
        return False
    return row is not None


def assert_no_published_conflict(
    db: OrmSession, *, employee_id: int, start_date: date, end_date: date
) -> None:
    days = iter_days(start_date, end_date)
    if _published_conflict_exists(db, employee_id=employee_id, days=days):
        raise ProblemError(
            status=409,
            code="time_off_published_conflict",
            detail=(
                "Cannot cancel approved time off because a published schedule "
                "assignment exists on an affected day."
            ),
            errors=[{"code": "time_off_published_conflict"}],
        )


def approve_request(
    db: OrmSession, *, req: TimeOffRequest, actor_user_id: int, decision_note: str | None = None
) -> TimeOffRequest:
    assert_transition(req.status, TimeOffStatus.APPROVED)
    now = utcnow()
    req.status = TimeOffStatus.APPROVED
    req.decided_by = actor_user_id
    req.decided_at = now
    req.decision_note = decision_note
    req.updated_at = now
    # Replace any stale day rows (should be none for submitted) then insert approved claims.
    for existing in list(req.days):
        db.delete(existing)
    db.flush()
    for day in iter_days(req.start_date, req.end_date):
        db.add(
            TimeOffDay(
                request_id=req.id,
                employee_id=req.employee_id,
                date=day,
                status=TimeOffStatus.APPROVED,
            )
        )
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        msg = str(getattr(err, "orig", err)).lower()
        if "uq_time_off_days_employee_date_approved" in msg or "time_off_days" in msg:
            raise ProblemError(
                status=409,
                code="time_off_overlap",
                detail="Approved time off overlaps an existing approved request for this employee.",
                errors=[{"code": "time_off_overlap"}],
            ) from err
        raise
    return req


def decline_request(
    db: OrmSession, *, req: TimeOffRequest, actor_user_id: int, decision_note: str | None
) -> TimeOffRequest:
    assert_transition(req.status, TimeOffStatus.DECLINED)
    now = utcnow()
    req.status = TimeOffStatus.DECLINED
    req.decided_by = actor_user_id
    req.decided_at = now
    req.decision_note = decision_note
    req.updated_at = now
    db.flush()
    return req


def cancel_request(
    db: OrmSession,
    *,
    req: TimeOffRequest,
    actor_user_id: int | None,
    decision_note: str | None,
    is_admin: bool,
) -> TimeOffRequest:
    # Submitted can be cancelled by owner (ESS) or admin/analyst path is not exposed;
    # approved cancel is admin-only.
    if req.status == TimeOffStatus.APPROVED:
        if not is_admin:
            raise ProblemError(
                status=403,
                code="forbidden",
                detail="Only an admin may cancel an approved time-off request.",
            )
        assert_no_published_conflict(
            db, employee_id=req.employee_id, start_date=req.start_date, end_date=req.end_date
        )
    assert_transition(req.status, TimeOffStatus.CANCELLED)
    now = utcnow()
    req.status = TimeOffStatus.CANCELLED
    req.decided_by = actor_user_id
    req.decided_at = now
    req.decision_note = decision_note
    req.updated_at = now
    # Remove approved day claims when cancelling an approved request.
    for existing in list(req.days):
        db.delete(existing)
    db.flush()
    return req


def _employee_user_id(db: OrmSession, employee_id: int) -> int | None:
    # Best-effort: find a user linked to this employee.
    from libreschedule.models.auth import User  # local import to avoid cycles

    return db.scalar(select(User.id).where(User.employee_id == employee_id))


def notify_time_off_decision(
    db: OrmSession,
    *,
    req: TimeOffRequest,
    outcome: str,
    decision_note: str | None,
) -> Notification | None:
    user_id = _employee_user_id(db, req.employee_id)
    if user_id is None:
        return None
    body_parts = [
                (
            f"Your time-off request ({req.start_date.isoformat()} to "
            f"{req.end_date.isoformat()}) was {outcome}."
        )
    ]
    if decision_note:
        body_parts.append(f"Note: {decision_note}")
    row = Notification(
        user_id=user_id,
        kind="time_off_decision",
        title=f"Time-off {outcome}",
        body=" ".join(body_parts),
        link="/me/time-off",
        payload={
            "request_id": req.id,
            "employee_id": req.employee_id,
            "status": outcome,
            "start_date": req.start_date.isoformat(),
            "end_date": req.end_date.isoformat(),
            "decision_note": decision_note,
        },
        created_at=utcnow(),
    )
    db.add(row)
    db.flush()
    return row


def request_snapshot(req: TimeOffRequest) -> dict[str, Any]:
    return {
        "id": req.id,
        "employee_id": req.employee_id,
        "type_id": req.type_id,
        "start_date": req.start_date.isoformat(),
        "end_date": req.end_date.isoformat(),
        "partial_day": req.partial_day.value,
        "reason": req.reason,
        "status": req.status.value,
        "submitted_at": req.submitted_at.isoformat() if req.submitted_at else None,
        "decided_by": req.decided_by,
        "decided_at": req.decided_at.isoformat() if req.decided_at else None,
        "decision_note": req.decision_note,
    }
