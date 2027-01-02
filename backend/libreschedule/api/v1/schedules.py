# SPDX-License-Identifier: Apache-2.0
"""Schedule store, assignments, /me/schedule, change requests, solver runs, presets (B16)."""

from __future__ import annotations

import base64
from datetime import UTC, date, datetime
from datetime import date as DateOnly
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import (
    AuthContext,
    client_ip,
    client_user_agent,
    get_db,
    request_id,
)
from libreschedule.api.v1.deps_rbac import require_csrf, require_permission
from libreschedule.core.audit import write_audit
from libreschedule.errors import ProblemError
from libreschedule.models.schedule import (
    ChangeRequestKind,
    ChangeRequestStatus,
    Schedule,
    ScheduleAssignment,
    ScheduleChangeRequest,
    ScheduleStatus,
    SolverRun,
)
from libreschedule.models.setting import Setting
from libreschedule.models.workforce import Employee
from libreschedule.services import manager_scope, scheduling_rules
from libreschedule.services.notifications import notify_schedule_published
from libreschedule.services.schedule import (
    add_assignment,
    approve_schedule,
    archive_schedule,
    create_schedule,
    decide_change_request,
    delete_assignment,
    delete_draft_schedule,
    ensure_not_past_date,
    get_schedule_or_404,
    list_assignments,
    list_schedules,
    new_version_from_published,
    publish_schedule,
    reject_schedule_approval,
    submit_schedule_for_approval,
    update_assignment,
)
from libreschedule.services.schedule_audit import (
    assignment_snapshot,
    record_schedule_edit_audit,
    schedule_snapshot,
)
from libreschedule.services.settings import default_for, ensure_known_key, validate_value
from libreschedule.services.solver import (
    enqueue_site_week_solver_run,
    enqueue_solver_run,
    get_solver_run_or_404,
    mark_solver_run_cancelled,
)

router = APIRouter(tags=["schedules"])


