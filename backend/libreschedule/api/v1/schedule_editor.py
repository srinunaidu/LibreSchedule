# SPDX-License-Identifier: Apache-2.0
"""Advanced schedule editor API (Manager + Admin), with immutable edit audit."""

from __future__ import annotations

from datetime import date, timedelta
from datetime import date as DateOnly
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import (
    AuthContext,
    client_ip,
    client_user_agent,
    get_db,
    request_id,
)
from libreschedule.api.v1.deps_rbac import require_csrf, require_permission
from libreschedule.api.v1.schedules import AssignmentOut, ScheduleOut
from libreschedule.core.audit import write_audit
from libreschedule.errors import ProblemError
from libreschedule.models.schedule import Schedule, ScheduleAssignment, ScheduleStatus
from libreschedule.models.workforce import Employee
from libreschedule.services import manager_scope, scheduling_rules
from libreschedule.services.schedule import (
    add_assignment,
    delete_assignment,
    editable_today,
    ensure_draft_schedule,
    ensure_not_past_date,
    get_schedule_or_404,
    update_assignment,
    week_end,
)
from libreschedule.services.schedule_audit import (
    assignment_snapshot,
    record_schedule_edit_audit,
)

router = APIRouter(prefix="/schedule-editor", tags=["schedule-editor"])


def _request_meta(req: Request) -> dict[str, Any]:
    return {
        "ip": client_ip(req),
        "user_agent": client_user_agent(req),
        "request_id": request_id(req),
    }


