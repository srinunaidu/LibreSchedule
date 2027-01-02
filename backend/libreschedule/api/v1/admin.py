# SPDX-License-Identifier: Apache-2.0
"""Admin center APIs: jobs, sessions, announcements, runtime, overview, exports."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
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
from libreschedule.api.v1.schemas import JobOut
from libreschedule.core.audit import write_audit
from libreschedule.core.jobs import get_job_or_404, request_cancel
from libreschedule.core.sessions import revoke_session, revoke_user_sessions
from libreschedule.errors import ProblemError
from libreschedule.models import Announcement, Job, Role, Session, Setting, Site, Team, User
from libreschedule.services import admin_ops
from libreschedule.services.settings import default_for, validate_value

router = APIRouter(prefix="/admin", tags=["admin"])
me_router = APIRouter(prefix="/me", tags=["me"])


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


# --- Admin jobs -------------------------------------------------------------


class AdminJobListOut(BaseModel):
    items: list[JobOut]
    total: int
    page: int
    page_size: int


@router.get(
    "/jobs",
    operation_id="admin_jobs_list",
    response_model=AdminJobListOut,
    summary="List jobs (Admin)",
    openapi_extra={"x-permission": "admin_jobs.read"},
)
def admin_jobs_list(
    status: str | None = None,
    kind: str | None = None,
    created_by: int | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _ctx: AuthContext = Depends(require_permission("admin_jobs.read")),
    db: OrmSession = Depends(get_db),
) -> AdminJobListOut:
    stmt = select(Job)
    if status:
        stmt = stmt.where(Job.status == status)
    if kind:
        stmt = stmt.where(Job.kind == kind)
    if created_by is not None:
        stmt = stmt.where(Job.created_by == created_by)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(Job.id.desc()).offset((page - 1) * page_size).limit(page_size)
        ).all()
    )
    return AdminJobListOut(
        items=[JobOut.model_validate(r) for r in rows], total=total, page=page, page_size=page_size
    )


@router.post(
    "/jobs/{job_id}/retry",
    operation_id="admin_jobs_retry",
    response_model=JobOut,
    summary="Retry a failed/cancelled job (Admin)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "admin_jobs.retry"},
)
def admin_jobs_retry(
    job_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("admin_jobs.retry")),
    db: OrmSession = Depends(get_db),
) -> JobOut:
    job = get_job_or_404(db, job_id)
    if job.status not in {"failed", "cancelled"}:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Only failed or cancelled jobs can be retried.",
        )
    before = {"id": job.id, "kind": job.kind, "status": job.status, "error": job.error}
    now = datetime.now(UTC)
    job.status = "queued"
    job.error = None
    job.cancel_requested = False
    job.attempts = 0
    job.locked_by = None
    job.locked_at = None
    job.heartbeat_at = None
    job.progress_pct = 0
    job.progress_message = None
    job.finished_at = None
    job.run_after = now
    job.updated_at = now
    db.flush()
    admin_ops.notify_ready(db)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="job.retry",
        resource_type="job",
        resource_id=job.id,
        before=before,
        after={"id": job.id, "kind": job.kind, "status": job.status},
    )
    db.flush()
    return JobOut.model_validate(job)


@router.post(
    "/jobs/{job_id}/cancel",
    operation_id="admin_jobs_cancel",
    response_model=JobOut,
    summary="Cancel a job (Admin)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "admin_jobs.cancel"},
)
def admin_jobs_cancel(
    job_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("admin_jobs.cancel")),
    db: OrmSession = Depends(get_db),
) -> JobOut:
    job = get_job_or_404(db, job_id)
    before = {"id": job.id, "kind": job.kind, "status": job.status}
    request_cancel(db, job)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="job.cancel",
        resource_type="job",
        resource_id=job.id,
        before=before,
        after={"id": job.id, "kind": job.kind, "status": job.status},
    )
    db.flush()
    return JobOut.model_validate(job)


# --- Admin overview / data quality -----------------------------------------


class AdminOverviewOut(BaseModel):
    users_active: int
    employees: int
    sites: int
    published_schedules: int
    open_shifts: int
    failed_jobs: int
    queued_jobs: int
    running_jobs: int
    last_backup: dict[str, Any] | None = None
    checked_at: datetime


@router.get(
    "/overview",
    operation_id="admin_overview_get",
    response_model=AdminOverviewOut,
    summary="Admin overview counts",
    openapi_extra={"x-permission": "admin_overview.read"},
)
def admin_overview(
    _ctx: AuthContext = Depends(require_permission("admin_overview.read")),
    db: OrmSession = Depends(get_db),
) -> AdminOverviewOut:
    return AdminOverviewOut.model_validate(admin_ops.overview(db))


class DataQualityOut(BaseModel):
    employees_without_team: int
    employees_without_skills: int
    employees_without_availability: int
    employees_without_pattern: int
    sites_without_teams: int
    sites_without_shift_blocks: int
    missing_demand_days_next_2_weeks: int
    stale_draft_schedules: int
    failed_jobs: int
    checked_at: datetime


@router.get(
    "/data-quality",
    operation_id="admin_data_quality_get",
    response_model=DataQualityOut,
    summary="Admin data quality checks",
    openapi_extra={"x-permission": "admin_data_quality.read"},
)
def admin_data_quality(
    _ctx: AuthContext = Depends(require_permission("admin_data_quality.read")),
    db: OrmSession = Depends(get_db),
) -> DataQualityOut:
    return DataQualityOut.model_validate(admin_ops.data_quality(db))


# --- Announcements ----------------------------------------------------------


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    severity: Literal["info", "warning", "critical"] = "info"
    audience_role: str | None = None
    site_id: int | None = None
    team_id: int | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None


class AnnouncementPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, min_length=1, max_length=5000)
    severity: Literal["info", "warning", "critical"] | None = None
    audience_role: str | None = None
    site_id: int | None = None
    team_id: int | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None


class AnnouncementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    body: str
    severity: str
    audience_role: str | None
    site_id: int | None
    team_id: int | None
    starts_at: datetime | None
    ends_at: datetime | None
    created_by: int | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AnnouncementListOut(BaseModel):
    items: list[AnnouncementOut]
    total: int


def _validate_announcement_refs(
    db: OrmSession,
    *,
    audience_role: str | None,
    site_id: int | None,
    team_id: int | None,
    starts_at: datetime | None,
    ends_at: datetime | None,
) -> None:
    if audience_role is not None and db.get(Role, audience_role) is None:
        raise ProblemError(status=422, code="validation_error", detail="Unknown audience_role.")
    if site_id is not None and db.get(Site, site_id) is None:
        raise ProblemError(status=422, code="validation_error", detail="Unknown site_id.")
    if team_id is not None:
        team = db.get(Team, team_id)
        if team is None:
            raise ProblemError(status=422, code="validation_error", detail="Unknown team_id.")
        if site_id is not None and team.site_id != site_id:
            raise ProblemError(
                status=422, code="validation_error", detail="team_id does not belong to site_id."
            )
    if starts_at is not None and ends_at is not None and ends_at < starts_at:
        raise ProblemError(
            status=422, code="validation_error", detail="ends_at must be after starts_at."
        )


@router.get(
    "/announcements",
    operation_id="admin_announcements_list",
    response_model=AnnouncementListOut,
    summary="List announcements",
    openapi_extra={"x-permission": "announcements.read"},
)
def admin_announcements_list(
    include_archived: bool = False,
    _ctx: AuthContext = Depends(require_permission("announcements.read")),
    db: OrmSession = Depends(get_db),
) -> AnnouncementListOut:
    stmt = select(Announcement)
    if not include_archived:
        stmt = stmt.where(Announcement.archived_at.is_(None))
    rows: list[Announcement] = list(
        db.scalars(stmt.order_by(Announcement.created_at.desc(), Announcement.id.desc())).all()
    )
    return AnnouncementListOut(
        items=[AnnouncementOut.model_validate(r) for r in rows], total=len(rows)
    )


@router.post(
    "/announcements",
    operation_id="admin_announcements_create",
    response_model=AnnouncementOut,
    status_code=201,
    summary="Create an announcement",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "announcements.write"},
)
def admin_announcements_create(
    payload: AnnouncementIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("announcements.write")),
    db: OrmSession = Depends(get_db),
) -> AnnouncementOut:
    _validate_announcement_refs(
        db,
        audience_role=payload.audience_role,
        site_id=payload.site_id,
        team_id=payload.team_id,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
    )
    row = Announcement(
        title=payload.title,
        body=payload.body,
        severity=payload.severity,
        audience_role=payload.audience_role,
        site_id=payload.site_id,
        team_id=payload.team_id,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        created_by=ctx.user.id,
    )
    db.add(row)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="announcement.create",
        resource_type="announcement",
        resource_id=row.id,
        before=None,
        after={
            "id": row.id,
            "title": row.title,
            "severity": row.severity,
            "audience_role": row.audience_role,
            "site_id": row.site_id,
            "team_id": row.team_id,
        },
    )
    db.flush()
    return AnnouncementOut.model_validate(row)


@router.patch(
    "/announcements/{announcement_id}",
    operation_id="admin_announcements_update",
    response_model=AnnouncementOut,
    summary="Update an announcement",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "announcements.write"},
)
def admin_announcements_update(
    announcement_id: int,
    payload: AnnouncementPatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("announcements.write")),
    db: OrmSession = Depends(get_db),
) -> AnnouncementOut:
    row = db.get(Announcement, announcement_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Announcement not found.")
    before = AnnouncementOut.model_validate(row).model_dump(mode="json")
    fields = payload.model_fields_set
    for required in ("title", "body", "severity"):
        if required in fields and getattr(payload, required) is None:
            raise ProblemError(
                status=422, code="validation_error", detail=f"{required} cannot be null."
            )
    for field in (
        "title",
        "body",
        "severity",
        "audience_role",
        "site_id",
        "team_id",
        "starts_at",
        "ends_at",
    ):
        if field in fields:
            setattr(row, field, getattr(payload, field))
    _validate_announcement_refs(
        db,
        audience_role=row.audience_role,
        site_id=row.site_id,
        team_id=row.team_id,
        starts_at=row.starts_at,
        ends_at=row.ends_at,
    )
    row.updated_at = datetime.now(UTC)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="announcement.update",
        resource_type="announcement",
        resource_id=row.id,
        before=before,
        after=AnnouncementOut.model_validate(row).model_dump(mode="json"),
    )
    db.flush()
    return AnnouncementOut.model_validate(row)


@router.post(
    "/announcements/{announcement_id}/archive",
    operation_id="admin_announcements_archive",
    response_model=AnnouncementOut,
    summary="Archive an announcement",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "announcements.write"},
)
def admin_announcements_archive(
    announcement_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("announcements.write")),
    db: OrmSession = Depends(get_db),
) -> AnnouncementOut:
    row = db.get(Announcement, announcement_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Announcement not found.")
    if row.archived_at is None:
        row.archived_at = datetime.now(UTC)
        row.updated_at = datetime.now(UTC)
        db.flush()
        _audit(
            db,
            ctx=ctx,
            req=req,
            action="announcement.archive",
            resource_type="announcement",
            resource_id=row.id,
            before=None,
            after={"id": row.id, "archived_at": row.archived_at.isoformat()},
        )
    db.flush()
    return AnnouncementOut.model_validate(row)


@me_router.get(
    "/announcements",
    operation_id="me_announcements_list",
    response_model=list[AnnouncementOut],
    summary="Active announcements for the current user",
    openapi_extra={"x-permission": "announcements.read_self"},
)
def me_announcements(
    ctx: AuthContext = Depends(require_permission("announcements.read_self")),
    db: OrmSession = Depends(get_db),
) -> list[AnnouncementOut]:
    rows = admin_ops.matching_announcements(db, ctx.user)
    return [AnnouncementOut.model_validate(r) for r in rows]


# --- Runtime settings -------------------------------------------------------


class RuntimeIn(BaseModel):
    value: dict[str, Any]


@router.get(
    "/runtime",
    operation_id="admin_runtime_get",
    summary="Get runtime maintenance and feature flags",
    openapi_extra={"x-permission": "runtime.read"},
)
def admin_runtime_get(
    _ctx: AuthContext = Depends(require_permission("runtime.read")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    return admin_ops.load_runtime(db)


@router.put(
    "/runtime",
    operation_id="admin_runtime_update",
    summary="Update runtime maintenance and feature flags",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "runtime.update"},
)
def admin_runtime_update(
    payload: RuntimeIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("runtime.update")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    value = validate_value("runtime", payload.value)
    row = db.get(Setting, "runtime")
    before = default_for("runtime") if row is None else row.value
    now = datetime.now(UTC)
    if row is None:
        row = Setting(key="runtime", value=value, updated_by=ctx.user.id, updated_at=now)
        db.add(row)
    else:
        row.value = value
        row.updated_by = ctx.user.id
        row.updated_at = now
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="runtime.update",
        resource_type="setting",
        resource_id=None,
        before={"key": "runtime", "value": before},
        after={"key": "runtime", "value": value},
    )
    return value


# --- Sessions / security ----------------------------------------------------


class AdminSessionOut(BaseModel):
    id: int
    user_id: int
    user_email: str
    role_code: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    ip: str | None
    user_agent: str | None
    active: bool


class AdminSessionListOut(BaseModel):
    items: list[AdminSessionOut]
    total: int
    page: int
    page_size: int


@router.get(
    "/sessions",
    operation_id="admin_sessions_list",
    response_model=AdminSessionListOut,
    summary="List user sessions",
    openapi_extra={"x-permission": "sessions.read"},
)
def admin_sessions_list(
    user_id: int | None = None,
    active_only: bool = True,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _ctx: AuthContext = Depends(require_permission("sessions.read")),
    db: OrmSession = Depends(get_db),
) -> AdminSessionListOut:
    items, total = admin_ops.list_sessions(
        db,
        user_id=user_id,
        active_only=active_only,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    return AdminSessionListOut(
        items=[AdminSessionOut.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/sessions/{session_id}/revoke",
    operation_id="admin_sessions_revoke",
    summary="Revoke a user session",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "sessions.manage"},
)
def admin_sessions_revoke(
    session_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("sessions.manage")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    row = db.get(Session, session_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Session not found.")
    revoke_session(row)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="session.revoke",
        resource_type="session",
        resource_id=row.id,
        before=None,
        after={
            "id": row.id,
            "user_id": row.user_id,
            "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
        },
    )
    return {"revoked": True, "id": row.id}


@router.post(
    "/users/{user_id}/revoke-sessions",
    operation_id="admin_users_revoke_sessions",
    summary="Revoke all sessions for a user",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "sessions.manage"},
)
def admin_users_revoke_sessions(
    user_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("sessions.manage")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    user = db.get(User, user_id)
    if user is None:
        raise ProblemError(status=404, code="not_found", detail="User not found.")
    count = revoke_user_sessions(db, user.id)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="user.revoke_sessions",
        resource_type="user",
        resource_id=user.id,
        before=None,
        after={"user_id": user.id, "revoked": count},
    )
    return {"user_id": user.id, "revoked": count}


@router.post(
    "/users/{user_id}/unlock",
    operation_id="admin_users_unlock",
    summary="Unlock a locked user account",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "users.update"},
)
def admin_users_unlock(
    user_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("users.update")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    user = db.get(User, user_id)
    if user is None:
        raise ProblemError(status=404, code="not_found", detail="User not found.")
    before = {
        "failed_login_attempts": user.failed_login_attempts,
        "locked": bool(user.locked_until),
    }
    user.failed_login_attempts = 0
    user.locked_until = None
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="user.unlock",
        resource_type="user",
        resource_id=user.id,
        before=before,
        after={"failed_login_attempts": 0, "locked": False},
    )
    return {"user_id": user.id, "unlocked": True}


# --- Data export center -----------------------------------------------------


@router.get(
    "/exports/{export_type}",
    operation_id="admin_export_download",
    summary="Download an Admin export (CSV/XLSX)",
    openapi_extra={"x-permission": "admin_exports.read"},
)
def admin_export_download(
    export_type: str,
    req: Request,
    format: Literal["csv", "xlsx"] = "csv",
    ctx: AuthContext = Depends(require_permission("admin_exports.read")),
    db: OrmSession = Depends(get_db),
) -> Response:
    if export_type not in admin_ops.EXPORT_TYPES:
        raise ProblemError(status=404, code="not_found", detail="Unsupported export type.")
    headers, rows = admin_ops.export_rows(db, export_type)
    if format == "xlsx":
        content = admin_ops.to_xlsx(headers, rows)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        content = admin_ops.to_csv(headers, rows)
        media = "text/csv; charset=utf-8"
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="export.download",
        resource_type="export",
        resource_id=None,
        before=None,
        after={"type": export_type, "format": format, "row_count": len(rows)},
    )
    filename = f"openschedule-{export_type}-{admin_ops.today_utc().isoformat()}.{format}"
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