def _audit(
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


def _schedule_audit(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    schedule: Schedule | None,
    action: str,
    schedule_id: int | None = None,
    site_id: int | None = None,
    week_start: date | None = None,
    assignment_id: int | None = None,
    edit_date: date | None = None,
    reason: str | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    record_schedule_edit_audit(
        db,
        schedule=schedule,
        schedule_id=schedule_id,
        site_id=site_id,
        week_start=week_start,
        action=action,
        assignment_id=assignment_id,
        edit_date=edit_date,
        reason=reason,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


def _do_publish(
    db: OrmSession,
    *,
    row: Schedule,
    ctx: AuthContext,
    req: Request,
    from_pending: bool,
    action: str = "schedule.publish",
    approval_note: str | None = None,
) -> Schedule:
    schedule_before = schedule_snapshot(row)
    before = {"id": row.id, "status": row.status.value, "version": row.version}
    prior = db.scalar(
        select(Schedule).where(
            Schedule.site_id == row.site_id,
            Schedule.week_start == row.week_start,
            Schedule.status == ScheduleStatus.PUBLISHED,
            Schedule.id != row.id,
        )
    )
    if prior is None and row.supersedes_id is not None:
        prior = db.get(Schedule, row.supersedes_id)
    if from_pending:
        row = approve_schedule(db, schedule=row, actor_user_id=ctx.user.id, note=approval_note)
    else:
        row = publish_schedule(db, schedule=row, actor_user_id=ctx.user.id)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action=action,
        resource_type="schedule",
        resource_id=row.id,
        before=before,
        after={
            "status": row.status.value,
            "published_at": row.published_at.isoformat() if row.published_at else None,
            "approval_note": row.approval_note,
        },
    )
    _schedule_audit(
        db,
        ctx=ctx,
        req=req,
        schedule=row,
        action=action,
        edit_date=row.week_start,
        reason=approval_note,
        before=schedule_before,
        after={
            **schedule_snapshot(row),
            "published_at": row.published_at.isoformat() if row.published_at else None,
        },
    )
    try:
        notify_schedule_published(db, schedule=row, prior_published=prior)
    except Exception:
        import logging

        logging.getLogger(__name__).exception(
            "schedule publish notification hook failed (schedule_id=%s)", row.id
        )
    return row


def _encode_cursor(value: int) -> str:
    return base64.urlsafe_b64encode(str(value).encode()).decode()


def _decode_cursor(cursor: str) -> int:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        return int(raw)
    except Exception as exc:
        raise ProblemError(
            status=400,
            code="validation_error",
            detail="Invalid cursor.",
            errors=[{"field": "cursor", "code": "invalid_cursor", "message": "Invalid cursor"}],
        ) from exc


class ScheduleIn(BaseModel):
    site_id: int
    week_start: date
    notes: str | None = Field(default=None, max_length=2000)


class ScheduleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    site_id: int
    week_start: date
    version: int
    status: ScheduleStatus
    supersedes_id: int | None = None
    solver_run_id: int | None = None
    created_by: int | None = None
    created_at: datetime
    published_by: int | None = None
    published_at: datetime | None = None
    archived_at: datetime | None = None
    notes: str | None = None
    submitted_by: int | None = None
    submitted_at: datetime | None = None
    approval_note: str | None = None


class ScheduleListOut(BaseModel):
    items: list[ScheduleOut]
    total: int
    limit: int
    offset: int


class ApprovalActionIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class BulkPublishIn(BaseModel):
    schedule_ids: list[int] = Field(min_length=1, max_length=100)


class BulkPublishFailure(BaseModel):
    schedule_id: int
    code: str
    detail: str


class BulkPublishOut(BaseModel):
    published: list[ScheduleOut]
    failed: list[BulkPublishFailure]


class AssignmentIn(BaseModel):
    employee_id: int | None = None
    shift_template_id: int
    date: DateOnly
    locked: bool = False
    source: str = Field(default="manual", max_length=64)
    reason: str | None = Field(default=None, max_length=1000)


class AssignmentPatch(BaseModel):
    employee_id: int | None = None
    shift_template_id: int | None = None
    date: DateOnly | None = None
    locked: bool | None = None
    reason: str | None = Field(default=None, max_length=1000)


class AssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    schedule_id: int
    employee_id: int | None = None
    shift_template_id: int
    date: date
    locked: bool
    source: str
    created_by: int | None = None
    updated_at: datetime


class AssignmentListOut(BaseModel):
    items: list[AssignmentOut]


class ChangeRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    site_id: int | None = None
    schedule_id: int | None = None
    week_start: date | None = None
    employee_id: int
    kind: ChangeRequestKind
    status: ChangeRequestStatus
    source_type: str | None = None
    source_id: int | None = None
    requested_by_user_id: int | None = None
    decided_by_user_id: int | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    created_at: datetime
    updated_at: datetime


class ChangeRequestListOut(BaseModel):
    items: list[ChangeRequestOut]
    next_cursor: str | None = None


class ChangeRequestDecisionIn(BaseModel):
    decision_note: str | None = Field(default=None, max_length=2000)


class ChangeRequestDecisionOut(BaseModel):
    change_request: ChangeRequestOut
    draft_schedule: ScheduleOut | None = None


class MeScheduleItem(BaseModel):
    assignment_id: int
    schedule_id: int
    site_id: int
    week_start: date
    date: date
    shift_template_id: int
    source: str
    locked: bool
    change_kind: Literal["new", "changed"] | None = None


class MeScheduleOut(BaseModel):
    items: list[MeScheduleItem]
    next_cursor: str | None = None


class SolverRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    schedule_id: int | None = None
    site_id: int | None = None
    week_start: date | None = None
    status: str
    params: dict[str, Any]
    solver_version: str | None = None
    objective_value: float | None = None
    stats: dict[str, Any] | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


class SolverRunCreateIn(BaseModel):
    schedule_id: int
    team_id: int
    demand_source: str | None = None
    forecast_run_id: int | None = None
    time_limit_s: int | None = Field(default=None, ge=1, le=60)
    max_consecutive_days: int | None = Field(default=None, ge=1, le=7)
    hours_deviation_enabled: bool | None = None


class SolverRunCreateOut(BaseModel):
    solver_run: SolverRunOut
    job_id: int


class SiteWeekSolverRunCreateIn(BaseModel):
    demand_source: str | None = None
    forecast_run_id: int | None = None
    time_limit_s: int | None = Field(default=None, ge=1, le=60)
    max_consecutive_days: int | None = Field(default=None, ge=1, le=7)
    hours_deviation_enabled: bool | None = None
    site_week_time_limit_s: int | None = Field(default=None, ge=1, le=3600)


class GenerateScheduleIn(BaseModel):
    demand_source: str | None = None
    forecast_run_id: int | None = None
    time_limit_s: int | None = Field(default=None, ge=1, le=60)
    max_consecutive_days: int | None = Field(default=None, ge=1, le=7)
    hours_deviation_enabled: bool | None = None
    site_week_time_limit_s: int | None = Field(default=None, ge=1, le=3600)


class ReSolveScheduleIn(BaseModel):
    team_id: int | None = None
    demand_source: str | None = None
    forecast_run_id: int | None = None
    time_limit_s: int | None = Field(default=None, ge=1, le=60)
    max_consecutive_days: int | None = Field(default=None, ge=1, le=7)
    hours_deviation_enabled: bool | None = None
    site_week_time_limit_s: int | None = Field(default=None, ge=1, le=3600)


class WhatIfScheduleIn(BaseModel):
    label: str | None = Field(default=None, max_length=200)
    team_id: int | None = None
    demand_source: str | None = None
    forecast_run_id: int | None = None
    time_limit_s: int | None = Field(default=None, ge=1, le=60)
    max_consecutive_days: int | None = Field(default=None, ge=1, le=7)
    hours_deviation_enabled: bool | None = None
    site_week_time_limit_s: int | None = Field(default=None, ge=1, le=3600)


class WhatIfRunOut(BaseModel):
    source_schedule: ScheduleOut
    solver_run: SolverRunOut
    job_id: int
    baseline: dict[str, Any] | None = None
    what_if: bool = True


class SolverRunListOut(BaseModel):
    items: list[SolverRunOut]
    total: int
    limit: int
    offset: int


class PresetApplyIn(BaseModel):
    preset: Literal["balanced", "fairness_first", "coverage_first", "conservative_overtime"]


PRESETS: dict[str, dict[str, dict[str, Any]]] = {
    "balanced": {
        "schedule.constraints": {
            "max_consecutive_days": 6,
            "max_hours_per_week_default": None,
            "min_rest_hours": 11,
            "fairness_weight_weekends": 1.0,
            "fairness_weight_evenings": 1.0,
            "fairness_weight_hours": 1.0,
            "fairness_weight_overtime": 1.0,
            "overtime_rule": "weekly_over_contracted",
        },
        "solver.defaults": {"time_limit_s": 30, "parallelism_hint": 1, "stability_weight": 1.0},
    },
    "fairness_first": {
        "schedule.constraints": {
            "max_consecutive_days": 5,
            "max_hours_per_week_default": None,
            "min_rest_hours": 11,
            "fairness_weight_weekends": 3.0,
            "fairness_weight_evenings": 3.0,
            "fairness_weight_hours": 2.0,
            "fairness_weight_overtime": 2.0,
            "overtime_rule": "weekly_over_contracted",
        },
        "solver.defaults": {"time_limit_s": 45, "parallelism_hint": 1, "stability_weight": 0.5},
    },
    "coverage_first": {
        "schedule.constraints": {
            "max_consecutive_days": 6,
            "max_hours_per_week_default": None,
            "min_rest_hours": 10,
            "fairness_weight_weekends": 0.5,
            "fairness_weight_evenings": 0.5,
            "fairness_weight_hours": 0.5,
            "fairness_weight_overtime": 0.5,
            "overtime_rule": "weekly_over_contracted",
        },
        "solver.defaults": {"time_limit_s": 30, "parallelism_hint": 1, "stability_weight": 0.5},
    },
    "conservative_overtime": {
        "schedule.constraints": {
            "max_consecutive_days": 5,
            "max_hours_per_week_default": None,
            "min_rest_hours": 12,
            "fairness_weight_weekends": 1.0,
            "fairness_weight_evenings": 1.0,
            "fairness_weight_hours": 2.0,
            "fairness_weight_overtime": 4.0,
            "overtime_rule": "weekly_over_contracted",
        },
        "solver.defaults": {"time_limit_s": 30, "parallelism_hint": 1, "stability_weight": 1.0},
    },
}


# ---- Schedules ----


@router.get(
    "/schedules",
    operation_id="schedules_list",
    summary="List schedules",
    openapi_extra={"x-permission": "schedules.read"},
)
def schedules_list(
    site_id: int | None = None,
    week_start: date | None = None,
    status: ScheduleStatus | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_permission("schedules.read")),
    db: OrmSession = Depends(get_db),
) -> ScheduleListOut:
    allowed = manager_scope.allowed_site_ids(db, ctx.user)
    rows, total = list_schedules(
        db,
        site_id=site_id,
        week_start=week_start,
        status=status,
        limit=limit,
        offset=offset,
        allowed_site_ids=allowed,
    )
    return ScheduleListOut(
        items=[ScheduleOut.model_validate(r) for r in rows], total=total, limit=limit, offset=offset
    )


@router.post(
    "/schedules",
    operation_id="schedules_create",
    summary="Create a draft schedule",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedules.create"},
)
def schedules_create(
    payload: ScheduleIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedules.create")),
    db: OrmSession = Depends(get_db),
) -> ScheduleOut:
    manager_scope.ensure_site_access(db, ctx.user, payload.site_id)
    row = create_schedule(
        db,
        site_id=payload.site_id,
        week_start=payload.week_start,
        created_by=ctx.user.id,
        notes=payload.notes,
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.create",
        resource_type="schedule",
        resource_id=row.id,
        before=None,
        after={
            "site_id": row.site_id,
            "week_start": str(row.week_start),
            "version": row.version,
            "status": row.status.value,
        },
    )
    _schedule_audit(
        db,
        ctx=ctx,
        req=req,
        schedule=row,
        action="schedule.create",
        edit_date=row.week_start,
        before=None,
        after=schedule_snapshot(row),
    )
    db.flush()
    db.refresh(row)
    return ScheduleOut.model_validate(row)


@router.post(
    "/schedules/bulk-publish",
    operation_id="schedules_bulk_publish",
    response_model=BulkPublishOut,
    summary="Publish multiple draft or pending schedules (Admin)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedules.bulk_publish"},
)
def schedules_bulk_publish(
    payload: BulkPublishIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedules.bulk_publish")),
    db: OrmSession = Depends(get_db),
) -> BulkPublishOut:
    published_out: list[ScheduleOut] = []
    failed_out: list[BulkPublishFailure] = []
    seen: set[int] = set()
    for schedule_id in payload.schedule_ids:
        if schedule_id in seen:
            continue
        seen.add(schedule_id)
        row = db.get(Schedule, schedule_id)
        if row is None:
            failed_out.append(
                BulkPublishFailure(
                    schedule_id=schedule_id, code="not_found", detail="Schedule not found."
                )
            )
            continue
        if row.status not in {ScheduleStatus.DRAFT, ScheduleStatus.PENDING_APPROVAL}:
            failed_out.append(
                BulkPublishFailure(
                    schedule_id=schedule_id,
                    code="invalid_transition",
                    detail=f"Schedule status is {row.status.value}; cannot publish.",
                )
            )
            continue
        from_pending = row.status == ScheduleStatus.PENDING_APPROVAL
        try:
            with db.begin_nested():
                published = _do_publish(
                    db,
                    row=row,
                    ctx=ctx,
                    req=req,
                    from_pending=from_pending,
                    action="schedule.publish",
                )
                db.flush()
                published_out.append(ScheduleOut.model_validate(published))
        except ProblemError as exc:
            failed_out.append(
                BulkPublishFailure(
                    schedule_id=schedule_id,
                    code=str(getattr(exc, "code", "conflict")),
                    detail=str(getattr(exc, "detail", str(exc))),
                )
            )
    db.flush()
    return BulkPublishOut(published=published_out, failed=failed_out)