def _generic_audit(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    action: str,
    resource_type: str,
    resource_id: int | None,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    write_audit(
        db,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


class EditorDayOut(BaseModel):
    date: date
    weekday: int
    locked: bool


class EditorTimeOffOut(BaseModel):
    id: int
    employee_id: int
    start_date: date
    end_date: date
    partial_day: str


class EditorAvailabilityRuleOut(BaseModel):
    id: int
    employee_id: int
    weekday: int
    kind: str
    start_time: str | None = None
    end_time: str | None = None


class EditorAvailabilityOverrideOut(BaseModel):
    id: int
    employee_id: int
    date: date
    kind: str
    start_time: str | None = None
    end_time: str | None = None


class ScheduleEditorOut(BaseModel):
    schedule: ScheduleOut
    assignments: list[AssignmentOut]
    today: date
    editable: bool
    read_only_reason: str | None = None
    days: list[EditorDayOut]
    time_off: list[EditorTimeOffOut] = Field(default_factory=list)
    availability_rules: list[EditorAvailabilityRuleOut] = Field(default_factory=list)
    availability_overrides: list[EditorAvailabilityOverrideOut] = Field(default_factory=list)


class EditorAssignmentIn(BaseModel):
    employee_id: int | None = None
    shift_template_id: int
    date: DateOnly
    locked: bool = False
    source: str = Field(default="manual", max_length=64)
    reason: str | None = Field(default=None, max_length=1000)


class EditorAssignmentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int | None = None
    shift_template_id: int | None = None
    date: DateOnly | None = None
    locked: bool | None = None
    reason: str | None = Field(default=None, max_length=1000)


class EditorBulkIn(BaseModel):
    action: Literal["copy_day", "clear_day", "copy_previous_week"]
    source_date: DateOnly | None = None
    target_date: DateOnly | None = None
    replace: bool = False
    reason: str | None = Field(default=None, max_length=1000)


class EditorBulkOut(BaseModel):
    action: str
    target_date: date | None = None
    created: int
    deleted: int
    skipped: int = 0
    items: list[AssignmentOut]


class EditorCellIn(BaseModel):
    employee_id: int | None = None
    date: DateOnly
    shift_template_id: int | None = None


class EditorCellsBulkIn(BaseModel):
    action: Literal["assign", "unassign"]
    cells: list[EditorCellIn] = Field(min_length=1, max_length=200)
    shift_template_id: int | None = None
    locked: bool | None = None
    reason: str | None = Field(default=None, max_length=1000)


class EditorCellsBulkOut(BaseModel):
    action: str
    created: int
    updated: int
    deleted: int
    items: list[AssignmentOut]


def _ensure_editor_access(db: OrmSession, ctx: AuthContext, schedule: Schedule) -> None:
    manager_scope.ensure_schedule_access(db, ctx.user, schedule)


def _validate_editor_rules(
    db: OrmSession,
    ctx: AuthContext,
    *,
    employee_id: int | None,
    shift_template_id: int,
    day: date,
) -> None:
    ensure_not_past_date(day)
    if employee_id is not None:
        emp = db.get(Employee, employee_id)
        if emp is not None:
            manager_scope.ensure_employee_access(db, ctx.user, emp)
    scheduling_rules.check_assignment_rules(
        db,
        employee_id=employee_id,
        shift_template_id=shift_template_id,
        day=day,
    )


def _find_existing_assignment(
    db: OrmSession,
    *,
    schedule_id: int,
    employee_id: int | None,
    day: date,
) -> ScheduleAssignment | None:
    stmt = select(ScheduleAssignment).where(
        ScheduleAssignment.schedule_id == schedule_id,
        ScheduleAssignment.date == day,
    )
    if employee_id is None:
        stmt = stmt.where(ScheduleAssignment.employee_id.is_(None))
    else:
        stmt = stmt.where(ScheduleAssignment.employee_id == employee_id)
    return db.scalar(stmt.order_by(ScheduleAssignment.id.asc()).limit(1))


def _ensure_date_in_week(schedule: Schedule, day: date, field: str = "date") -> None:
    if day < schedule.week_start or day > week_end(schedule.week_start):
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Date is outside the schedule week.",
            errors=[
                {
                    "field": field,
                    "code": "out_of_week",
                    "message": (
                        f"Must be within {schedule.week_start.isoformat()}.."
                        f"{week_end(schedule.week_start).isoformat()}"
                    ),
                }
            ],
        )


def _assignment_rows(db: OrmSession, schedule_id: int) -> list[ScheduleAssignment]:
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


@router.get(
    "/{schedule_id}",
    operation_id="schedule_editor_get",
    response_model=ScheduleEditorOut,
    summary="Get advanced schedule editor state",
    openapi_extra={"x-permission": "schedule_editor.read"},
)
def schedule_editor_get(
    schedule_id: int,
    ctx: AuthContext = Depends(require_permission("schedule_editor.read")),
    db: OrmSession = Depends(get_db),
) -> ScheduleEditorOut:
    schedule = get_schedule_or_404(db, schedule_id)
    _ensure_editor_access(db, ctx, schedule)
    today = editable_today()
    assignments = _assignment_rows(db, schedule_id)
    days: list[EditorDayOut] = []
    for offset in range(7):
        day = date.fromordinal(schedule.week_start.toordinal() + offset)
        days.append(EditorDayOut(date=day, weekday=day.weekday(), locked=day < today))
    editable = schedule.status == ScheduleStatus.DRAFT and week_end(schedule.week_start) >= today
    reason: str | None = None
    if schedule.status != ScheduleStatus.DRAFT:
        reason = "Schedule is not a draft."
    elif week_end(schedule.week_start) < today:
        reason = "This schedule week is entirely in the past."

    emp_stmt = select(Employee.id).where(Employee.site_id == schedule.site_id)
    scope = manager_scope.get_manager_scope(db, ctx.user)
    if scope.restricted and not scope.explicit_site_ids and scope.team_ids:
        emp_stmt = emp_stmt.where(Employee.team_id.in_(scope.team_ids))
    employee_ids = [int(i) for i in db.scalars(emp_stmt).all()]
    rule_payload = scheduling_rules.week_rules_payload(
        db,
        employee_ids=employee_ids,
        week_start=schedule.week_start,
        week_end=week_end(schedule.week_start),
    )
    return ScheduleEditorOut(
        schedule=ScheduleOut.model_validate(schedule),
        assignments=[AssignmentOut.model_validate(a) for a in assignments],
        today=today,
        editable=editable,
        read_only_reason=reason,
        days=days,
        time_off=[EditorTimeOffOut.model_validate(x) for x in rule_payload["time_off"]],
        availability_rules=[
            EditorAvailabilityRuleOut.model_validate(x) for x in rule_payload["availability_rules"]
        ],
        availability_overrides=[
            EditorAvailabilityOverrideOut.model_validate(x)
            for x in rule_payload["availability_overrides"]
        ],
    )


@router.post(
    "/{schedule_id}/assignments",
    operation_id="schedule_editor_assignment_create",
    response_model=AssignmentOut,
    status_code=201,
    summary="Create an assignment in the advanced schedule editor",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedule_editor.write"},
)
def schedule_editor_assignment_create(
    schedule_id: int,
    payload: EditorAssignmentIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedule_editor.write")),
    db: OrmSession = Depends(get_db),
) -> AssignmentOut:
    schedule = get_schedule_or_404(db, schedule_id)
    _ensure_editor_access(db, ctx, schedule)
    _validate_editor_rules(
        db,
        ctx,
        employee_id=payload.employee_id,
        shift_template_id=payload.shift_template_id,
        day=payload.date,
    )
    row = add_assignment(
        db,
        schedule=schedule,
        employee_id=payload.employee_id,
        shift_template_id=payload.shift_template_id,
        day=payload.date,
        source=payload.source or "manual",
        locked=payload.locked,
        created_by=ctx.user.id,
    )
    after = assignment_snapshot(row)
    record_schedule_edit_audit(
        db,
        schedule=schedule,
        action="assignment.create",
        assignment_id=row.id,
        edit_date=row.date,
        reason=payload.reason,
        before=None,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        **_request_meta(req),
    )
    _generic_audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.edit",
        resource_type="schedule_assignment",
        resource_id=row.id,
        before=None,
        after={**after, "reason": payload.reason},
    )
    db.flush()
    db.refresh(row)
    return AssignmentOut.model_validate(row)


