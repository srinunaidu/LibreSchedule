# SPDX-License-Identifier: Apache-2.0
"""System status and update-check endpoints (B11)."""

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
from libreschedule.api.v1.schemas import JobOut, SystemStatusOut, UpdateCheckStatusOut
from libreschedule.core.audit import write_audit
from libreschedule.services.system_ops import (
    enqueue_update_check,
    get_system_status,
    get_update_check_summary,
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