@router.get(
    "/schedules/{schedule_id}",
    operation_id="schedules_get",
    summary="Get a schedule",
    openapi_extra={"x-permission": "schedules.read"},
)
def schedules_get(
    schedule_id: int,
    ctx: AuthContext = Depends(require_permission("schedules.read")),
    db: OrmSession = Depends(get_db),
) -> ScheduleOut:
    schedule = get_schedule_or_404(db, schedule_id)
    manager_scope.ensure_schedule_access(db, ctx.user, schedule)
    return ScheduleOut.model_validate(schedule)


@router.delete(
    "/schedules/{schedule_id}",
    operation_id="schedules_delete",
    summary="Delete a draft schedule",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedules.delete"},
)
def schedules_delete(
    schedule_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedules.delete")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    row = get_schedule_or_404(db, schedule_id)
    manager_scope.ensure_schedule_access(db, ctx.user, row)
    before = {
        "id": row.id,
        "status": row.status.value,
        "site_id": row.site_id,
        "week_start": str(row.week_start),
    }
    snapshot = schedule_snapshot(row)
    week_start_val = row.week_start
    site_id_val = row.site_id
    delete_draft_schedule(db, row)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.delete",
        resource_type="schedule",
        resource_id=schedule_id,
        before=before,
        after=None,
    )
    _schedule_audit(
        db,
        ctx=ctx,
        req=req,
        schedule=None,
        site_id=site_id_val,
        week_start=week_start_val,
        action="schedule.delete",
        before=snapshot,
        after=None,
    )
    return {"deleted": True, "id": schedule_id}


@router.post(
    "/schedules/{schedule_id}/publish",
    operation_id="schedules_publish",
    summary="Publish a draft schedule",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedules.publish"},
)
def schedules_publish(
    schedule_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedules.publish")),
    db: OrmSession = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> ScheduleOut:
    if not idempotency_key:
        raise ProblemError(
            status=400,
            code="validation_error",
            detail="Idempotency-Key header is required.",
            errors=[{"field": "Idempotency-Key", "code": "required"}],
        )
    row = get_schedule_or_404(db, schedule_id)
    manager_scope.ensure_schedule_access(db, ctx.user, row)
    if row.status == ScheduleStatus.PUBLISHED:
        return ScheduleOut.model_validate(row)  # idempotent no-op
    if row.status == ScheduleStatus.PENDING_APPROVAL:
        row = _do_publish(db, row=row, ctx=ctx, req=req, from_pending=True)
    else:
        row = _do_publish(db, row=row, ctx=ctx, req=req, from_pending=False)
    db.flush()
    db.refresh(row)
    return ScheduleOut.model_validate(row)


@router.post(
    "/schedules/{schedule_id}/submit-approval",
    operation_id="schedules_submit_approval",
    response_model=ScheduleOut,
    summary="Submit a draft schedule for Admin approval",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedules.submit_approval"},
)
def schedules_submit_approval(
    schedule_id: int,
    payload: ApprovalActionIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedules.submit_approval")),
    db: OrmSession = Depends(get_db),
) -> ScheduleOut:
    row = get_schedule_or_404(db, schedule_id)
    manager_scope.ensure_schedule_access(db, ctx.user, row)
    schedule_before = schedule_snapshot(row)
    row = submit_schedule_for_approval(
        db, schedule=row, actor_user_id=ctx.user.id, note=payload.note
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.submit_approval",
        resource_type="schedule",
        resource_id=row.id,
        before={"status": schedule_before["status"]},
        after={
            "status": row.status.value,
            "submitted_by": row.submitted_by,
            "approval_note": row.approval_note,
        },
    )
    _schedule_audit(
        db,
        ctx=ctx,
        req=req,
        schedule=row,
        action="schedule.submit_approval",
        edit_date=row.week_start,
        reason=payload.note,
        before=schedule_before,
        after=schedule_snapshot(row),
    )
    db.flush()
    db.refresh(row)
    return ScheduleOut.model_validate(row)


@router.post(
    "/schedules/{schedule_id}/approve",
    operation_id="schedules_approve",
    response_model=ScheduleOut,
    summary="Approve and publish a pending schedule (Admin)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedules.approve"},
)
def schedules_approve(
    schedule_id: int,
    payload: ApprovalActionIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedules.approve")),
    db: OrmSession = Depends(get_db),
) -> ScheduleOut:
    row = get_schedule_or_404(db, schedule_id)
    row = _do_publish(
        db,
        row=row,
        ctx=ctx,
        req=req,
        from_pending=True,
        action="schedule.approve",
        approval_note=payload.note,
    )
    db.flush()
    db.refresh(row)
    return ScheduleOut.model_validate(row)