@router.patch(
    "/{schedule_id}/assignments/{assignment_id}",
    operation_id="schedule_editor_assignment_update",
    response_model=AssignmentOut,
    summary="Update an assignment in the advanced schedule editor",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedule_editor.write"},
)
def schedule_editor_assignment_update(
    schedule_id: int,
    assignment_id: int,
    payload: EditorAssignmentPatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedule_editor.write")),
    db: OrmSession = Depends(get_db),
) -> AssignmentOut:
    schedule = get_schedule_or_404(db, schedule_id)
    _ensure_editor_access(db, ctx, schedule)
    row = db.get(ScheduleAssignment, assignment_id)
    if row is None or row.schedule_id != schedule.id:
        raise ProblemError(status=404, code="not_found", detail="Assignment not found.")
    ensure_not_past_date(row.date)
    fields = payload.model_fields_set
    new_date = payload.date if "date" in fields and payload.date is not None else row.date
    ensure_not_past_date(new_date)
    employee_id = payload.employee_id if "employee_id" in fields else row.employee_id
    shift_template_id = (
        payload.shift_template_id
        if "shift_template_id" in fields and payload.shift_template_id is not None
        else row.shift_template_id
    )
    _validate_editor_rules(
        db,
        ctx,
        employee_id=employee_id,
        shift_template_id=shift_template_id,
        day=new_date,
    )
    before = assignment_snapshot(row)
    updated = update_assignment(
        db,
        schedule=schedule,
        assignment=row,
        employee_id=employee_id,
        shift_template_id=shift_template_id,
        day=new_date,
        locked=payload.locked,
    )
    after = assignment_snapshot(updated)
    record_schedule_edit_audit(
        db,
        schedule=schedule,
        action="assignment.update",
        assignment_id=updated.id,
        edit_date=updated.date,
        reason=payload.reason,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        **_request_meta(req),
    )
    _generic_audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.edit",
        resource_type="schedule_assignment",
        resource_id=updated.id,
        before=before,
        after={**after, "reason": payload.reason},
    )
    db.flush()
    db.refresh(updated)
    return AssignmentOut.model_validate(updated)


