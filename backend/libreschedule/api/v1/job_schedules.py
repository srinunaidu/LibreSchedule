# SPDX-License-Identifier: Apache-2.0
"""Job schedule CRUD/run-now endpoints (V06-S5)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query, Request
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
from libreschedule.api.v1.schemas import (
    JobOut,
    JobScheduleCreateRequest,
    JobScheduleListResponse,
    JobScheduleOut,
    JobScheduleUpdateRequest,
)
from libreschedule.core.audit import write_audit
from libreschedule.models import JobSchedule
from libreschedule.services.job_schedules import (
    create_schedule,
    get_schedule_or_404,
    run_now,
    update_schedule,
)

router = APIRouter(prefix="/job-schedules", tags=["job-schedules"])


def _snapshot(s: JobSchedule) -> dict[str, object]:
    return {
        "id": s.id,
        "name": s.name,
        "kind": s.kind,
        "schedule_type": s.schedule_type,
        "cron_expr": s.cron_expr,
        "interval_minutes": s.interval_minutes,
        "timezone": s.timezone,
        "payload": s.payload,
        "misfire_policy": s.misfire_policy,
        "enabled": s.enabled,
        "next_run_at": s.next_run_at.isoformat() if s.next_run_at else None,
        "last_run_at": s.last_run_at.isoformat() if s.last_run_at else None,
        "last_job_id": s.last_job_id,
        "last_status": s.last_status,
    }


def _report_schedule_audit_action(s: JobSchedule, action: str) -> str | None:
    if s.kind == "reports.export":
        return action
    return None


def _write_report_schedule_audit(
    db: OrmSession,
    *,
    sched: JobSchedule,
    action: str,
    before: dict[str, object] | None,
    after: dict[str, object] | None,
    ctx: AuthContext,
    request: Request,
) -> None:
    mapped = _report_schedule_audit_action(sched, action)
    if not mapped:
        return
    # filter summary only (no secrets/PII beyond IDs)
    payload = sched.payload or {}
    summary = {
        "kind": payload.get("kind") or payload.get("report_kind"),
        "filters": {
            k: payload.get(k)
            for k in ("site_id", "team_id", "date_from", "date_to")
            if k in payload
        },
        "schedule_kind": sched.kind,
    }
    write_audit(
        db,
        action=mapped,
        resource_type="report_schedule",
        resource_id=sched.id,
        before=before,
        after=after if after is not None else summary,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )


@router.get(
    "",
    operation_id="job_schedules_list",
    response_model=JobScheduleListResponse,
    summary="List job schedules",
    openapi_extra={"x-permission": "job_schedules.read"},
)
def list_job_schedules(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_permission("job_schedules.read")),
    db: OrmSession = Depends(get_db),
) -> JobScheduleListResponse:
    total = int(db.scalar(select(func.count()).select_from(JobSchedule)) or 0)
    items = list(
        db.scalars(
            select(JobSchedule).order_by(JobSchedule.id.desc()).limit(limit).offset(offset)
        ).all()
    )
    return JobScheduleListResponse(
        items=[JobScheduleOut.model_validate(i) for i in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    operation_id="job_schedules_create",
    response_model=JobScheduleOut,
    status_code=201,
    summary="Create a job schedule",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "job_schedules.create"},
)
def create_job_schedule(
    body: JobScheduleCreateRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission("job_schedules.create")),
    db: OrmSession = Depends(get_db),
) -> JobScheduleOut:
    sched = create_schedule(db, data=body.model_dump(), actor_user_id=ctx.user.id)
    write_audit(
        db,
        action="job_schedule.create",
        resource_type="job_schedule",
        resource_id=sched.id,
        before=None,
        after=_snapshot(sched),
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    _write_report_schedule_audit(
        db,
        sched=sched,
        action="report.schedule.create",
        before=None,
        after=_snapshot(sched),
        ctx=ctx,
        request=request,
    )
    db.commit()
    db.refresh(sched)
    return JobScheduleOut.model_validate(sched)


@router.get(
    "/{schedule_id}",
    operation_id="job_schedules_get",
    response_model=JobScheduleOut,
    summary="Get a job schedule",
    openapi_extra={"x-permission": "job_schedules.read"},
)
def get_job_schedule(
    schedule_id: int,
    ctx: AuthContext = Depends(require_permission("job_schedules.read")),
    db: OrmSession = Depends(get_db),
) -> JobScheduleOut:
    sched = get_schedule_or_404(db, schedule_id)
    return JobScheduleOut.model_validate(sched)


@router.patch(
    "/{schedule_id}",
    operation_id="job_schedules_update",
    response_model=JobScheduleOut,
    summary="Update a job schedule",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "job_schedules.update"},
)
def update_job_schedule(
    schedule_id: int,
    body: JobScheduleUpdateRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission("job_schedules.update")),
    db: OrmSession = Depends(get_db),
) -> JobScheduleOut:
    sched = get_schedule_or_404(db, schedule_id)
    before = _snapshot(sched)
    sched = update_schedule(db, sched, data=body.model_dump(exclude_unset=True))
    write_audit(
        db,
        action="job_schedule.update",
        resource_type="job_schedule",
        resource_id=sched.id,
        before=before,
        after=_snapshot(sched),
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    _write_report_schedule_audit(
        db,
        sched=sched,
        action="report.schedule.update",
        before=before,
        after=_snapshot(sched),
        ctx=ctx,
        request=request,
    )
    db.commit()
    db.refresh(sched)
    return JobScheduleOut.model_validate(sched)


@router.delete(
    "/{schedule_id}",
    operation_id="job_schedules_delete",
    status_code=204,
    summary="Delete a job schedule",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "job_schedules.delete"},
)
def delete_job_schedule(
    schedule_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("job_schedules.delete")),
    db: OrmSession = Depends(get_db),
) -> None:
    sched = get_schedule_or_404(db, schedule_id)
    before = _snapshot(sched)
    db.delete(sched)
    write_audit(
        db,
        action="job_schedule.delete",
        resource_type="job_schedule",
        resource_id=schedule_id,
        before=before,
        after=None,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    _write_report_schedule_audit(
        db,
        sched=sched,
        action="report.schedule.delete",
        before=before,
        after=None,
        ctx=ctx,
        request=request,
    )
    db.commit()


@router.post(
    "/{schedule_id}/run-now",
    operation_id="job_schedules_run_now",
    response_model=JobOut,
    summary="Run a job schedule immediately",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "job_schedules.run"},
)
def run_job_schedule_now(
    schedule_id: int,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_permission("job_schedules.run")),
    db: OrmSession = Depends(get_db),
) -> JobOut:
    sched = get_schedule_or_404(db, schedule_id)
    before = _snapshot(sched)
    # idempotency_key accepted (contract); run_now uses its own slot-based key.
    _ = idempotency_key
    job = run_now(db, sched, actor_user_id=ctx.user.id)
    write_audit(
        db,
        action="job_schedule.run_now",
        resource_type="job_schedule",
        resource_id=sched.id,
        before=before,
        after={"job_id": job.id, "job_status": job.status, **_snapshot(sched)},
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    _write_report_schedule_audit(
        db,
        sched=sched,
        action="report.schedule.run",
        before=before,
        after={"job_id": job.id, "job_status": job.status, **_snapshot(sched)},
        ctx=ctx,
        request=request,
    )
    db.commit()
    db.refresh(job)
    return JobOut.model_validate(job)