@router.post(
    "/schedules/{schedule_id}/reject-approval",
    operation_id="schedules_reject_approval",
    response_model=ScheduleOut,
    summary="Reject a pending schedule back to draft (Admin)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedules.reject_approval"},
)
def schedules_reject_approval(
    schedule_id: int,
    payload: ApprovalActionIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedules.reject_approval")),
    db: OrmSession = Depends(get_db),
) -> ScheduleOut:
    row = get_schedule_or_404(db, schedule_id)
    schedule_before = schedule_snapshot(row)
    row = reject_schedule_approval(db, schedule=row, actor_user_id=ctx.user.id, note=payload.note)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.reject_approval",
        resource_type="schedule",
        resource_id=row.id,
        before={"status": schedule_before["status"]},
        after={"status": row.status.value, "approval_note": row.approval_note},
    )
    _schedule_audit(
        db,
        ctx=ctx,
        req=req,
        schedule=row,
        action="schedule.reject_approval",
        edit_date=row.week_start,
        reason=payload.note,
        before=schedule_before,
        after=schedule_snapshot(row),
    )
    db.flush()
    db.refresh(row)
    return ScheduleOut.model_validate(row)


@router.post(
    "/schedules/{schedule_id}/archive",
    operation_id="schedules_archive",
    summary="Archive a published schedule",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedules.update"},
)
def schedules_archive(
    schedule_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedules.update")),
    db: OrmSession = Depends(get_db),
) -> ScheduleOut:
    row = get_schedule_or_404(db, schedule_id)
    manager_scope.ensure_schedule_access(db, ctx.user, row)
    before = {"id": row.id, "status": row.status.value}
    schedule_before = schedule_snapshot(row)
    row = archive_schedule(db, schedule=row)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.archive",
        resource_type="schedule",
        resource_id=row.id,
        before=before,
        after={
            "status": row.status.value,
            "archived_at": row.archived_at.isoformat() if row.archived_at else None,
        },
    )
    _schedule_audit(
        db,
        ctx=ctx,
        req=req,
        schedule=row,
        action="schedule.archive",
        edit_date=row.week_start,
        before=schedule_before,
        after={
            **schedule_snapshot(row),
            "archived_at": row.archived_at.isoformat() if row.archived_at else None,
        },
    )
    db.flush()
    db.refresh(row)
    return ScheduleOut.model_validate(row)


@router.post(
    "/schedules/{schedule_id}/new-version",
    operation_id="schedules_new_version",
    summary="Create a new draft version from a published schedule",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedules.create"},
)
def schedules_new_version(
    schedule_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedules.create")),
    db: OrmSession = Depends(get_db),
) -> ScheduleOut:
    published = get_schedule_or_404(db, schedule_id)
    manager_scope.ensure_schedule_access(db, ctx.user, published)
    draft = new_version_from_published(
        db, published=published, actor_user_id=ctx.user.id, idempotent=False
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.new_version",
        resource_type="schedule",
        resource_id=draft.id,
        before={"source_schedule_id": published.id, "source_version": published.version},
        after={
            "id": draft.id,
            "version": draft.version,
            "supersedes_id": draft.supersedes_id,
            "status": draft.status.value,
        },
    )
    _schedule_audit(
        db,
        ctx=ctx,
        req=req,
        schedule=draft,
        action="schedule.new_version",
        edit_date=draft.week_start,
        before={"source_schedule_id": published.id, "source_version": published.version},
        after={**schedule_snapshot(draft), "supersedes_id": draft.supersedes_id},
    )
    db.flush()
    db.refresh(draft)
    return ScheduleOut.model_validate(draft)


# ---- Assignments ----


@router.get(
    "/schedules/{schedule_id}/assignments",
    operation_id="schedule_assignments_list",
    summary="List schedule assignments",
    openapi_extra={"x-permission": "schedules.read"},
)
def schedule_assignments_list(
    schedule_id: int,
    ctx: AuthContext = Depends(require_permission("schedules.read")),
    db: OrmSession = Depends(get_db),
) -> AssignmentListOut:
    schedule = get_schedule_or_404(db, schedule_id)
    manager_scope.ensure_schedule_access(db, ctx.user, schedule)
    rows = list_assignments(db, schedule_id=schedule_id)
    return AssignmentListOut(items=[AssignmentOut.model_validate(r) for r in rows])


@router.post(
    "/schedules/{schedule_id}/assignments",
    operation_id="schedule_assignments_create",
    summary="Create a draft schedule assignment (or open shift)",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedules.update"},
)
def schedule_assignments_create(
    schedule_id: int,
    payload: AssignmentIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedules.update")),
    db: OrmSession = Depends(get_db),
) -> AssignmentOut:
    schedule = get_schedule_or_404(db, schedule_id)
    manager_scope.ensure_schedule_access(db, ctx.user, schedule)
    ensure_not_past_date(payload.date)
    if payload.employee_id is not None:
        emp = db.get(Employee, payload.employee_id)
        if emp is not None:
            manager_scope.ensure_employee_access(db, ctx.user, emp)
    scheduling_rules.check_assignment_rules(
        db,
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
    snapshot = assignment_snapshot(row)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.edit",
        resource_type="schedule_assignment",
        resource_id=row.id,
        before=None,
        after={**snapshot, "reason": payload.reason},
    )
    _schedule_audit(
        db,
        ctx=ctx,
        req=req,
        schedule=schedule,
        action="assignment.create",
        assignment_id=row.id,
        edit_date=row.date,
        reason=payload.reason,
        before=None,
        after=snapshot,
    )
    db.flush()
    db.refresh(row)
    return AssignmentOut.model_validate(row)


@router.patch(
    "/schedules/{schedule_id}/assignments/{assignment_id}",
    operation_id="schedule_assignments_update",
    summary="Update a draft schedule assignment",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedules.update"},
)
def schedule_assignments_update(
    schedule_id: int,
    assignment_id: int,
    payload: AssignmentPatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedules.update")),
    db: OrmSession = Depends(get_db),
) -> AssignmentOut:
    schedule = get_schedule_or_404(db, schedule_id)
    manager_scope.ensure_schedule_access(db, ctx.user, schedule)
    row = db.get(ScheduleAssignment, assignment_id)
    if row is None or row.schedule_id != schedule.id:
        raise ProblemError(status=404, code="not_found", detail="Assignment not found.")
    ensure_not_past_date(row.date)
    fields = payload.model_fields_set
    new_date = payload.date if payload.date is not None else row.date
    ensure_not_past_date(new_date)
    if "shift_template_id" in fields and payload.shift_template_id is None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="shift_template_id cannot be null.",
            errors=[{"field": "shift_template_id", "code": "invalid"}],
        )
    new_employee_id = payload.employee_id if "employee_id" in fields else row.employee_id
    new_template_id = payload.shift_template_id or row.shift_template_id
    if new_employee_id is not None:
        emp = db.get(Employee, new_employee_id)
        if emp is not None:
            manager_scope.ensure_employee_access(db, ctx.user, emp)
    scheduling_rules.check_assignment_rules(
        db,
        employee_id=new_employee_id,
        shift_template_id=new_template_id,
        day=new_date,
    )
    before = assignment_snapshot(row)
    row = update_assignment(
        db,
        schedule=schedule,
        assignment=row,
        employee_id=new_employee_id,
        shift_template_id=new_template_id,
        day=new_date,
        locked=payload.locked,
    )
    after = assignment_snapshot(row)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.edit",
        resource_type="schedule_assignment",
        resource_id=row.id,
        before=before,
        after={**after, "reason": payload.reason},
    )
    _schedule_audit(
        db,
        ctx=ctx,
        req=req,
        schedule=schedule,
        action="assignment.update",
        assignment_id=row.id,
        edit_date=row.date,
        reason=payload.reason,
        before=before,
        after=after,
    )
    db.flush()
    db.refresh(row)
    return AssignmentOut.model_validate(row)