@router.delete(
    "/{schedule_id}/assignments/{assignment_id}",
    operation_id="schedule_editor_assignment_delete",
    response_model=dict[str, Any],
    summary="Delete an assignment in the advanced schedule editor",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedule_editor.write"},
)
def schedule_editor_assignment_delete(
    schedule_id: int,
    assignment_id: int,
    req: Request,
    reason: str | None = Query(default=None, max_length=1000),
    ctx: AuthContext = Depends(require_permission("schedule_editor.write")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    schedule = get_schedule_or_404(db, schedule_id)
    _ensure_editor_access(db, ctx, schedule)
    row = db.get(ScheduleAssignment, assignment_id)
    if row is None or row.schedule_id != schedule.id:
        raise ProblemError(status=404, code="not_found", detail="Assignment not found.")
    ensure_not_past_date(row.date)
    before = assignment_snapshot(row)
    delete_assignment(db, schedule=schedule, assignment=row)
    record_schedule_edit_audit(
        db,
        schedule=schedule,
        action="assignment.delete",
        edit_date=date.fromisoformat(before["date"]),
        reason=reason,
        before=before,
        after=None,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        **_request_meta(req),
    )
    _generic_audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.edit",
        resource_type="schedule_assignment",
        resource_id=assignment_id,
        before=before,
        after=None,
    )
    db.flush()
    return {"deleted": True, "id": assignment_id}


@router.post(
    "/{schedule_id}/bulk",
    operation_id="schedule_editor_bulk",
    response_model=EditorBulkOut,
    summary="Bulk schedule editor action (copy day / clear day / copy previous week)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedule_editor.bulk"},
)
def schedule_editor_bulk(
    schedule_id: int,
    payload: EditorBulkIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedule_editor.bulk")),
    db: OrmSession = Depends(get_db),
) -> EditorBulkOut:
    schedule = get_schedule_or_404(db, schedule_id)
    _ensure_editor_access(db, ctx, schedule)
    ensure_draft_schedule(schedule)
    today = editable_today()

    if payload.action == "copy_previous_week":
        previous_week = schedule.week_start - timedelta(days=7)
        prior = db.scalar(
            select(Schedule)
            .where(
                Schedule.site_id == schedule.site_id,
                Schedule.week_start == previous_week,
                Schedule.status.in_([ScheduleStatus.PUBLISHED, ScheduleStatus.DRAFT]),
            )
            .order_by(Schedule.version.desc())
            .limit(1)
        )
        if prior is None:
            raise ProblemError(
                status=409,
                code="previous_week_not_found",
                detail="No previous-week schedule was found for this site.",
            )
        prior_rows = _assignment_rows(db, prior.id)
        current_rows = _assignment_rows(db, schedule.id)
        current_by_date: dict[date, list[ScheduleAssignment]] = {}
        for row in current_rows:
            current_by_date.setdefault(row.date, []).append(row)
        groups: dict[date, list[ScheduleAssignment]] = {}
        skipped = 0
        for src in prior_rows:
            offset = (src.date - previous_week).days
            target = schedule.week_start + timedelta(days=offset)
            if target < today:
                skipped += 1
                continue
            _ensure_date_in_week(schedule, target, "target_date")
            groups.setdefault(target, []).append(src)
        created: list[AssignmentOut] = []
        before_rows: list[dict[str, Any]] = []
        after_rows: list[dict[str, Any]] = []
        deleted = 0
        for target, srcs in sorted(groups.items()):
            existing = current_by_date.get(target, [])
            if existing and not payload.replace:
                skipped += len(srcs)
                continue
            for ex in existing:
                ensure_not_past_date(ex.date)
                before_rows.append(assignment_snapshot(ex))
                delete_assignment(db, schedule=schedule, assignment=ex)
                deleted += 1
            for src in srcs:
                _validate_editor_rules(
                    db,
                    ctx,
                    employee_id=src.employee_id,
                    shift_template_id=src.shift_template_id,
                    day=target,
                )
                new_row = add_assignment(
                    db,
                    schedule=schedule,
                    employee_id=src.employee_id,
                    shift_template_id=src.shift_template_id,
                    day=target,
                    source=src.source or "manual",
                    locked=src.locked,
                    created_by=ctx.user.id,
                )
                after_rows.append(assignment_snapshot(new_row))
                created.append(AssignmentOut.model_validate(new_row))
        record_schedule_edit_audit(
            db,
            schedule=schedule,
            action="bulk.copy_previous_week",
            edit_date=schedule.week_start,
            reason=payload.reason,
            before={
                "previous_week": previous_week.isoformat(),
                "source_schedule_id": prior.id,
                "target_week": schedule.week_start.isoformat(),
                "replace": payload.replace,
                "assignments": before_rows,
            },
            after={
                "target_week": schedule.week_start.isoformat(),
                "assignments": after_rows,
                "created": len(created),
                "deleted": deleted,
                "skipped": skipped,
            },
            actor_user_id=ctx.user.id,
            actor_role=ctx.user.role_code,
            **_request_meta(req),
        )
        _generic_audit(
            db,
            ctx=ctx,
            req=req,
            action="schedule.bulk_copy_previous_week",
            resource_type="schedule",
            resource_id=schedule.id,
            before={
                "previous_week": previous_week.isoformat(),
                "source_schedule_id": prior.id,
                "replace": payload.replace,
            },
            after={
                "target_week": schedule.week_start.isoformat(),
                "created": len(created),
                "deleted": deleted,
                "skipped": skipped,
            },
        )
        db.flush()
        return EditorBulkOut(
            action="copy_previous_week",
            target_date=None,
            created=len(created),
            deleted=deleted,
            skipped=skipped,
            items=created,
        )

    if payload.target_date is None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="target_date is required for this bulk action.",
            errors=[{"field": "target_date", "code": "required"}],
        )
    target_date = payload.target_date
    _ensure_date_in_week(schedule, target_date, "target_date")
    ensure_not_past_date(target_date, field="target_date", today=today)

    target_rows = list(
        db.scalars(
            select(ScheduleAssignment).where(
                ScheduleAssignment.schedule_id == schedule.id,
                ScheduleAssignment.date == target_date,
            )
        ).all()
    )
    before_rows = [assignment_snapshot(a) for a in target_rows]

    if payload.action == "clear_day":
        for a in target_rows:
            delete_assignment(db, schedule=schedule, assignment=a)
        record_schedule_edit_audit(
            db,
            schedule=schedule,
            action="bulk.clear_day",
            edit_date=target_date,
            reason=payload.reason,
            before={"target_date": target_date.isoformat(), "assignments": before_rows},
            after={
                "target_date": target_date.isoformat(),
                "assignments": [],
                "deleted": len(target_rows),
            },
            actor_user_id=ctx.user.id,
            actor_role=ctx.user.role_code,
            **_request_meta(req),
        )
        _generic_audit(
            db,
            ctx=ctx,
            req=req,
            action="schedule.bulk_clear_day",
            resource_type="schedule",
            resource_id=schedule.id,
            before={"date": target_date.isoformat(), "count": len(target_rows)},
            after={"date": target_date.isoformat(), "count": 0},
        )
        db.flush()
        return EditorBulkOut(
            action="clear_day",
            target_date=target_date,
            created=0,
            deleted=len(target_rows),
            items=[],
        )

    # copy_day
    if payload.source_date is None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="source_date is required for copy_day.",
            errors=[{"field": "source_date", "code": "required"}],
        )
    _ensure_date_in_week(schedule, payload.source_date, "source_date")
    if payload.source_date == target_date:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="source_date and target_date must differ.",
            errors=[{"field": "target_date", "code": "same_day"}],
        )
    if target_rows and not payload.replace:
        raise ProblemError(
            status=409,
            code="target_day_has_assignments",
            detail="Target day already has assignments. Set replace=true to replace them.",
        )
    for a in target_rows:
        delete_assignment(db, schedule=schedule, assignment=a)

    source_rows = list(
        db.scalars(
            select(ScheduleAssignment)
            .where(
                ScheduleAssignment.schedule_id == schedule.id,
                ScheduleAssignment.date == payload.source_date,
            )
            .order_by(ScheduleAssignment.id.asc())
        ).all()
    )
    created = []
    after_rows = []
    for src in source_rows:
        _validate_editor_rules(
            db,
            ctx,
            employee_id=src.employee_id,
            shift_template_id=src.shift_template_id,
            day=target_date,
        )
        new_row = add_assignment(
            db,
            schedule=schedule,
            employee_id=src.employee_id,
            shift_template_id=src.shift_template_id,
            day=target_date,
            source=src.source or "manual",
            locked=src.locked,
            created_by=ctx.user.id,
        )
        after_rows.append(assignment_snapshot(new_row))
        created.append(AssignmentOut.model_validate(new_row))
    record_schedule_edit_audit(
        db,
        schedule=schedule,
        action="bulk.copy_day",
        edit_date=target_date,
        reason=payload.reason,
        before={
            "source_date": payload.source_date.isoformat(),
            "target_date": target_date.isoformat(),
            "replace": payload.replace,
            "assignments": before_rows,
        },
        after={
            "source_date": payload.source_date.isoformat(),
            "target_date": target_date.isoformat(),
            "assignments": after_rows,
            "created": len(created),
            "deleted": len(target_rows),
        },
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        **_request_meta(req),
    )
    _generic_audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.bulk_copy_day",
        resource_type="schedule",
        resource_id=schedule.id,
        before={
            "source_date": payload.source_date.isoformat(),
            "target_date": target_date.isoformat(),
            "target_count": len(target_rows),
        },
        after={
            "source_date": payload.source_date.isoformat(),
            "target_date": target_date.isoformat(),
            "created": len(created),
        },
    )
    db.flush()
    return EditorBulkOut(
        action="copy_day",
        target_date=target_date,
        created=len(created),
        deleted=len(target_rows),
        items=created,
    )


