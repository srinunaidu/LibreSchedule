# SPDX-License-Identifier: Apache-2.0
"""Schedule store service (B16): lifecycle, assignments, impact checks, change requests."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as OrmSession

from libreschedule.errors import ProblemError
from libreschedule.models.org import ShiftTemplate, Site
from libreschedule.models.schedule import (
    ChangeRequestKind,
    ChangeRequestStatus,
    Schedule,
    ScheduleAssignment,
    ScheduleChangeRequest,
    ScheduleStatus,
)
from libreschedule.models.workforce import Employee


def _utcnow() -> datetime:
    return datetime.now(UTC)


def editable_today() -> date:
    """Current UTC date used as the earliest editable schedule date."""
    return datetime.now(UTC).date()


def ensure_not_past_date(
    day: date,
    *,
    field: str = "date",
    today: date | None = None,
) -> None:
    """Reject edits to schedule dates before today (HTTP 409 past_date_locked)."""
    cutoff = today or editable_today()
    if day < cutoff:
        raise ProblemError(
            status=409,
            code="past_date_locked",
            detail=f"Schedule dates before {cutoff.isoformat()} cannot be edited.",
            errors=[
                {
                    "field": field,
                    "code": "past_date_locked",
                    "message": f"{day.isoformat()} is before {cutoff.isoformat()}",
                }
            ],
        )


def ensure_draft_schedule(schedule: Schedule) -> None:
    _ensure_draft(schedule)


def ensure_monday(week_start: date) -> None:
    # ISO Monday is weekday() == 0
    if week_start.weekday() != 0:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="week_start must be a Monday (ISO week start).",
            errors=[{"field": "week_start", "code": "not_monday", "message": "Must be a Monday"}],
        )


def week_end(week_start: date) -> date:
    return week_start + timedelta(days=6)


def get_schedule_or_404(db: OrmSession, schedule_id: int) -> Schedule:
    row = db.get(Schedule, schedule_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Schedule not found.")
    return row


def get_site_or_404(db: OrmSession, site_id: int) -> Site:
    row = db.get(Site, site_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Site not found.")
    return row


def _ensure_draft(schedule: Schedule) -> None:
    if schedule.status != ScheduleStatus.DRAFT:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Schedule is not a draft.",
            errors=[
                {
                    "field": "status",
                    "code": "invalid_transition",
                    "message": f"status is {schedule.status}",
                }
            ],
        )


def _ensure_published(schedule: Schedule) -> None:
    if schedule.status != ScheduleStatus.PUBLISHED:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Schedule is not published.",
            errors=[
                {
                    "field": "status",
                    "code": "invalid_transition",
                    "message": f"status is {schedule.status}",
                }
            ],
        )


def create_schedule(
    db: OrmSession,
    *,
    site_id: int,
    week_start: date,
    created_by: int | None,
    notes: str | None = None,
) -> Schedule:
    ensure_monday(week_start)
    get_site_or_404(db, site_id)
    active = db.scalar(
        select(Schedule).where(
            Schedule.site_id == site_id,
            Schedule.week_start == week_start,
            Schedule.status.in_(
                [ScheduleStatus.DRAFT, ScheduleStatus.PUBLISHED, ScheduleStatus.PENDING_APPROVAL]
            ),
        )
    )
    if active is not None:
        raise ProblemError(
            status=409,
            code="schedule_version_conflict",
            detail=(
                "An active draft, pending, or published schedule already exists "
                "for this site and week."
            ),
        )
    # Determine next version for this site/week.
    max_version = db.scalar(
        select(func.max(Schedule.version)).where(
            Schedule.site_id == site_id, Schedule.week_start == week_start
        )
    )
    version = int(max_version or 0) + 1
    row = Schedule(
        site_id=site_id,
        week_start=week_start,
        version=version,
        status=ScheduleStatus.DRAFT,
        created_by=created_by,
        notes=notes,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        # partial unique (site,week_start) for draft/published
        raise ProblemError(
            status=409,
            code="schedule_version_conflict",
            detail="An active draft or published schedule already exists for this site and week.",
        ) from exc
    return row


def list_schedules(
    db: OrmSession,
    *,
    site_id: int | None,
    week_start: date | None,
    status: ScheduleStatus | None,
    limit: int,
    offset: int,
    allowed_site_ids: set[int] | None = None,
) -> tuple[list[Schedule], int]:
    stmt = select(Schedule)
    count_stmt = select(func.count()).select_from(Schedule)
    if allowed_site_ids is not None:
        stmt = stmt.where(Schedule.site_id.in_(allowed_site_ids))
        count_stmt = count_stmt.where(Schedule.site_id.in_(allowed_site_ids))
    if site_id is not None:
        stmt = stmt.where(Schedule.site_id == site_id)
        count_stmt = count_stmt.where(Schedule.site_id == site_id)
    if week_start is not None:
        stmt = stmt.where(Schedule.week_start == week_start)
        count_stmt = count_stmt.where(Schedule.week_start == week_start)
    if status is not None:
        stmt = stmt.where(Schedule.status == status)
        count_stmt = count_stmt.where(Schedule.status == status)
    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(Schedule.week_start.desc(), Schedule.version.desc(), Schedule.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return rows, total


def delete_draft_schedule(db: OrmSession, schedule: Schedule) -> None:
    _ensure_draft(schedule)
    db.delete(schedule)
    db.flush()


def _validate_assignment_refs(
    db: OrmSession,
    *,
    schedule: Schedule,
    employee_id: int | None,
    shift_template_id: int,
    day: date,
) -> tuple[Employee | None, ShiftTemplate]:
    ws = schedule.week_start
    we = week_end(ws)
    if day < ws or day > we:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Assignment date is outside the schedule week.",
            errors=[
                {"field": "date", "code": "out_of_week", "message": f"Must be within {ws}..{we}"}
            ],
        )
    tmpl = db.get(ShiftTemplate, shift_template_id)
    if tmpl is None or tmpl.archived_at is not None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Shift template not found or archived.",
            errors=[
                {
                    "field": "shift_template_id",
                    "code": "invalid",
                    "message": "Invalid shift template",
                }
            ],
        )
    if tmpl.site_id != schedule.site_id:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Shift template belongs to a different site.",
            errors=[
                {
                    "field": "shift_template_id",
                    "code": "wrong_site",
                    "message": "Shift template site mismatch",
                }
            ],
        )
    employee: Employee | None = None
    if employee_id is not None:
        employee = db.get(Employee, employee_id)
        if employee is None or employee.archived_at is not None:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Employee not found or archived.",
                errors=[{"field": "employee_id", "code": "invalid", "message": "Invalid employee"}],
            )
        if employee.site_id != schedule.site_id:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Employee belongs to a different site.",
                errors=[
                    {
                        "field": "employee_id",
                        "code": "wrong_site",
                        "message": "Employee site mismatch",
                    }
                ],
            )
    return employee, tmpl


def add_assignment(
    db: OrmSession,
    *,
    schedule: Schedule,
    employee_id: int | None,
    shift_template_id: int,
    day: date,
    source: str = "manual",
    locked: bool = False,
    created_by: int | None,
) -> ScheduleAssignment:
    _ensure_draft(schedule)
    _validate_assignment_refs(
        db, schedule=schedule, employee_id=employee_id, shift_template_id=shift_template_id, day=day
    )
    row = ScheduleAssignment(
        schedule_id=schedule.id,
        employee_id=employee_id,
        shift_template_id=shift_template_id,
        date=day,
        source=source,
        locked=locked,
        created_by=created_by,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ProblemError(
            status=409,
            code="assignment_conflict",
            detail=(
                "Assignment conflicts with an existing assignment "
                "(duplicate employee/day or open shift)."
            ),
        ) from exc
    return row


def update_assignment(
    db: OrmSession,
    *,
    schedule: Schedule,
    assignment: ScheduleAssignment,
    employee_id: int | None,
    shift_template_id: int,
    day: date,
    locked: bool | None = None,
) -> ScheduleAssignment:
    _ensure_draft(schedule)
    if assignment.schedule_id != schedule.id:
        raise ProblemError(status=404, code="not_found", detail="Assignment not found.")
    _validate_assignment_refs(
        db, schedule=schedule, employee_id=employee_id, shift_template_id=shift_template_id, day=day
    )
    assignment.employee_id = employee_id
    assignment.shift_template_id = shift_template_id
    assignment.date = day
    if locked is not None:
        assignment.locked = locked
    assignment.updated_at = _utcnow()
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ProblemError(
            status=409,
            code="assignment_conflict",
            detail=(
                "Assignment conflicts with an existing assignment "
                "(duplicate employee/day or open shift)."
            ),
        ) from exc
    return assignment


def delete_assignment(
    db: OrmSession, *, schedule: Schedule, assignment: ScheduleAssignment
) -> None:
    _ensure_draft(schedule)
    if assignment.schedule_id != schedule.id:
        raise ProblemError(status=404, code="not_found", detail="Assignment not found.")
    db.delete(assignment)
    db.flush()


def list_assignments(db: OrmSession, *, schedule_id: int) -> list[ScheduleAssignment]:
    return list(
        db.scalars(
            select(ScheduleAssignment)
            .where(ScheduleAssignment.schedule_id == schedule_id)
            .order_by(
                ScheduleAssignment.date.asc(),
                ScheduleAssignment.shift_template_id.asc(),
                ScheduleAssignment.id.asc(),
            )
        ).all()
    )


def _validate_publish_structural(db: OrmSession, schedule: Schedule) -> None:
    # draft status already checked by caller; validate refs and week bounds and duplicates
    ws = schedule.week_start
    we = week_end(ws)
    rows = list_assignments(db, schedule_id=schedule.id)
    seen_employee_day: set[tuple[int, date]] = set()
    errors: list[dict[str, Any]] = []
    for a in rows:
        if a.date < ws or a.date > we:
            errors.append(
                {
                    "field": "date",
                    "code": "out_of_week",
                    "message": f"Assignment {a.id} outside week",
                }
            )
        if a.shift_template is None:
            errors.append(
                {
                    "field": "shift_template_id",
                    "code": "invalid",
                    "message": f"Assignment {a.id} missing template",
                }
            )
        elif (
            a.shift_template.site_id != schedule.site_id or a.shift_template.archived_at is not None
        ):
            errors.append(
                {
                    "field": "shift_template_id",
                    "code": "invalid",
                    "message": f"Assignment {a.id} invalid template",
                }
            )
        if a.employee_id is not None:
            key = (a.employee_id, a.date)
            if key in seen_employee_day:
                errors.append(
                    {
                        "field": "employee_id",
                        "code": "duplicate",
                        "message": f"Duplicate employee/day {a.employee_id} {a.date}",
                    }
                )
            seen_employee_day.add(key)
            if (
                a.employee is None
                or a.employee.site_id != schedule.site_id
                or a.employee.archived_at is not None
            ):
                errors.append(
                    {
                        "field": "employee_id",
                        "code": "invalid",
                        "message": f"Assignment {a.id} invalid employee",
                    }
                )
    if errors:
        raise ProblemError(
            status=409,
            code="schedule_publish_blocked",
            detail="Schedule cannot be published due to structural violations.",
            errors=errors,
        )


def publish_schedule(db: OrmSession, *, schedule: Schedule, actor_user_id: int | None) -> Schedule:
    _ensure_draft(schedule)
    _validate_publish_structural(db, schedule)
    now = _utcnow()
    # supersede prior published for same site/week
    prior = db.scalar(
        select(Schedule)
        .where(
            Schedule.site_id == schedule.site_id,
            Schedule.week_start == schedule.week_start,
            Schedule.status == ScheduleStatus.PUBLISHED,
            Schedule.id != schedule.id,
        )
        .with_for_update()
    )
    if prior is not None:
        prior.status = ScheduleStatus.ARCHIVED
        prior.archived_at = now
        db.add(prior)
    schedule.status = ScheduleStatus.PUBLISHED
    schedule.published_by = actor_user_id
    schedule.published_at = now
    db.add(schedule)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ProblemError(
            status=409,
            code="schedule_version_conflict",
            detail="An active published schedule already exists for this site and week.",
        ) from exc
    return schedule


def submit_schedule_for_approval(
    db: OrmSession,
    *,
    schedule: Schedule,
    actor_user_id: int | None,
    note: str | None = None,
) -> Schedule:
    """Submit a draft schedule for Admin approval (Manager workflow)."""
    _ensure_draft(schedule)
    _validate_publish_structural(db, schedule)
    schedule.status = ScheduleStatus.PENDING_APPROVAL
    schedule.submitted_by = actor_user_id
    schedule.submitted_at = _utcnow()
    schedule.approval_note = note
    db.flush()
    return schedule


def approve_schedule(
    db: OrmSession,
    *,
    schedule: Schedule,
    actor_user_id: int | None,
    note: str | None = None,
) -> Schedule:
    """Approve a pending schedule and publish it (Admin only)."""
    if schedule.status != ScheduleStatus.PENDING_APPROVAL:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Schedule is not pending approval.",
        )
    # Validate structural rules before mutating status.
    _validate_publish_structural(db, schedule)
    schedule.status = ScheduleStatus.DRAFT
    db.flush()
    published = publish_schedule(db, schedule=schedule, actor_user_id=actor_user_id)
    if note is not None:
        published.approval_note = note
    db.flush()
    return published


def reject_schedule_approval(
    db: OrmSession,
    *,
    schedule: Schedule,
    actor_user_id: int | None,
    note: str | None = None,
) -> Schedule:
    if schedule.status != ScheduleStatus.PENDING_APPROVAL:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Schedule is not pending approval.",
        )
    schedule.status = ScheduleStatus.DRAFT
    schedule.approval_note = note
    db.flush()
    return schedule


def archive_schedule(db: OrmSession, *, schedule: Schedule) -> Schedule:
    _ensure_published(schedule)
    schedule.status = ScheduleStatus.ARCHIVED
    schedule.archived_at = _utcnow()
    db.add(schedule)
    db.flush()
    return schedule


def new_version_from_published(
    db: OrmSession, *, published: Schedule, actor_user_id: int | None, idempotent: bool = False
) -> Schedule:
    _ensure_published(published)
    # if a draft already exists for this site/week
    existing_draft = db.scalar(
        select(Schedule).where(
            Schedule.site_id == published.site_id,
            Schedule.week_start == published.week_start,
            Schedule.status == ScheduleStatus.DRAFT,
        )
    )
    if existing_draft is not None:
        if idempotent:
            # Change-request approve flow: reuse existing draft for this site/week.
            return existing_draft
        raise ProblemError(
            status=409,
            code="schedule_version_conflict",
            detail="A draft already exists for this site and week.",
        )
    max_version = db.scalar(
        select(func.max(Schedule.version)).where(
            Schedule.site_id == published.site_id, Schedule.week_start == published.week_start
        )
    )
    version = int(max_version or published.version) + 1
    # Mark source as superseded so the active (draft/published) uniqueness
    # constraint allows the new draft for the same site/week.
    published.status = ScheduleStatus.SUPERSEDED
    db.add(published)
    db.flush()
    draft = Schedule(
        site_id=published.site_id,
        week_start=published.week_start,
        version=version,
        status=ScheduleStatus.DRAFT,
        supersedes_id=published.id,
        created_by=actor_user_id,
        notes=published.notes,
    )
    db.add(draft)
    db.flush()
    # copy assignments
    for a in list_assignments(db, schedule_id=published.id):
        db.add(
            ScheduleAssignment(
                schedule_id=draft.id,
                employee_id=a.employee_id,
                shift_template_id=a.shift_template_id,
                date=a.date,
                locked=a.locked,
                source=a.source,
                created_by=actor_user_id,
            )
        )
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ProblemError(
            status=409,
            code="schedule_version_conflict",
            detail="Could not create a new draft version for this site and week.",
        ) from exc
    return draft


# --- change request / impact ---


def find_published_assignments_for_employee_dates(
    db: OrmSession, *, employee_id: int, dates: list[date]
) -> list[ScheduleAssignment]:
    if not dates:
        return []
    stmt = (
        select(ScheduleAssignment)
        .join(Schedule, Schedule.id == ScheduleAssignment.schedule_id)
        .where(
            ScheduleAssignment.employee_id == employee_id,
            ScheduleAssignment.date.in_(dates),
            Schedule.status == ScheduleStatus.PUBLISHED,
        )
        .order_by(ScheduleAssignment.date.asc(), ScheduleAssignment.id.asc())
    )
    return list(db.scalars(stmt).all())


def create_change_requests_for_published_impacts(
    db: OrmSession,
    *,
    employee_id: int,
    dates: list[date],
    kind: ChangeRequestKind,
    source_type: str,
    source_id: int | None,
    requested_by_user_id: int | None,
) -> list[ScheduleChangeRequest]:
    impacted = find_published_assignments_for_employee_dates(
        db, employee_id=employee_id, dates=dates
    )
    if not impacted:
        return []
    # one request per impacted schedule (week) to keep it actionable
    by_schedule: dict[int, list[ScheduleAssignment]] = {}
    for a in impacted:
        by_schedule.setdefault(a.schedule_id, []).append(a)
    created: list[ScheduleChangeRequest] = []
    for schedule_id, _assigns in by_schedule.items():
        schedule = db.get(Schedule, schedule_id)
        if schedule is None:
            continue
        # avoid duplicate pending request for same employee/schedule/source
        existing = db.scalar(
            select(ScheduleChangeRequest).where(
                ScheduleChangeRequest.employee_id == employee_id,
                ScheduleChangeRequest.schedule_id == schedule_id,
                ScheduleChangeRequest.kind == kind,
                ScheduleChangeRequest.status == ChangeRequestStatus.PENDING_REVIEW,
                ScheduleChangeRequest.source_type == source_type,
                ScheduleChangeRequest.source_id == source_id,
            )
        )
        if existing is not None:
            created.append(existing)
            continue
        row = ScheduleChangeRequest(
            site_id=schedule.site_id,
            schedule_id=schedule.id,
            week_start=schedule.week_start,
            employee_id=employee_id,
            kind=kind,
            status=ChangeRequestStatus.PENDING_REVIEW,
            source_type=source_type,
            source_id=source_id,
            requested_by_user_id=requested_by_user_id,
        )
        db.add(row)
        db.flush()
        created.append(row)
    return created


def decide_change_request(
    db: OrmSession,
    *,
    req: ScheduleChangeRequest,
    approve: bool,
    actor_user_id: int | None,
    decision_note: str | None,
) -> tuple[ScheduleChangeRequest, Schedule | None, bool]:
    """Decide a change request.

    Returns (request, draft_schedule, draft_created). draft_created is True only
    when a new draft version was auto-created as a side effect of approval.
    """
    if req.status != ChangeRequestStatus.PENDING_REVIEW:
        raise ProblemError(
            status=409, code="invalid_transition", detail="Change request is not pending review."
        )
    now = _utcnow()
    draft: Schedule | None = None
    draft_created = False
    if approve:
        req.status = ChangeRequestStatus.APPROVED
        req.decided_by_user_id = actor_user_id
        req.decided_at = now
        req.decision_note = decision_note
        # auto-create draft version of affected published schedule (idempotent)
        if req.schedule_id is not None:
            schedule = db.get(Schedule, req.schedule_id)
            if schedule is not None and schedule.status == ScheduleStatus.PUBLISHED:
                existing_draft = db.scalar(
                    select(Schedule).where(
                        Schedule.site_id == schedule.site_id,
                        Schedule.week_start == schedule.week_start,
                        Schedule.status == ScheduleStatus.DRAFT,
                    )
                )
                draft = new_version_from_published(
                    db, published=schedule, actor_user_id=actor_user_id, idempotent=True
                )
                draft_created = existing_draft is None
            elif schedule is not None and schedule.status == ScheduleStatus.DRAFT:
                draft = schedule
    else:
        if not decision_note:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="decision_note is required when rejecting.",
                errors=[
                    {"field": "decision_note", "code": "required", "message": "Reason required"}
                ],
            )
        req.status = ChangeRequestStatus.REJECTED
        req.decided_by_user_id = actor_user_id
        req.decided_at = now
        req.decision_note = decision_note
    req.updated_at = now
    db.add(req)
    db.flush()
    return req, draft, draft_created