@router.delete(
    "/schedules/{schedule_id}/assignments/{assignment_id}",
    operation_id="schedule_assignments_delete",
    summary="Delete a draft schedule assignment",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedules.update"},
)
def schedule_assignments_delete(
    schedule_id: int,
    assignment_id: int,
    req: Request,
    reason: str | None = Query(default=None, max_length=1000),
    ctx: AuthContext = Depends(require_permission("schedules.update")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    schedule = get_schedule_or_404(db, schedule_id)
    manager_scope.ensure_schedule_access(db, ctx.user, schedule)
    row = db.get(ScheduleAssignment, assignment_id)
    if row is None or row.schedule_id != schedule.id:
        raise ProblemError(status=404, code="not_found", detail="Assignment not found.")
    ensure_not_past_date(row.date)
    before = assignment_snapshot(row)
    edit_date = row.date
    delete_assignment(db, schedule=schedule, assignment=row)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.edit",
        resource_type="schedule_assignment",
        resource_id=assignment_id,
        before=before,
        after=None,
    )
    _schedule_audit(
        db,
        ctx=ctx,
        req=req,
        schedule=schedule,
        action="assignment.delete",
        edit_date=edit_date,
        reason=reason,
        before=before,
        after=None,
    )
    return {"deleted": True, "id": assignment_id}


# ---- /me/schedule (published-only, self-scoped) ----


@router.get(
    "/me/schedule",
    operation_id="me_schedule_list",
    summary="List my published schedule assignments",
    openapi_extra={"x-permission": "schedules.read_self"},
)
def me_schedule_list(
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    site_id: int | None = None,
    cursor: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_permission("schedules.read_self")),
    db: OrmSession = Depends(get_db),
) -> MeScheduleOut:
    if ctx.user.employee_id is None:
        raise ProblemError(
            status=404, code="not_found", detail="No employee record linked to this user."
        )
    stmt = (
        select(ScheduleAssignment, Schedule)
        .join(Schedule, Schedule.id == ScheduleAssignment.schedule_id)
        .where(
            ScheduleAssignment.employee_id == ctx.user.employee_id,
            Schedule.status == ScheduleStatus.PUBLISHED,
        )
    )
    if from_date is not None:
        stmt = stmt.where(ScheduleAssignment.date >= from_date)
    if to_date is not None:
        stmt = stmt.where(ScheduleAssignment.date <= to_date)
    if site_id is not None:
        stmt = stmt.where(Schedule.site_id == site_id)
    if cursor is not None:
        cursor_id = _decode_cursor(cursor)
        stmt = stmt.where(ScheduleAssignment.id > cursor_id)
    stmt = stmt.order_by(ScheduleAssignment.date.asc(), ScheduleAssignment.id.asc()).limit(
        limit + 1
    )
    rows = list(db.execute(stmt).all())
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = _encode_cursor(rows[-1][0].id)

    # B21: change/new badges from diff vs prior PUBLISHED version (same site/week).
    prior_cache: dict[int, dict[tuple[int, str], int] | None] = {}

    def _prior_map(schedule: Schedule) -> dict[tuple[int, str], int] | None:
        # {(employee_id,date_iso): shift_template_id} for prior published version.
        if schedule.id in prior_cache:
            return prior_cache[schedule.id]
        prior = None
        if schedule.supersedes_id is not None:
            candidate = db.get(Schedule, schedule.supersedes_id)
            if candidate is not None and candidate.status == ScheduleStatus.PUBLISHED:
                prior = candidate
        if prior is None:
            prior = db.scalar(
                select(Schedule)
                .where(
                    Schedule.site_id == schedule.site_id,
                    Schedule.week_start == schedule.week_start,
                    Schedule.version < schedule.version,
                    Schedule.status == ScheduleStatus.PUBLISHED,
                )
                .order_by(Schedule.version.desc())
                .limit(1)
            )
        if prior is None:
            prior_cache[schedule.id] = None
            return None
        amap: dict[tuple[int, str], int] = {}
        for pa in db.scalars(
            select(ScheduleAssignment).where(
                ScheduleAssignment.schedule_id == prior.id,
                ScheduleAssignment.employee_id == ctx.user.employee_id,
            )
        ).all():
            if pa.employee_id is None or pa.shift_template_id is None:
                continue
            amap[(pa.employee_id, pa.date.isoformat())] = pa.shift_template_id
        prior_cache[schedule.id] = amap
        return amap

    items: list[MeScheduleItem] = []
    for a, s in rows:
        change_kind: Literal["new", "changed"] | None = None
        pmap = _prior_map(s)
        if pmap is None:
            change_kind = "new"
        else:
            if a.employee_id is None or a.shift_template_id is None:
                continue
            key = (a.employee_id, a.date.isoformat())
            prev = pmap.get(key)
            if prev is None:
                change_kind = "new"
            elif prev != a.shift_template_id:
                change_kind = "changed"
        items.append(
            MeScheduleItem(
                assignment_id=a.id,
                schedule_id=s.id,
                site_id=s.site_id,
                week_start=s.week_start,
                date=a.date,
                shift_template_id=a.shift_template_id,
                source=a.source,
                locked=a.locked,
                change_kind=change_kind,
            )
        )
    return MeScheduleOut(items=items, next_cursor=next_cursor)


@router.get(
    "/me/schedule/assignments/{assignment_id}",
    operation_id="me_schedule_get",
    summary="Get one of my published schedule assignments",
    openapi_extra={"x-permission": "schedules.read_self"},
)
def me_schedule_get(
    assignment_id: int,
    ctx: AuthContext = Depends(require_permission("schedules.read_self")),
    db: OrmSession = Depends(get_db),
) -> MeScheduleItem:
    if ctx.user.employee_id is None:
        raise ProblemError(
            status=404, code="not_found", detail="No employee record linked to this user."
        )
    row = db.execute(
        select(ScheduleAssignment, Schedule)
        .join(Schedule, Schedule.id == ScheduleAssignment.schedule_id)
        .where(
            ScheduleAssignment.id == assignment_id,
            ScheduleAssignment.employee_id == ctx.user.employee_id,
            Schedule.status == ScheduleStatus.PUBLISHED,
        )
    ).first()
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Assignment not found.")
    a, s = row
    # B21 change badge
    change_kind: Literal["new", "changed"] | None = None
    prior = None
    if s.supersedes_id is not None:
        prior = db.get(Schedule, s.supersedes_id)
    if prior is None:
        prior = db.scalar(
            select(Schedule)
            .where(
                Schedule.site_id == s.site_id,
                Schedule.week_start == s.week_start,
                Schedule.version < s.version,
            )
            .order_by(Schedule.version.desc())
            .limit(1)
        )
    if prior is None:
        change_kind = "new"
    else:
        prev = db.scalar(
            select(ScheduleAssignment).where(
                ScheduleAssignment.schedule_id == prior.id,
                ScheduleAssignment.employee_id == ctx.user.employee_id,
                ScheduleAssignment.date == a.date,
            )
        )
        if prev is None:
            change_kind = "new"
        elif int(prev.shift_template_id) != int(a.shift_template_id):
            change_kind = "changed"
    return MeScheduleItem(
        assignment_id=a.id,
        schedule_id=s.id,
        site_id=s.site_id,
        week_start=s.week_start,
        date=a.date,
        shift_template_id=a.shift_template_id,
        source=a.source,
        locked=a.locked,
        change_kind=change_kind,
    )