@router.post(
    "/{schedule_id}/bulk-cells",
    operation_id="schedule_editor_bulk_cells",
    response_model=EditorCellsBulkOut,
    summary="Assign or unassign multiple selected editor cells",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedule_editor.bulk"},
)
def schedule_editor_bulk_cells(
    schedule_id: int,
    payload: EditorCellsBulkIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedule_editor.bulk")),
    db: OrmSession = Depends(get_db),
) -> EditorCellsBulkOut:
    schedule = get_schedule_or_404(db, schedule_id)
    _ensure_editor_access(db, ctx, schedule)
    ensure_draft_schedule(schedule)
    items: list[AssignmentOut] = []
    before_rows: list[dict[str, Any] | None] = []
    after_rows: list[dict[str, Any] | None] = []
    created_count = updated_count = deleted_count = 0

    if payload.action == "assign":
        for cell in payload.cells:
            template_id = cell.shift_template_id or payload.shift_template_id
            if template_id is None:
                raise ProblemError(
                    status=422,
                    code="validation_error",
                    detail="shift_template_id is required for assign.",
                    errors=[
                        {
                            "field": "cells.shift_template_id",
                            "code": "required",
                        }
                    ],
                )
            _ensure_date_in_week(schedule, cell.date, "cells.date")
            _validate_editor_rules(
                db,
                ctx,
                employee_id=cell.employee_id,
                shift_template_id=template_id,
                day=cell.date,
            )
            existing = _find_existing_assignment(
                db,
                schedule_id=schedule.id,
                employee_id=cell.employee_id,
                day=cell.date,
            )
            if existing is not None:
                before_rows.append(assignment_snapshot(existing))
                row = update_assignment(
                    db,
                    schedule=schedule,
                    assignment=existing,
                    employee_id=cell.employee_id,
                    shift_template_id=template_id,
                    day=cell.date,
                    locked=payload.locked,
                )
                updated_count += 1
            else:
                before_rows.append(None)
                row = add_assignment(
                    db,
                    schedule=schedule,
                    employee_id=cell.employee_id,
                    shift_template_id=template_id,
                    day=cell.date,
                    source="manual",
                    locked=bool(payload.locked),
                    created_by=ctx.user.id,
                )
                created_count += 1
            after_rows.append(assignment_snapshot(row))
            items.append(AssignmentOut.model_validate(row))
        record_schedule_edit_audit(
            db,
            schedule=schedule,
            action="bulk.assign",
            edit_date=None,
            reason=payload.reason,
            before={
                "cells": [
                    {"employee_id": c.employee_id, "date": c.date.isoformat()}
                    for c in payload.cells
                ],
                "assignments": before_rows,
            },
            after={
                "cells": [
                    {
                        "employee_id": c.employee_id,
                        "date": c.date.isoformat(),
                        "shift_template_id": c.shift_template_id or payload.shift_template_id,
                    }
                    for c in payload.cells
                ],
                "assignments": after_rows,
                "created": created_count,
                "updated": updated_count,
            },
            actor_user_id=ctx.user.id,
            actor_role=ctx.user.role_code,
            **_request_meta(req),
        )
        _generic_audit(
            db,
            ctx=ctx,
            req=req,
            action="schedule.bulk_assign",
            resource_type="schedule",
            resource_id=schedule.id,
            before={"cells": len(payload.cells)},
            after={
                "created": created_count,
                "updated": updated_count,
                "template_count": len(
                    {c.shift_template_id for c in payload.cells if c.shift_template_id is not None}
                ),
            },
        )
    else:
        for cell in payload.cells:
            _ensure_date_in_week(schedule, cell.date, "cells.date")
            existing = _find_existing_assignment(
                db,
                schedule_id=schedule.id,
                employee_id=cell.employee_id,
                day=cell.date,
            )
            if existing is None:
                continue
            ensure_not_past_date(existing.date)
            if existing.employee_id is not None:
                emp = db.get(Employee, existing.employee_id)
                if emp is not None:
                    manager_scope.ensure_employee_access(db, ctx.user, emp)
            before_rows.append(assignment_snapshot(existing))
            after_rows.append(None)
            delete_assignment(db, schedule=schedule, assignment=existing)
            deleted_count += 1
        record_schedule_edit_audit(
            db,
            schedule=schedule,
            action="bulk.unassign",
            edit_date=None,
            reason=payload.reason,
            before={
                "cells": [
                    {"employee_id": c.employee_id, "date": c.date.isoformat()}
                    for c in payload.cells
                ],
                "assignments": before_rows,
            },
            after={
                "cells": [
                    {"employee_id": c.employee_id, "date": c.date.isoformat()}
                    for c in payload.cells
                ],
                "assignments": [],
                "deleted": deleted_count,
            },
            actor_user_id=ctx.user.id,
            actor_role=ctx.user.role_code,
            **_request_meta(req),
        )
        _generic_audit(
            db,
            ctx=ctx,
            req=req,
            action="schedule.bulk_unassign",
            resource_type="schedule",
            resource_id=schedule.id,
            before={"cells": len(payload.cells)},
            after={"deleted": deleted_count},
        )

    db.flush()
    return EditorCellsBulkOut(
        action=payload.action,
        created=created_count,
        updated=updated_count,
        deleted=deleted_count,
        items=items,
    )
