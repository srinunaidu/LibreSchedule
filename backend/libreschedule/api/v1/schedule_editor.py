# SPDX-License-Identifier: Apache-2.0
"""Advanced schedule editor API (Manager + Admin), with immutable edit audit."""

from __future__ import annotations

from datetime import date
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


class ScheduleEditorOut(BaseModel):
    schedule: ScheduleOut
    assignments: list[AssignmentOut]
    today: date
    editable: bool
    read_only_reason: str | None = None
    days: list[EditorDayOut]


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
    action: Literal["copy_day", "clear_day"]
    source_date: date | None = None
    target_date: date
    replace: bool = False
    reason: str | None = Field(default=None, max_length=1000)


class EditorBulkOut(BaseModel):
    action: str
    target_date: date
    created: int
    deleted: int
    items: list[AssignmentOut]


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
    _ctx: AuthContext = Depends(require_permission("schedule_editor.read")),
    db: OrmSession = Depends(get_db),
) -> ScheduleEditorOut:
    schedule = get_schedule_or_404(db, schedule_id)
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
    return ScheduleEditorOut(
        schedule=ScheduleOut.model_validate(schedule),
        assignments=[AssignmentOut.model_validate(a) for a in assignments],
        today=today,
        editable=editable,
        read_only_reason=reason,
        days=days,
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
    ensure_not_past_date(payload.date)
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
    summary="Bulk schedule editor action (copy day / clear day)",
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
    ensure_draft_schedule(schedule)
    today = editable_today()
    _ensure_date_in_week(schedule, payload.target_date, "target_date")
    ensure_not_past_date(payload.target_date, field="target_date", today=today)

    target_rows = list(
        db.scalars(
            select(ScheduleAssignment).where(
                ScheduleAssignment.schedule_id == schedule.id,
                ScheduleAssignment.date == payload.target_date,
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
            edit_date=payload.target_date,
            reason=payload.reason,
            before={"target_date": payload.target_date.isoformat(), "assignments": before_rows},
            after={
                "target_date": payload.target_date.isoformat(),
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
            before={"date": payload.target_date.isoformat(), "count": len(target_rows)},
            after={"date": payload.target_date.isoformat(), "count": 0},
        )
        db.flush()
        return EditorBulkOut(
            action="clear_day",
            target_date=payload.target_date,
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
    if payload.source_date == payload.target_date:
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
            detail=("Target day already has assignments. Set replace=true to replace them."),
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
    created: list[AssignmentOut] = []
    after_rows: list[dict[str, Any]] = []
    for src in source_rows:
        new_row = add_assignment(
            db,
            schedule=schedule,
            employee_id=src.employee_id,
            shift_template_id=src.shift_template_id,
            day=payload.target_date,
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
        edit_date=payload.target_date,
        reason=payload.reason,
        before={
            "source_date": payload.source_date.isoformat(),
            "target_date": payload.target_date.isoformat(),
            "replace": payload.replace,
            "assignments": before_rows,
        },
        after={
            "source_date": payload.source_date.isoformat(),
            "target_date": payload.target_date.isoformat(),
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
            "target_date": payload.target_date.isoformat(),
            "target_count": len(target_rows),
        },
        after={
            "source_date": payload.source_date.isoformat(),
            "target_date": payload.target_date.isoformat(),
            "created": len(created),
        },
    )
    db.flush()
    return EditorBulkOut(
        action="copy_day",
        target_date=payload.target_date,
        created=len(created),
        deleted=len(target_rows),
        items=created,
    )