# ---- Schedule change requests ----


@router.get(
    "/schedule-change-requests",
    operation_id="schedule_change_requests_list",
    summary="List schedule change requests",
    openapi_extra={"x-permission": "schedule_change_requests.read"},
)
def schedule_change_requests_list(
    status: ChangeRequestStatus | None = None,
    employee_id: int | None = None,
    site_id: int | None = None,
    cursor: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    _ctx: AuthContext = Depends(require_permission("schedule_change_requests.read")),
    db: OrmSession = Depends(get_db),
) -> ChangeRequestListOut:
    stmt = select(ScheduleChangeRequest)
    if status is not None:
        stmt = stmt.where(ScheduleChangeRequest.status == status)
    if employee_id is not None:
        stmt = stmt.where(ScheduleChangeRequest.employee_id == employee_id)
    if site_id is not None:
        stmt = stmt.where(ScheduleChangeRequest.site_id == site_id)
    if cursor is not None:
        stmt = stmt.where(ScheduleChangeRequest.id > _decode_cursor(cursor))
    stmt = stmt.order_by(ScheduleChangeRequest.id.asc()).limit(limit + 1)
    rows = list(db.scalars(stmt).all())
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = _encode_cursor(rows[-1].id)
    return ChangeRequestListOut(
        items=[ChangeRequestOut.model_validate(r) for r in rows], next_cursor=next_cursor
    )


@router.get(
    "/schedule-change-requests/{request_id}",
    operation_id="schedule_change_requests_get",
    summary="Get a schedule change request",
    openapi_extra={"x-permission": "schedule_change_requests.read"},
)
def schedule_change_requests_get(
    request_id: int,
    _ctx: AuthContext = Depends(require_permission("schedule_change_requests.read")),
    db: OrmSession = Depends(get_db),
) -> ChangeRequestOut:
    row = db.get(ScheduleChangeRequest, request_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Change request not found.")
    return ChangeRequestOut.model_validate(row)


@router.post(
    "/schedule-change-requests/{request_id}/approve",
    operation_id="schedule_change_requests_approve",
    summary="Approve a schedule change request (creates draft version idempotently)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedule_change_requests.decide"},
)
def schedule_change_requests_approve(
    request_id: int,
    payload: ChangeRequestDecisionIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedule_change_requests.decide")),
    db: OrmSession = Depends(get_db),
) -> ChangeRequestDecisionOut:
    row = db.get(ScheduleChangeRequest, request_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Change request not found.")
    before = {"id": row.id, "status": row.status.value}
    row, draft, draft_created = decide_change_request(
        db, req=row, approve=True, actor_user_id=ctx.user.id, decision_note=payload.decision_note
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule_change_request.decide",
        resource_type="schedule_change_request",
        resource_id=row.id,
        before=before,
        after={
            "status": row.status.value,
            "decision": "approved",
            "draft_schedule_id": draft.id if draft else None,
        },
    )
    if draft is not None and draft_created:
        _audit(
            db,
            ctx=ctx,
            req=req,
            action="schedule.new_version",
            resource_type="schedule",
            resource_id=draft.id,
            before={
                "source_schedule_id": row.schedule_id,
                "trigger": "schedule_change_request.approve",
            },
            after={
                "id": draft.id,
                "version": draft.version,
                "supersedes_id": draft.supersedes_id,
                "status": draft.status.value,
            },
        )
    db.flush()
    db.refresh(row)
    if draft is not None:
        db.refresh(draft)
    return ChangeRequestDecisionOut(
        change_request=ChangeRequestOut.model_validate(row),
        draft_schedule=ScheduleOut.model_validate(draft) if draft else None,
    )


@router.post(
    "/schedule-change-requests/{request_id}/reject",
    operation_id="schedule_change_requests_reject",
    summary="Reject a schedule change request",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedule_change_requests.decide"},
)
def schedule_change_requests_reject(
    request_id: int,
    payload: ChangeRequestDecisionIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedule_change_requests.decide")),
    db: OrmSession = Depends(get_db),
) -> ChangeRequestDecisionOut:
    row = db.get(ScheduleChangeRequest, request_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Change request not found.")
    before = {"id": row.id, "status": row.status.value}
    row, _draft, _draft_created = decide_change_request(
        db, req=row, approve=False, actor_user_id=ctx.user.id, decision_note=payload.decision_note
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule_change_request.decide",
        resource_type="schedule_change_request",
        resource_id=row.id,
        before=before,
        after={"status": row.status.value, "decision": "rejected"},
    )
    db.flush()
    db.refresh(row)
    return ChangeRequestDecisionOut(
        change_request=ChangeRequestOut.model_validate(row), draft_schedule=None
    )


@router.get(
    "/me/schedule-change-requests",
    operation_id="me_schedule_change_requests_list",
    summary="List my schedule change requests",
    openapi_extra={"x-permission": "schedule_change_requests.read_self"},
)
def me_schedule_change_requests_list(
    cursor: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_permission("schedule_change_requests.read_self")),
    db: OrmSession = Depends(get_db),
) -> ChangeRequestListOut:
    if ctx.user.employee_id is None:
        raise ProblemError(
            status=404, code="not_found", detail="No employee record linked to this user."
        )
    stmt = select(ScheduleChangeRequest).where(
        ScheduleChangeRequest.employee_id == ctx.user.employee_id
    )
    if cursor is not None:
        stmt = stmt.where(ScheduleChangeRequest.id > _decode_cursor(cursor))
    stmt = stmt.order_by(ScheduleChangeRequest.id.asc()).limit(limit + 1)
    rows = list(db.scalars(stmt).all())
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = _encode_cursor(rows[-1].id)
    return ChangeRequestListOut(
        items=[ChangeRequestOut.model_validate(r) for r in rows], next_cursor=next_cursor
    )


# ---- Solver runs (read-only in B16) ----


@router.get(
    "/solver-runs",
    operation_id="solver_runs_list",
    summary="List solver runs",
    openapi_extra={"x-permission": "solver_runs.read"},
)
def solver_runs_list(
    schedule_id: int | None = None,
    site_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _ctx: AuthContext = Depends(require_permission("solver_runs.read")),
    db: OrmSession = Depends(get_db),
) -> SolverRunListOut:
    stmt = select(SolverRun)
    count_stmt = select(func.count()).select_from(SolverRun)
    if schedule_id is not None:
        stmt = stmt.where(SolverRun.schedule_id == schedule_id)
        count_stmt = count_stmt.where(SolverRun.schedule_id == schedule_id)
    if site_id is not None:
        stmt = stmt.where(SolverRun.site_id == site_id)
        count_stmt = count_stmt.where(SolverRun.site_id == site_id)
    total = int(db.scalar(count_stmt) or 0)
    rows = list(db.scalars(stmt.order_by(SolverRun.id.desc()).limit(limit).offset(offset)).all())
    return SolverRunListOut(
        items=[SolverRunOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/solver-runs/{solver_run_id}",
    operation_id="solver_runs_get",
    summary="Get a solver run",
    openapi_extra={"x-permission": "solver_runs.read"},
)
def solver_runs_get(
    solver_run_id: int,
    _ctx: AuthContext = Depends(require_permission("solver_runs.read")),
    db: OrmSession = Depends(get_db),
) -> SolverRunOut:
    row = db.get(SolverRun, solver_run_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Solver run not found.")
    return SolverRunOut.model_validate(row)


@router.post(
    "/solver-runs",
    operation_id="solver_runs_create",
    summary="Start a solver run",
    status_code=202,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "solver_runs.start"},
)
def solver_runs_create(
    payload: SolverRunCreateIn,
    req: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_permission("solver_runs.start")),
    db: OrmSession = Depends(get_db),
) -> SolverRunCreateOut:
    if not idempotency_key:
        raise ProblemError(
            status=400,
            code="validation_error",
            detail="Idempotency-Key header is required.",
            errors=[{"field": "Idempotency-Key", "code": "required"}],
        )
    params: dict[str, Any] = {
        "demand_source": payload.demand_source,
        "forecast_run_id": payload.forecast_run_id,
        "time_limit_s": payload.time_limit_s,
        "max_consecutive_days": payload.max_consecutive_days,
    }
    if payload.hours_deviation_enabled is not None:
        params["hours_deviation_enabled"] = payload.hours_deviation_enabled
    params = {k: v for k, v in params.items() if v is not None}
    params["idempotency_key"] = idempotency_key

    run, job = enqueue_solver_run(
        db,
        schedule_id=payload.schedule_id,
        team_id=payload.team_id,
        created_by=ctx.user.id,
        params=params,
        idempotency_key=idempotency_key,
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="solver.start",
        resource_type="solver_run",
        resource_id=run.id,
        before=None,
        after={
            "id": run.id,
            "schedule_id": run.schedule_id,
            "team_id": payload.team_id,
            "status": run.status,
            "job_id": job.id,
            "params": run.params,
        },
    )
    db.flush()
    db.refresh(run)
    return SolverRunCreateOut(solver_run=SolverRunOut.model_validate(run), job_id=job.id)


@router.post(
    "/solver-runs/{solver_run_id}/cancel",
    operation_id="solver_runs_cancel",
    summary="Cancel a solver run",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "solver_runs.cancel"},
)
def solver_runs_cancel(
    solver_run_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("solver_runs.cancel")),
    db: OrmSession = Depends(get_db),
) -> SolverRunOut:
    from libreschedule.core.jobs import request_cancel as request_job_cancel
    from libreschedule.models.job import Job

    run = get_solver_run_or_404(db, solver_run_id)
    before = {"id": run.id, "status": run.status}
    # request cancel on linked job if any
    job_id = (run.params or {}).get("job_id") if isinstance(run.params, dict) else None
    if isinstance(job_id, int):
        job = db.get(Job, job_id)
        if job is not None:
            # job may already be terminal; still mark run cancelled if not terminal
            import contextlib

            with contextlib.suppress(ProblemError):
                request_job_cancel(db, job)
    run = mark_solver_run_cancelled(db, solver_run_id)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="solver.cancel",
        resource_type="solver_run",
        resource_id=run.id,
        before=before,
        after={"id": run.id, "status": run.status, "job_id": job_id},
    )
    db.flush()
    db.refresh(run)
    return SolverRunOut.model_validate(run)


