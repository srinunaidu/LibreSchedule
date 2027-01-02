# SPDX-License-Identifier: Apache-2.0
"""System status and update-check endpoints (B11) + portal update (OPS-1)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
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
    ReleaseNotesOut,
    SystemStatusOut,
    UpdateCheckStatusOut,
)
from libreschedule.core.audit import write_audit
from libreschedule.core.jobs import get_job_or_404
from libreschedule.errors import ProblemError
from libreschedule.models import JobStatus
from libreschedule.services.system_ops import (
    enqueue_system_update,
    enqueue_update_check,
    get_latest_system_update_job,
    get_release_notes,
    get_system_status,
    get_update_check_summary,
    is_update_apply_enabled,
)

router = APIRouter(prefix="/system", tags=["system"])


@router.get(
    "/status",
    operation_id="system_status",
    response_model=SystemStatusOut,
    summary="System status (Admin/Analyst)",
    openapi_extra={"x-permission": "system.read"},
)
def system_status(
    _ctx: AuthContext = Depends(require_permission("system.read")),
    db: OrmSession = Depends(get_db),
) -> SystemStatusOut:
    return SystemStatusOut.model_validate(get_system_status(db))


@router.get(
    "/update-check",
    operation_id="update_check_get",
    response_model=UpdateCheckStatusOut,
    summary="Get cached update-check status (Admin/Analyst)",
    openapi_extra={"x-permission": "update_check.read"},
)
def update_check_get(
    _ctx: AuthContext = Depends(require_permission("update_check.read")),
    db: OrmSession = Depends(get_db),
) -> UpdateCheckStatusOut:
    return UpdateCheckStatusOut.model_validate(get_update_check_summary(db))


@router.post(
    "/update-check",
    operation_id="update_check_run",
    response_model=JobOut,
    status_code=202,
    summary="Trigger update check (Admin only)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "update_check.run"},
)
def update_check_run(
    request: Request,
    ctx: AuthContext = Depends(require_permission("update_check.run")),
    db: OrmSession = Depends(get_db),
) -> JobOut:
    before = get_update_check_summary(db)
    job = enqueue_update_check(db, created_by=ctx.user.id, manual=True)
    write_audit(
        db,
        action="update_check.run",
        resource_type="job",
        resource_id=job.id,
        before={
            "key": "update_check",
            "status": before.get("status"),
            "latest": before.get("latest"),
        },
        after={
            "job_id": job.id,
            "kind": job.kind,
            "status": job.status,
            "scope_key": job.scope_key,
        },
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    return JobOut.model_validate(job)


@router.get(
    "/update/release-notes",
    operation_id="update_release_notes",
    response_model=ReleaseNotesOut,
    summary="Get latest release notes for portal update (Admin only)",
    openapi_extra={"x-permission": "update_apply.read"},
)
def update_release_notes(
    _ctx: AuthContext = Depends(require_permission("update_apply.read")),
) -> ReleaseNotesOut:
    return ReleaseNotesOut.model_validate(get_release_notes())


@router.get(
    "/update/apply/latest",
    operation_id="update_apply_latest",
    response_model=JobOut | None,
    summary="Latest portal update apply job (Admin only)",
    openapi_extra={"x-permission": "update_apply.read"},
)
def update_apply_latest(
    _ctx: AuthContext = Depends(require_permission("update_apply.read")),
    db: OrmSession = Depends(get_db),
) -> JobOut | None:
    job = get_latest_system_update_job(db)
    if job is None:
        return None
    # Ensure it's the expected kind (defensive).
    return JobOut.model_validate(get_job_or_404(db, job.id))


@router.post(
    "/update/apply",
    operation_id="update_apply_run",
    response_model=JobOut,
    status_code=202,
    summary="Trigger portal update on host (Admin only)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "update_apply.run"},
)
def update_apply_run(
    request: Request,
    ctx: AuthContext = Depends(require_permission("update_apply.run")),
    db: OrmSession = Depends(get_db),
) -> JobOut:
    if not is_update_apply_enabled():
        raise ProblemError(
            status=409,
            code="conflict",
            detail="Portal update is disabled (UPDATE_APPLY_ENABLED=false).",
        )
    from libreschedule.services import admin_ops

    admin_ops.ensure_runtime_flag(
        db,
        "portal_updates_enabled",
        "Portal updates are disabled by an administrator.",
    )

    # Reject when an active run exists (app-layer idempotent conflict).
    latest = get_latest_system_update_job(db)
    if latest is not None and latest.status in {JobStatus.QUEUED.value, JobStatus.RUNNING.value}:
        raise ProblemError(
            status=409,
            code="conflict",
            detail="An update is already running.",
        )

    rid = request_id(request)
    before_status = get_system_status(db)
    update_check_before = before_status.get("update_check") or {}
    job = enqueue_system_update(
        db,
        created_by=ctx.user.id,
        request_meta={
            "request_id": rid,
            "ip": client_ip(request),
            "user_agent": client_user_agent(request),
            "actor_role": ctx.user.role_code,
        },
        before={
            "version": before_status.get("version"),
            "git_sha": before_status.get("git_sha"),
            "release": update_check_before.get("current") or before_status.get("version"),
            "latest": update_check_before.get("latest"),
        },
    )
    # Race: scope conflict may return an existing active job created by another request.
    payload = job.payload or {}
    active = job.status in {JobStatus.QUEUED.value, JobStatus.RUNNING.value}
    if active and payload.get("request_id") != rid:
        raise ProblemError(
            status=409,
            code="conflict",
            detail="An update is already running.",
        )

    write_audit(
        db,
        action="system_update.requested",
        resource_type="job",
        resource_id=job.id,
        before=None,
        after={
            "job_id": job.id,
            "kind": job.kind,
            "status": job.status,
            "scope_key": job.scope_key,
        },
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=rid,
    )
    db.flush()
    return JobOut.model_validate(job)
