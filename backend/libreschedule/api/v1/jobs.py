# SPDX-License-Identifier: Apache-2.0
"""Job status + cancel endpoints (B04)."""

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
from libreschedule.api.v1.schemas import JobOut
from libreschedule.core.audit import write_audit
from libreschedule.core.jobs import assert_can_access_job, get_job_or_404, request_cancel

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _job_snapshot(job: object) -> dict[str, object]:
    # minimal stable snapshot for audit
    from libreschedule.models import Job

    assert isinstance(job, Job)
    return {
        "id": job.id,
        "kind": job.kind,
        "status": job.status,
        "cancel_requested": job.cancel_requested,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "error": job.error,
    }


@router.get(
    "/{job_id}",
    operation_id="jobs_get",
    response_model=JobOut,
    summary="Get a job by id",
    openapi_extra={"x-permission": "jobs.read"},
)
def get_job(
    job_id: int,
    ctx: AuthContext = Depends(require_permission("jobs.read")),
    db: OrmSession = Depends(get_db),
) -> JobOut:
    job = get_job_or_404(db, job_id)
    assert_can_access_job(role_code=ctx.user.role_code, user_id=ctx.user.id, job=job)
    return JobOut.model_validate(job)


@router.post(
    "/{job_id}/cancel",
    operation_id="jobs_cancel",
    response_model=JobOut,
    summary="Request cooperative cancel of a job",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "jobs.cancel"},
)
def cancel_job(
    job_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("jobs.cancel")),
    db: OrmSession = Depends(get_db),
) -> JobOut:
    job = get_job_or_404(db, job_id)
    assert_can_access_job(role_code=ctx.user.role_code, user_id=ctx.user.id, job=job)
    before = _job_snapshot(job)
    request_cancel(db, job)
    write_audit(
        db,
        action="job.cancel",
        resource_type="job",
        resource_id=job.id,
        before=before,
        after=_job_snapshot(job),
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    return JobOut.model_validate(job)