@router.post(
    "/schedules/{schedule_id}/solve",
    operation_id="schedules_solve_site_week",
    summary="Start a site-week solver orchestration run",
    status_code=202,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "solver_runs.start"},
)
def schedules_solve_site_week(
    schedule_id: int,
    payload: SiteWeekSolverRunCreateIn,
    req: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_permission("solver_runs.start")),
    db: OrmSession = Depends(get_db),
) -> SolverRunCreateOut:
    if not idempotency_key:
        raise ProblemError(
            status=400,
            code="validation_error",
            detail="Idempotency-Key header is required.",
            errors=[{"field": "Idempotency-Key", "code": "required"}],
        )
    params: dict[str, Any] = {
        "demand_source": payload.demand_source,
        "forecast_run_id": payload.forecast_run_id,
        "time_limit_s": payload.time_limit_s,
        "max_consecutive_days": payload.max_consecutive_days,
        "site_week_time_limit_s": payload.site_week_time_limit_s,
    }
    if payload.hours_deviation_enabled is not None:
        params["hours_deviation_enabled"] = payload.hours_deviation_enabled
    params = {k: v for k, v in params.items() if v is not None}
    params["idempotency_key"] = idempotency_key

    run, job = enqueue_site_week_solver_run(
        db,
        schedule_id=schedule_id,
        created_by=ctx.user.id,
        params=params,
        idempotency_key=idempotency_key,
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="solver.start",
        resource_type="solver_run",
        resource_id=run.id,
        before=None,
        after={
            "id": run.id,
            "schedule_id": run.schedule_id,
            "kind": "site_week",
            "status": run.status,
            "job_id": job.id,
        },
    )
    db.flush()
    db.refresh(run)
    return SolverRunCreateOut(solver_run=SolverRunOut.model_validate(run), job_id=job.id)


# ---- V06-S6: Generate / Re-solve / What-if ----


def _solver_params_from_body(payload: Any, *, idempotency_key: str) -> dict[str, Any]:
    params: dict[str, Any] = {
        "demand_source": getattr(payload, "demand_source", None),
        "forecast_run_id": getattr(payload, "forecast_run_id", None),
        "time_limit_s": getattr(payload, "time_limit_s", None),
        "max_consecutive_days": getattr(payload, "max_consecutive_days", None),
        "site_week_time_limit_s": getattr(payload, "site_week_time_limit_s", None),
    }
    hours_deviation_enabled = getattr(payload, "hours_deviation_enabled", None)
    if hours_deviation_enabled is not None:
        params["hours_deviation_enabled"] = hours_deviation_enabled
    params = {k: v for k, v in params.items() if v is not None}
    params["idempotency_key"] = idempotency_key
    return params


@router.post(
    "/schedules/{schedule_id}/generate",
    operation_id="schedules_generate",
    summary="Generate schedule (enqueue site-week solver run for draft)",
    status_code=202,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "solver_runs.start"},
)
def schedules_generate(
    schedule_id: int,
    payload: GenerateScheduleIn,
    req: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_permission("solver_runs.start")),
    db: OrmSession = Depends(get_db),
) -> SolverRunCreateOut:
    if not idempotency_key:
        raise ProblemError(
            status=400,
            code="validation_error",
            detail="Idempotency-Key header is required.",
            errors=[{"field": "Idempotency-Key", "code": "required"}],
        )
    schedule = get_schedule_or_404(db, schedule_id)
    if schedule.status != ScheduleStatus.DRAFT:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Generate is allowed only for draft schedules.",
        )
    params = _solver_params_from_body(payload, idempotency_key=idempotency_key)
    params["action"] = "generate"
    run, job = enqueue_site_week_solver_run(
        db,
        schedule_id=schedule.id,
        created_by=ctx.user.id,
        params=params,
        idempotency_key=idempotency_key,
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.generate",
        resource_type="solver_run",
        resource_id=run.id,
        before=None,
        after={
            "id": run.id,
            "schedule_id": schedule.id,
            "kind": "site_week",
            "status": run.status,
            "job_id": job.id,
            "action": "generate",
            "demand_source": params.get("demand_source"),
            "forecast_run_id": params.get("forecast_run_id"),
        },
    )
    db.flush()
    db.refresh(run)
    return SolverRunCreateOut(solver_run=SolverRunOut.model_validate(run), job_id=job.id)


@router.post(
    "/schedules/{schedule_id}/re-solve",
    operation_id="schedules_re_solve",
    summary="Re-solve a draft schedule (site-week or selected team-week)",
    status_code=202,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "solver_runs.start"},
)
def schedules_re_solve(
    schedule_id: int,
    payload: ReSolveScheduleIn,
    req: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_permission("solver_runs.start")),
    db: OrmSession = Depends(get_db),
) -> SolverRunCreateOut:
    if not idempotency_key:
        raise ProblemError(
            status=400,
            code="validation_error",
            detail="Idempotency-Key header is required.",
            errors=[{"field": "Idempotency-Key", "code": "required"}],
        )
    schedule = get_schedule_or_404(db, schedule_id)
    if schedule.status != ScheduleStatus.DRAFT:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Re-solve is allowed only for draft schedules.",
        )
    params = _solver_params_from_body(payload, idempotency_key=idempotency_key)
    params["action"] = "re_solve"

    if payload.team_id is not None:
        run, job = enqueue_solver_run(
            db,
            schedule_id=schedule.id,
            team_id=payload.team_id,
            created_by=ctx.user.id,
            params=params,
            idempotency_key=idempotency_key,
        )
        kind = "team_week"
    else:
        run, job = enqueue_site_week_solver_run(
            db,
            schedule_id=schedule.id,
            created_by=ctx.user.id,
            params=params,
            idempotency_key=idempotency_key,
        )
        kind = "site_week"

    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.re_solve",
        resource_type="solver_run",
        resource_id=run.id,
        before=None,
        after={
            "id": run.id,
            "schedule_id": schedule.id,
            "team_id": payload.team_id,
            "kind": kind,
            "status": run.status,
            "job_id": job.id,
            "action": "re_solve",
            "demand_source": params.get("demand_source"),
            "forecast_run_id": params.get("forecast_run_id"),
        },
    )
    db.flush()
    db.refresh(run)
    return SolverRunCreateOut(solver_run=SolverRunOut.model_validate(run), job_id=job.id)


@router.post(
    "/schedules/{schedule_id}/what-if",
    operation_id="schedules_what_if",
    summary="Run a what-if solver scenario without mutating schedule assignments",
    status_code=202,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "solver_runs.start"},
)
def schedules_what_if(
    schedule_id: int,
    payload: WhatIfScheduleIn,
    req: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_permission("solver_runs.start")),
    db: OrmSession = Depends(get_db),
) -> WhatIfRunOut:
    if not idempotency_key:
        raise ProblemError(
            status=400,
            code="validation_error",
            detail="Idempotency-Key header is required.",
            errors=[{"field": "Idempotency-Key", "code": "required"}],
        )
    schedule = get_schedule_or_404(db, schedule_id)
    if schedule.status != ScheduleStatus.DRAFT:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="What-if is allowed only for draft schedules.",
        )

    # Baseline snapshot for comparison (no mutation).
    assignments = list_assignments(db, schedule_id=schedule.id)
    baseline = {
        "assigned_count": sum(1 for a in assignments if a.employee_id is not None),
        "open_shift_count": sum(1 for a in assignments if a.employee_id is None),
        "locked_count": sum(1 for a in assignments if a.locked),
        "total_count": len(assignments),
    }

    params = _solver_params_from_body(payload, idempotency_key=idempotency_key)
    params["action"] = "what_if"
    params["what_if"] = True
    params["what_if_label"] = (payload.label or "What-if scenario").strip()[:200]
    params["what_if_source_schedule_id"] = schedule.id

    if payload.team_id is not None:
        run, job = enqueue_solver_run(
            db,
            schedule_id=schedule.id,
            team_id=payload.team_id,
            created_by=ctx.user.id,
            params=params,
            idempotency_key=idempotency_key,
        )
        kind = "team_week"
    else:
        run, job = enqueue_site_week_solver_run(
            db,
            schedule_id=schedule.id,
            created_by=ctx.user.id,
            params=params,
            idempotency_key=idempotency_key,
        )
        kind = "site_week"

    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule.what_if",
        resource_type="solver_run",
        resource_id=run.id,
        before={"schedule_id": schedule.id, "baseline": baseline},
        after={
            "id": run.id,
            "schedule_id": schedule.id,
            "team_id": payload.team_id,
            "kind": kind,
            "status": run.status,
            "job_id": job.id,
            "action": "what_if",
            "what_if_label": params["what_if_label"],
            "demand_source": params.get("demand_source"),
            "forecast_run_id": params.get("forecast_run_id"),
        },
    )
    db.flush()
    db.refresh(run)
    return WhatIfRunOut(
        source_schedule=ScheduleOut.model_validate(schedule),
        solver_run=SolverRunOut.model_validate(run),
        job_id=job.id,
        baseline=baseline,
        what_if=True,
    )


# ---- Presets ----


@router.post(
    "/schedule-presets/apply",
    operation_id="schedule_presets_apply",
    summary="Apply a named schedule/solver settings preset",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedule_presets.apply"},
)
def schedule_presets_apply(
    payload: PresetApplyIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedule_presets.apply")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    preset = PRESETS[payload.preset]
    applied: dict[str, Any] = {}
    for key, value in preset.items():
        ensure_known_key(key)
        validated = validate_value(key, value)
        row = db.get(Setting, key)
        before = (
            {"key": key, "value": row.value}
            if row is not None
            else {"key": key, "value": default_for(key), "is_default": True}
        )
        now = datetime.now(UTC)
        if row is None:
            row = Setting(key=key, value=validated, updated_by=ctx.user.id, updated_at=now)
            db.add(row)
        else:
            row.value = validated
            row.updated_by = ctx.user.id
            row.updated_at = now
        db.flush()
        _audit(
            db,
            ctx=ctx,
            req=req,
            action="settings.update",
            resource_type="setting",
            resource_id=None,
            before=before,
            after={"key": key, "value": validated, "preset": payload.preset},
        )
        applied[key] = validated
    db.flush()
    return {"preset": payload.preset, "applied": applied}
