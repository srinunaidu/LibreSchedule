# SPDX-License-Identifier: Apache-2.0
"""Org configuration endpoints (B05)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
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
from libreschedule.core.pagination import page_response, parse_pagination
from libreschedule.errors import ProblemError
from libreschedule.models.org import (
    JobRole,
    ShiftBlock,
    ShiftPattern,
    ShiftPatternSlot,
    ShiftTemplate,
    Site,
    Skill,
    Team,
)
from libreschedule.services.org import (
    ensure_same_site,
    validate_shift_block_window,
    validate_shift_template,
    validate_timezone,
)

router = APIRouter(prefix="/org", tags=["org"])


# ---------- schemas ----------


class SiteIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    timezone: str = Field(min_length=1, max_length=64)
    address: str | None = Field(default=None, max_length=1000)


class SitePatch(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    address: str | None = Field(default=None, max_length=1000)


class SiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str
    timezone: str
    address: str | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class TeamIn(BaseModel):
    site_id: int
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)


class TeamPatch(BaseModel):
    site_id: int | None = None
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=255)


class TeamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    site_id: int
    code: str
    name: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class NamedIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)


class NamedPatch(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=255)


class JobRoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class SkillOut(JobRoleOut):
    pass


class ShiftBlockIn(BaseModel):
    site_id: int
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    window_start: time
    window_end: time
    sort_order: int = 0


class ShiftBlockPatch(BaseModel):
    site_id: int | None = None
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    window_start: time | None = None
    window_end: time | None = None
    sort_order: int | None = None


class ShiftBlockOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    site_id: int
    code: str
    name: str
    window_start: time
    window_end: time
    sort_order: int
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class ShiftTemplateIn(BaseModel):
    site_id: int
    shift_block_id: int
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    start_time: time
    end_time: time
    duration_minutes: int
    break_minutes: int = 0
    crosses_midnight: bool = False
    required_skill_id: int | None = None


class ShiftTemplatePatch(BaseModel):
    site_id: int | None = None
    shift_block_id: int | None = None
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    start_time: time | None = None
    end_time: time | None = None
    duration_minutes: int | None = None
    break_minutes: int | None = None
    crosses_midnight: bool | None = None
    required_skill_id: int | None = None


class ShiftTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    site_id: int
    shift_block_id: int
    code: str
    name: str
    start_time: time
    end_time: time
    duration_minutes: int
    break_minutes: int
    crosses_midnight: bool
    required_skill_id: int | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class ShiftPatternIn(BaseModel):
    site_id: int
    team_id: int | None = None
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    cycle_weeks: int = Field(ge=1, le=8)
    anchor_date: date


class ShiftPatternPatch(BaseModel):
    site_id: int | None = None
    team_id: int | None = None
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    cycle_weeks: int | None = Field(default=None, ge=1, le=8)
    anchor_date: date | None = None


class ShiftPatternOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    site_id: int
    team_id: int | None
    code: str
    name: str
    cycle_weeks: int
    anchor_date: date
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class PatternSlotIn(BaseModel):
    week_index: int = Field(ge=0)
    weekday: int = Field(ge=1, le=7)
    shift_template_id: int | None = None


class PatternSlotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    pattern_id: int
    week_index: int
    weekday: int
    shift_template_id: int | None


class SlotsReplaceRequest(BaseModel):
    slots: list[PatternSlotIn]


class PageOut(BaseModel):
    items: list[Any]
    total: int
    page: int
    page_size: int


# ---------- helpers ----------


def _not_found(name: str) -> ProblemError:
    return ProblemError(status=404, code="not_found", detail=f"{name} not found.")


def _get_or_404(db: OrmSession, model: type[Any], obj_id: int, name: str) -> Any:
    obj = db.get(model, obj_id)
    if obj is None:
        raise _not_found(name)
    return obj


def _snapshot(obj: Any, fields: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for f in fields:
        v = getattr(obj, f)
        if isinstance(v, (datetime, date, time)):
            out[f] = v.isoformat()
        else:
            out[f] = v
    return out


def _apply_patch(obj: Any, payload: BaseModel, fields: list[str]) -> bool:
    changed = False
    data = payload.model_dump(exclude_unset=True)
    for f in fields:
        if f in data:
            setattr(obj, f, data[f])
            changed = True
    return changed


def _list_query(
    model: type[Any], *, q: str | None, archived: bool, site_id: int | None = None
) -> Any:
    stmt = select(model)
    if archived:
        stmt = stmt.where(model.archived_at.is_not(None))
    else:
        stmt = stmt.where(model.archived_at.is_(None))
    if site_id is not None and hasattr(model, "site_id"):
        stmt = stmt.where(model.site_id == site_id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(model.code).like(like) | func.lower(model.name).like(like))
    return stmt


def _paginate(
    db: OrmSession, stmt: Any, page: int, page_size: int, order_col: Any
) -> dict[str, Any]:
    paging = parse_pagination(page=page, page_size=page_size)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    items = list(
        db.scalars(stmt.order_by(order_col).offset(paging.offset).limit(paging.page_size)).all()
    )
    return page_response(items, total, paging)


def _audit_mutation(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    action: str,
    resource_type: str,
    resource_id: int,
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


# ---------- sites ----------

SITE_FIELDS = [
    "code",
    "name",
    "timezone",
    "address",
    "archived_at",
    "created_at",
    "updated_at",
    "id",
]


def _site_snapshot(s: Site) -> dict[str, Any]:
    return _snapshot(s, ["id", "code", "name", "timezone", "address", "archived_at"])


@router.get(
    "/sites",
    operation_id="sites_list",
    summary="List sites",
    openapi_extra={"x-permission": "sites.read"},
)
def list_sites(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    q: str | None = Query(default=None),
    archived: bool = Query(default=False),
    _ctx: AuthContext = Depends(require_permission("sites.read")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = _list_query(Site, q=q, archived=archived)
    data = _paginate(db, stmt, page, page_size, Site.id)
    data["items"] = [SiteOut.model_validate(x).model_dump() for x in data["items"]]
    return data


@router.post(
    "/sites",
    operation_id="sites_create",
    summary="Create site",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "sites.create"},
)
def create_site(
    payload: SiteIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("sites.create")),
    db: OrmSession = Depends(get_db),
) -> SiteOut:
    validate_timezone(payload.timezone)
    obj = Site(
        code=payload.code, name=payload.name, timezone=payload.timezone, address=payload.address
    )
    db.add(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Site code already exists."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.site.create",
        resource_type="site",
        resource_id=obj.id,
        before=None,
        after=_site_snapshot(obj),
    )
    db.flush()
    return SiteOut.model_validate(obj)


@router.get(
    "/sites/{site_id}",
    operation_id="sites_get",
    summary="Get site",
    openapi_extra={"x-permission": "sites.read"},
)
def get_site(
    site_id: int,
    _ctx: AuthContext = Depends(require_permission("sites.read")),
    db: OrmSession = Depends(get_db),
) -> SiteOut:
    return SiteOut.model_validate(_get_or_404(db, Site, site_id, "Site"))


@router.patch(
    "/sites/{site_id}",
    operation_id="sites_update",
    summary="Update site",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "sites.update"},
)
def update_site(
    site_id: int,
    payload: SitePatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("sites.update")),
    db: OrmSession = Depends(get_db),
) -> SiteOut:
    obj = _get_or_404(db, Site, site_id, "Site")
    before = _site_snapshot(obj)
    data = payload.model_dump(exclude_unset=True)
    if "timezone" in data and data["timezone"] is not None:
        validate_timezone(data["timezone"])
    _apply_patch(obj, payload, ["code", "name", "timezone", "address"])
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Site code already exists."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.site.update",
        resource_type="site",
        resource_id=obj.id,
        before=before,
        after=_site_snapshot(obj),
    )
    db.flush()
    return SiteOut.model_validate(obj)


@router.post(
    "/sites/{site_id}/archive",
    operation_id="sites_archive",
    summary="Archive site",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "sites.archive"},
)
def archive_site(
    site_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("sites.archive")),
    db: OrmSession = Depends(get_db),
) -> SiteOut:
    obj = _get_or_404(db, Site, site_id, "Site")
    before = _site_snapshot(obj)
    if obj.archived_at is None:
        obj.archived_at = datetime.now(UTC)
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.site.archive",
            resource_type="site",
            resource_id=obj.id,
            before=before,
            after=_site_snapshot(obj),
        )
        db.flush()
    return SiteOut.model_validate(obj)


@router.post(
    "/sites/{site_id}/restore",
    operation_id="sites_restore",
    summary="Restore site",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "sites.archive"},
)
def restore_site(
    site_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("sites.archive")),
    db: OrmSession = Depends(get_db),
) -> SiteOut:
    obj = _get_or_404(db, Site, site_id, "Site")
    before = _site_snapshot(obj)
    if obj.archived_at is not None:
        obj.archived_at = None
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.site.restore",
            resource_type="site",
            resource_id=obj.id,
            before=before,
            after=_site_snapshot(obj),
        )
        db.flush()
    return SiteOut.model_validate(obj)


# ---------- teams ----------


def _team_snapshot(t: Team) -> dict[str, Any]:
    return _snapshot(t, ["id", "site_id", "code", "name", "archived_at"])


def _ensure_site_exists(db: OrmSession, site_id: int) -> Site:
    site = _get_or_404(db, Site, site_id, "Site")
    assert isinstance(site, Site)
    return site


@router.get(
    "/teams",
    operation_id="teams_list",
    summary="List teams",
    openapi_extra={"x-permission": "teams.read"},
)
def list_teams(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    q: str | None = Query(default=None),
    archived: bool = Query(default=False),
    site_id: int | None = Query(default=None),
    _ctx: AuthContext = Depends(require_permission("teams.read")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = _list_query(Team, q=q, archived=archived, site_id=site_id)
    data = _paginate(db, stmt, page, page_size, Team.id)
    data["items"] = [TeamOut.model_validate(x).model_dump() for x in data["items"]]
    return data


@router.post(
    "/teams",
    operation_id="teams_create",
    summary="Create team",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "teams.create"},
)
def create_team(
    payload: TeamIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("teams.create")),
    db: OrmSession = Depends(get_db),
) -> TeamOut:
    _ensure_site_exists(db, payload.site_id)
    obj = Team(site_id=payload.site_id, code=payload.code, name=payload.name)
    db.add(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Team code already exists for this site."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.team.create",
        resource_type="team",
        resource_id=obj.id,
        before=None,
        after=_team_snapshot(obj),
    )
    db.flush()
    return TeamOut.model_validate(obj)


@router.get(
    "/teams/{team_id}",
    operation_id="teams_get",
    summary="Get team",
    openapi_extra={"x-permission": "teams.read"},
)
def get_team(
    team_id: int,
    _ctx: AuthContext = Depends(require_permission("teams.read")),
    db: OrmSession = Depends(get_db),
) -> TeamOut:
    return TeamOut.model_validate(_get_or_404(db, Team, team_id, "Team"))


@router.patch(
    "/teams/{team_id}",
    operation_id="teams_update",
    summary="Update team",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "teams.update"},
)
def update_team(
    team_id: int,
    payload: TeamPatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("teams.update")),
    db: OrmSession = Depends(get_db),
) -> TeamOut:
    obj = _get_or_404(db, Team, team_id, "Team")
    before = _team_snapshot(obj)
    data = payload.model_dump(exclude_unset=True)
    if "site_id" in data and data["site_id"] is not None:
        _ensure_site_exists(db, data["site_id"])
    _apply_patch(obj, payload, ["site_id", "code", "name"])
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Team code already exists for this site."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.team.update",
        resource_type="team",
        resource_id=obj.id,
        before=before,
        after=_team_snapshot(obj),
    )
    db.flush()
    return TeamOut.model_validate(obj)


@router.post(
    "/teams/{team_id}/archive",
    operation_id="teams_archive",
    summary="Archive team",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "teams.archive"},
)
def archive_team(
    team_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("teams.archive")),
    db: OrmSession = Depends(get_db),
) -> TeamOut:
    obj = _get_or_404(db, Team, team_id, "Team")
    before = _team_snapshot(obj)
    if obj.archived_at is None:
        obj.archived_at = datetime.now(UTC)
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.team.archive",
            resource_type="team",
            resource_id=obj.id,
            before=before,
            after=_team_snapshot(obj),
        )
        db.flush()
    return TeamOut.model_validate(obj)


@router.post(
    "/teams/{team_id}/restore",
    operation_id="teams_restore",
    summary="Restore team",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "teams.archive"},
)
def restore_team(
    team_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("teams.archive")),
    db: OrmSession = Depends(get_db),
) -> TeamOut:
    obj = _get_or_404(db, Team, team_id, "Team")
    before = _team_snapshot(obj)
    if obj.archived_at is not None:
        obj.archived_at = None
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.team.restore",
            resource_type="team",
            resource_id=obj.id,
            before=before,
            after=_team_snapshot(obj),
        )
        db.flush()
    return TeamOut.model_validate(obj)


# ---------- job_roles ----------


def _job_role_snapshot(r: JobRole) -> dict[str, Any]:
    return _snapshot(r, ["id", "code", "name", "archived_at"])


@router.get(
    "/job-roles",
    operation_id="job_roles_list",
    summary="List job roles",
    openapi_extra={"x-permission": "job_roles.read"},
)
def list_job_roles(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    q: str | None = Query(default=None),
    archived: bool = Query(default=False),
    _ctx: AuthContext = Depends(require_permission("job_roles.read")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = _list_query(JobRole, q=q, archived=archived)
    data = _paginate(db, stmt, page, page_size, JobRole.id)
    data["items"] = [JobRoleOut.model_validate(x).model_dump() for x in data["items"]]
    return data


@router.post(
    "/job-roles",
    operation_id="job_roles_create",
    summary="Create job role",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "job_roles.create"},
)
def create_job_role(
    payload: NamedIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("job_roles.create")),
    db: OrmSession = Depends(get_db),
) -> JobRoleOut:
    obj = JobRole(code=payload.code, name=payload.name)
    db.add(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Job role code already exists."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.job_role.create",
        resource_type="job_role",
        resource_id=obj.id,
        before=None,
        after=_job_role_snapshot(obj),
    )
    db.flush()
    return JobRoleOut.model_validate(obj)


@router.get(
    "/job-roles/{role_id}",
    operation_id="job_roles_get",
    summary="Get job role",
    openapi_extra={"x-permission": "job_roles.read"},
)
def get_job_role(
    role_id: int,
    _ctx: AuthContext = Depends(require_permission("job_roles.read")),
    db: OrmSession = Depends(get_db),
) -> JobRoleOut:
    return JobRoleOut.model_validate(_get_or_404(db, JobRole, role_id, "Job role"))


@router.patch(
    "/job-roles/{role_id}",
    operation_id="job_roles_update",
    summary="Update job role",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "job_roles.update"},
)
def update_job_role(
    role_id: int,
    payload: NamedPatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("job_roles.update")),
    db: OrmSession = Depends(get_db),
) -> JobRoleOut:
    obj = _get_or_404(db, JobRole, role_id, "Job role")
    before = _job_role_snapshot(obj)
    _apply_patch(obj, payload, ["code", "name"])
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Job role code already exists."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.job_role.update",
        resource_type="job_role",
        resource_id=obj.id,
        before=before,
        after=_job_role_snapshot(obj),
    )
    db.flush()
    return JobRoleOut.model_validate(obj)


@router.post(
    "/job-roles/{role_id}/archive",
    operation_id="job_roles_archive",
    summary="Archive job role",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "job_roles.archive"},
)
def archive_job_role(
    role_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("job_roles.archive")),
    db: OrmSession = Depends(get_db),
) -> JobRoleOut:
    obj = _get_or_404(db, JobRole, role_id, "Job role")
    before = _job_role_snapshot(obj)
    if obj.archived_at is None:
        obj.archived_at = datetime.now(UTC)
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.job_role.archive",
            resource_type="job_role",
            resource_id=obj.id,
            before=before,
            after=_job_role_snapshot(obj),
        )
        db.flush()
    return JobRoleOut.model_validate(obj)


@router.post(
    "/job-roles/{role_id}/restore",
    operation_id="job_roles_restore",
    summary="Restore job role",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "job_roles.archive"},
)
def restore_job_role(
    role_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("job_roles.archive")),
    db: OrmSession = Depends(get_db),
) -> JobRoleOut:
    obj = _get_or_404(db, JobRole, role_id, "Job role")
    before = _job_role_snapshot(obj)
    if obj.archived_at is not None:
        obj.archived_at = None
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.job_role.restore",
            resource_type="job_role",
            resource_id=obj.id,
            before=before,
            after=_job_role_snapshot(obj),
        )
        db.flush()
    return JobRoleOut.model_validate(obj)


# ---------- skills ----------


def _skill_snapshot(s: Skill) -> dict[str, Any]:
    return _snapshot(s, ["id", "code", "name", "archived_at"])


@router.get(
    "/skills",
    operation_id="skills_list",
    summary="List skills",
    openapi_extra={"x-permission": "skills.read"},
)
def list_skills(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    q: str | None = Query(default=None),
    archived: bool = Query(default=False),
    _ctx: AuthContext = Depends(require_permission("skills.read")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = _list_query(Skill, q=q, archived=archived)
    data = _paginate(db, stmt, page, page_size, Skill.id)
    data["items"] = [SkillOut.model_validate(x).model_dump() for x in data["items"]]
    return data


@router.post(
    "/skills",
    operation_id="skills_create",
    summary="Create skill",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "skills.create"},
)
def create_skill(
    payload: NamedIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("skills.create")),
    db: OrmSession = Depends(get_db),
) -> SkillOut:
    obj = Skill(code=payload.code, name=payload.name)
    db.add(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Skill code already exists."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.skill.create",
        resource_type="skill",
        resource_id=obj.id,
        before=None,
        after=_skill_snapshot(obj),
    )
    db.flush()
    return SkillOut.model_validate(obj)


@router.get(
    "/skills/{skill_id}",
    operation_id="skills_get",
    summary="Get skill",
    openapi_extra={"x-permission": "skills.read"},
)
def get_skill(
    skill_id: int,
    _ctx: AuthContext = Depends(require_permission("skills.read")),
    db: OrmSession = Depends(get_db),
) -> SkillOut:
    return SkillOut.model_validate(_get_or_404(db, Skill, skill_id, "Skill"))


@router.patch(
    "/skills/{skill_id}",
    operation_id="skills_update",
    summary="Update skill",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "skills.update"},
)
def update_skill(
    skill_id: int,
    payload: NamedPatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("skills.update")),
    db: OrmSession = Depends(get_db),
) -> SkillOut:
    obj = _get_or_404(db, Skill, skill_id, "Skill")
    before = _skill_snapshot(obj)
    _apply_patch(obj, payload, ["code", "name"])
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Skill code already exists."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.skill.update",
        resource_type="skill",
        resource_id=obj.id,
        before=before,
        after=_skill_snapshot(obj),
    )
    db.flush()
    return SkillOut.model_validate(obj)


@router.post(
    "/skills/{skill_id}/archive",
    operation_id="skills_archive",
    summary="Archive skill",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "skills.archive"},
)
def archive_skill(
    skill_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("skills.archive")),
    db: OrmSession = Depends(get_db),
) -> SkillOut:
    obj = _get_or_404(db, Skill, skill_id, "Skill")
    before = _skill_snapshot(obj)
    if obj.archived_at is None:
        obj.archived_at = datetime.now(UTC)
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.skill.archive",
            resource_type="skill",
            resource_id=obj.id,
            before=before,
            after=_skill_snapshot(obj),
        )
        db.flush()
    return SkillOut.model_validate(obj)


@router.post(
    "/skills/{skill_id}/restore",
    operation_id="skills_restore",
    summary="Restore skill",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "skills.archive"},
)
def restore_skill(
    skill_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("skills.archive")),
    db: OrmSession = Depends(get_db),
) -> SkillOut:
    obj = _get_or_404(db, Skill, skill_id, "Skill")
    before = _skill_snapshot(obj)
    if obj.archived_at is not None:
        obj.archived_at = None
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.skill.restore",
            resource_type="skill",
            resource_id=obj.id,
            before=before,
            after=_skill_snapshot(obj),
        )
        db.flush()
    return SkillOut.model_validate(obj)


# ---------- shift_blocks ----------


def _block_snapshot(b: ShiftBlock) -> dict[str, Any]:
    return _snapshot(
        b,
        [
            "id",
            "site_id",
            "code",
            "name",
            "window_start",
            "window_end",
            "sort_order",
            "archived_at",
        ],
    )


@router.get(
    "/shift-blocks",
    operation_id="shift_blocks_list",
    summary="List shift blocks",
    openapi_extra={"x-permission": "shift_blocks.read"},
)
def list_shift_blocks(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    q: str | None = Query(default=None),
    archived: bool = Query(default=False),
    site_id: int | None = Query(default=None),
    _ctx: AuthContext = Depends(require_permission("shift_blocks.read")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = _list_query(ShiftBlock, q=q, archived=archived, site_id=site_id)
    data = _paginate(db, stmt, page, page_size, ShiftBlock.id)
    data["items"] = [ShiftBlockOut.model_validate(x).model_dump() for x in data["items"]]
    return data


@router.post(
    "/shift-blocks",
    operation_id="shift_blocks_create",
    summary="Create shift block",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "shift_blocks.create"},
)
def create_shift_block(
    payload: ShiftBlockIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("shift_blocks.create")),
    db: OrmSession = Depends(get_db),
) -> ShiftBlockOut:
    _ensure_site_exists(db, payload.site_id)
    validate_shift_block_window(window_start=payload.window_start, window_end=payload.window_end)
    obj = ShiftBlock(**payload.model_dump())
    db.add(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Shift block code already exists for this site."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.shift_block.create",
        resource_type="shift_block",
        resource_id=obj.id,
        before=None,
        after=_block_snapshot(obj),
    )
    db.flush()
    return ShiftBlockOut.model_validate(obj)


@router.get(
    "/shift-blocks/{block_id}",
    operation_id="shift_blocks_get",
    summary="Get shift block",
    openapi_extra={"x-permission": "shift_blocks.read"},
)
def get_shift_block(
    block_id: int,
    _ctx: AuthContext = Depends(require_permission("shift_blocks.read")),
    db: OrmSession = Depends(get_db),
) -> ShiftBlockOut:
    return ShiftBlockOut.model_validate(_get_or_404(db, ShiftBlock, block_id, "Shift block"))


@router.patch(
    "/shift-blocks/{block_id}",
    operation_id="shift_blocks_update",
    summary="Update shift block",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "shift_blocks.update"},
)
def update_shift_block(
    block_id: int,
    payload: ShiftBlockPatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("shift_blocks.update")),
    db: OrmSession = Depends(get_db),
) -> ShiftBlockOut:
    obj = _get_or_404(db, ShiftBlock, block_id, "Shift block")
    before = _block_snapshot(obj)
    data = payload.model_dump(exclude_unset=True)
    if "site_id" in data and data["site_id"] is not None:
        _ensure_site_exists(db, data["site_id"])
    _apply_patch(
        obj, payload, ["site_id", "code", "name", "window_start", "window_end", "sort_order"]
    )
    validate_shift_block_window(window_start=obj.window_start, window_end=obj.window_end)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Shift block code already exists for this site."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.shift_block.update",
        resource_type="shift_block",
        resource_id=obj.id,
        before=before,
        after=_block_snapshot(obj),
    )
    db.flush()
    return ShiftBlockOut.model_validate(obj)


@router.post(
    "/shift-blocks/{block_id}/archive",
    operation_id="shift_blocks_archive",
    summary="Archive shift block",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "shift_blocks.archive"},
)
def archive_shift_block(
    block_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("shift_blocks.archive")),
    db: OrmSession = Depends(get_db),
) -> ShiftBlockOut:
    obj = _get_or_404(db, ShiftBlock, block_id, "Shift block")
    before = _block_snapshot(obj)
    if obj.archived_at is None:
        obj.archived_at = datetime.now(UTC)
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.shift_block.archive",
            resource_type="shift_block",
            resource_id=obj.id,
            before=before,
            after=_block_snapshot(obj),
        )
        db.flush()
    return ShiftBlockOut.model_validate(obj)


@router.post(
    "/shift-blocks/{block_id}/restore",
    operation_id="shift_blocks_restore",
    summary="Restore shift block",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "shift_blocks.archive"},
)
def restore_shift_block(
    block_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("shift_blocks.archive")),
    db: OrmSession = Depends(get_db),
) -> ShiftBlockOut:
    obj = _get_or_404(db, ShiftBlock, block_id, "Shift block")
    before = _block_snapshot(obj)
    if obj.archived_at is not None:
        obj.archived_at = None
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.shift_block.restore",
            resource_type="shift_block",
            resource_id=obj.id,
            before=before,
            after=_block_snapshot(obj),
        )
        db.flush()
    return ShiftBlockOut.model_validate(obj)


# ---------- shift_templates ----------


def _template_snapshot(t: ShiftTemplate) -> dict[str, Any]:
    return _snapshot(
        t,
        [
            "id",
            "site_id",
            "shift_block_id",
            "code",
            "name",
            "start_time",
            "end_time",
            "duration_minutes",
            "break_minutes",
            "crosses_midnight",
            "required_skill_id",
            "archived_at",
        ],
    )


def _validate_template_refs(
    db: OrmSession, *, site_id: int, shift_block_id: int, required_skill_id: int | None
) -> None:
    _ensure_site_exists(db, site_id)
    block = _get_or_404(db, ShiftBlock, shift_block_id, "Shift block")
    ensure_same_site(
        resource_site_id=block.site_id, expected_site_id=site_id, field="shift_block_id"
    )
    if required_skill_id is not None:
        _get_or_404(db, Skill, required_skill_id, "Skill")


@router.get(
    "/shift-templates",
    operation_id="shift_templates_list",
    summary="List shift templates",
    openapi_extra={"x-permission": "shift_templates.read"},
)
def list_shift_templates(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    q: str | None = Query(default=None),
    archived: bool = Query(default=False),
    site_id: int | None = Query(default=None),
    _ctx: AuthContext = Depends(require_permission("shift_templates.read")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = _list_query(ShiftTemplate, q=q, archived=archived, site_id=site_id)
    data = _paginate(db, stmt, page, page_size, ShiftTemplate.id)
    data["items"] = [ShiftTemplateOut.model_validate(x).model_dump() for x in data["items"]]
    return data


@router.post(
    "/shift-templates",
    operation_id="shift_templates_create",
    summary="Create shift template",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "shift_templates.create"},
)
def create_shift_template(
    payload: ShiftTemplateIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("shift_templates.create")),
    db: OrmSession = Depends(get_db),
) -> ShiftTemplateOut:
    _validate_template_refs(
        db,
        site_id=payload.site_id,
        shift_block_id=payload.shift_block_id,
        required_skill_id=payload.required_skill_id,
    )
    validate_shift_template(
        start_time=payload.start_time,
        end_time=payload.end_time,
        duration_minutes=payload.duration_minutes,
        break_minutes=payload.break_minutes,
        crosses_midnight=payload.crosses_midnight,
    )
    obj = ShiftTemplate(**payload.model_dump())
    db.add(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Shift template code already exists for this site."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.shift_template.create",
        resource_type="shift_template",
        resource_id=obj.id,
        before=None,
        after=_template_snapshot(obj),
    )
    db.flush()
    return ShiftTemplateOut.model_validate(obj)


@router.get(
    "/shift-templates/{template_id}",
    operation_id="shift_templates_get",
    summary="Get shift template",
    openapi_extra={"x-permission": "shift_templates.read"},
)
def get_shift_template(
    template_id: int,
    _ctx: AuthContext = Depends(require_permission("shift_templates.read")),
    db: OrmSession = Depends(get_db),
) -> ShiftTemplateOut:
    return ShiftTemplateOut.model_validate(
        _get_or_404(db, ShiftTemplate, template_id, "Shift template")
    )


@router.patch(
    "/shift-templates/{template_id}",
    operation_id="shift_templates_update",
    summary="Update shift template",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "shift_templates.update"},
)
def update_shift_template(
    template_id: int,
    payload: ShiftTemplatePatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("shift_templates.update")),
    db: OrmSession = Depends(get_db),
) -> ShiftTemplateOut:
    obj = _get_or_404(db, ShiftTemplate, template_id, "Shift template")
    before = _template_snapshot(obj)
    data = payload.model_dump(exclude_unset=True)
    if "site_id" in data and data["site_id"] is not None:
        _ensure_site_exists(db, data["site_id"])
    if "shift_block_id" in data and data["shift_block_id"] is not None:
        block = _get_or_404(db, ShiftBlock, data["shift_block_id"], "Shift block")
        ensure_same_site(
            resource_site_id=block.site_id,
            expected_site_id=data.get("site_id", obj.site_id),
            field="shift_block_id",
        )
    if "required_skill_id" in data and data["required_skill_id"] is not None:
        _get_or_404(db, Skill, data["required_skill_id"], "Skill")
    _apply_patch(
        obj,
        payload,
        [
            "site_id",
            "shift_block_id",
            "code",
            "name",
            "start_time",
            "end_time",
            "duration_minutes",
            "break_minutes",
            "crosses_midnight",
            "required_skill_id",
        ],
    )
    # ensure final state consistency (block site == template site)
    block = _get_or_404(db, ShiftBlock, obj.shift_block_id, "Shift block")
    ensure_same_site(
        resource_site_id=block.site_id, expected_site_id=obj.site_id, field="shift_block_id"
    )
    validate_shift_template(
        start_time=obj.start_time,
        end_time=obj.end_time,
        duration_minutes=obj.duration_minutes,
        break_minutes=obj.break_minutes,
        crosses_midnight=obj.crosses_midnight,
    )
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Shift template code already exists for this site."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.shift_template.update",
        resource_type="shift_template",
        resource_id=obj.id,
        before=before,
        after=_template_snapshot(obj),
    )
    db.flush()
    return ShiftTemplateOut.model_validate(obj)


@router.post(
    "/shift-templates/{template_id}/archive",
    operation_id="shift_templates_archive",
    summary="Archive shift template",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "shift_templates.archive"},
)
def archive_shift_template(
    template_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("shift_templates.archive")),
    db: OrmSession = Depends(get_db),
) -> ShiftTemplateOut:
    obj = _get_or_404(db, ShiftTemplate, template_id, "Shift template")
    before = _template_snapshot(obj)
    if obj.archived_at is None:
        obj.archived_at = datetime.now(UTC)
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.shift_template.archive",
            resource_type="shift_template",
            resource_id=obj.id,
            before=before,
            after=_template_snapshot(obj),
        )
        db.flush()
    return ShiftTemplateOut.model_validate(obj)


@router.post(
    "/shift-templates/{template_id}/restore",
    operation_id="shift_templates_restore",
    summary="Restore shift template",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "shift_templates.archive"},
)
def restore_shift_template(
    template_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("shift_templates.archive")),
    db: OrmSession = Depends(get_db),
) -> ShiftTemplateOut:
    obj = _get_or_404(db, ShiftTemplate, template_id, "Shift template")
    before = _template_snapshot(obj)
    if obj.archived_at is not None:
        obj.archived_at = None
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.shift_template.restore",
            resource_type="shift_template",
            resource_id=obj.id,
            before=before,
            after=_template_snapshot(obj),
        )
        db.flush()
    return ShiftTemplateOut.model_validate(obj)


# ---------- shift_patterns ----------


def _pattern_snapshot(p: ShiftPattern) -> dict[str, Any]:
    return _snapshot(
        p, ["id", "site_id", "team_id", "code", "name", "cycle_weeks", "anchor_date", "archived_at"]
    )


def _validate_pattern_refs(db: OrmSession, *, site_id: int, team_id: int | None) -> None:
    _ensure_site_exists(db, site_id)
    if team_id is not None:
        team = _get_or_404(db, Team, team_id, "Team")
        ensure_same_site(resource_site_id=team.site_id, expected_site_id=site_id, field="team_id")


@router.get(
    "/shift-patterns",
    operation_id="shift_patterns_list",
    summary="List shift patterns",
    openapi_extra={"x-permission": "shift_patterns.read"},
)
def list_shift_patterns(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    q: str | None = Query(default=None),
    archived: bool = Query(default=False),
    site_id: int | None = Query(default=None),
    _ctx: AuthContext = Depends(require_permission("shift_patterns.read")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = _list_query(ShiftPattern, q=q, archived=archived, site_id=site_id)
    data = _paginate(db, stmt, page, page_size, ShiftPattern.id)
    data["items"] = [ShiftPatternOut.model_validate(x).model_dump() for x in data["items"]]
    return data


@router.post(
    "/shift-patterns",
    operation_id="shift_patterns_create",
    summary="Create shift pattern",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "shift_patterns.create"},
)
def create_shift_pattern(
    payload: ShiftPatternIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("shift_patterns.create")),
    db: OrmSession = Depends(get_db),
) -> ShiftPatternOut:
    _validate_pattern_refs(db, site_id=payload.site_id, team_id=payload.team_id)
    obj = ShiftPattern(**payload.model_dump())
    db.add(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Shift pattern code already exists for this site."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.shift_pattern.create",
        resource_type="shift_pattern",
        resource_id=obj.id,
        before=None,
        after=_pattern_snapshot(obj),
    )
    db.flush()
    return ShiftPatternOut.model_validate(obj)


@router.get(
    "/shift-patterns/{pattern_id}",
    operation_id="shift_patterns_get",
    summary="Get shift pattern",
    openapi_extra={"x-permission": "shift_patterns.read"},
)
def get_shift_pattern(
    pattern_id: int,
    _ctx: AuthContext = Depends(require_permission("shift_patterns.read")),
    db: OrmSession = Depends(get_db),
) -> ShiftPatternOut:
    return ShiftPatternOut.model_validate(
        _get_or_404(db, ShiftPattern, pattern_id, "Shift pattern")
    )


@router.patch(
    "/shift-patterns/{pattern_id}",
    operation_id="shift_patterns_update",
    summary="Update shift pattern",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "shift_patterns.update"},
)
def update_shift_pattern(
    pattern_id: int,
    payload: ShiftPatternPatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("shift_patterns.update")),
    db: OrmSession = Depends(get_db),
) -> ShiftPatternOut:
    obj = _get_or_404(db, ShiftPattern, pattern_id, "Shift pattern")
    before = _pattern_snapshot(obj)
    data = payload.model_dump(exclude_unset=True)
    new_site_id = data.get("site_id", obj.site_id)
    new_team_id = data.get("team_id", obj.team_id)
    if "site_id" in data and data["site_id"] is not None:
        _ensure_site_exists(db, data["site_id"])
    if "team_id" in data and new_team_id is not None:
        team = _get_or_404(db, Team, new_team_id, "Team")
        ensure_same_site(
            resource_site_id=team.site_id, expected_site_id=new_site_id, field="team_id"
        )
    _apply_patch(obj, payload, ["site_id", "team_id", "code", "name", "cycle_weeks", "anchor_date"])
    # if cycle_weeks shrank, remove out-of-range slots
    if "cycle_weeks" in data and data["cycle_weeks"] is not None:
        for slot in list(obj.slots):
            if slot.week_index >= obj.cycle_weeks:
                db.delete(slot)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Shift pattern code already exists for this site."
        ) from None
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.shift_pattern.update",
        resource_type="shift_pattern",
        resource_id=obj.id,
        before=before,
        after=_pattern_snapshot(obj),
    )
    db.flush()
    return ShiftPatternOut.model_validate(obj)


@router.post(
    "/shift-patterns/{pattern_id}/archive",
    operation_id="shift_patterns_archive",
    summary="Archive shift pattern",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "shift_patterns.archive"},
)
def archive_shift_pattern(
    pattern_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("shift_patterns.archive")),
    db: OrmSession = Depends(get_db),
) -> ShiftPatternOut:
    obj = _get_or_404(db, ShiftPattern, pattern_id, "Shift pattern")
    before = _pattern_snapshot(obj)
    if obj.archived_at is None:
        obj.archived_at = datetime.now(UTC)
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.shift_pattern.archive",
            resource_type="shift_pattern",
            resource_id=obj.id,
            before=before,
            after=_pattern_snapshot(obj),
        )
        db.flush()
    return ShiftPatternOut.model_validate(obj)


@router.post(
    "/shift-patterns/{pattern_id}/restore",
    operation_id="shift_patterns_restore",
    summary="Restore shift pattern",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "shift_patterns.archive"},
)
def restore_shift_pattern(
    pattern_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("shift_patterns.archive")),
    db: OrmSession = Depends(get_db),
) -> ShiftPatternOut:
    obj = _get_or_404(db, ShiftPattern, pattern_id, "Shift pattern")
    before = _pattern_snapshot(obj)
    if obj.archived_at is not None:
        obj.archived_at = None
        db.flush()
        _audit_mutation(
            db,
            ctx=ctx,
            req=req,
            action="org.shift_pattern.restore",
            resource_type="shift_pattern",
            resource_id=obj.id,
            before=before,
            after=_pattern_snapshot(obj),
        )
        db.flush()
    return ShiftPatternOut.model_validate(obj)


@router.get(
    "/shift-patterns/{pattern_id}/slots",
    operation_id="shift_pattern_slots_get",
    summary="Get shift pattern slots",
    openapi_extra={"x-permission": "shift_patterns.read"},
)
def get_shift_pattern_slots(
    pattern_id: int,
    _ctx: AuthContext = Depends(require_permission("shift_patterns.read")),
    db: OrmSession = Depends(get_db),
) -> list[PatternSlotOut]:
    pattern = _get_or_404(db, ShiftPattern, pattern_id, "Shift pattern")
    slots = list(
        db.scalars(
            select(ShiftPatternSlot)
            .where(ShiftPatternSlot.pattern_id == pattern.id)
            .order_by(ShiftPatternSlot.week_index, ShiftPatternSlot.weekday)
        ).all()
    )
    return [PatternSlotOut.model_validate(s) for s in slots]


@router.put(
    "/shift-patterns/{pattern_id}/slots",
    operation_id="shift_pattern_slots_replace",
    summary="Replace shift pattern slots atomically",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "shift_patterns.update"},
)
def replace_shift_pattern_slots(
    pattern_id: int,
    payload: SlotsReplaceRequest,
    req: Request,
    ctx: AuthContext = Depends(require_permission("shift_patterns.update")),
    db: OrmSession = Depends(get_db),
) -> list[PatternSlotOut]:
    pattern = _get_or_404(db, ShiftPattern, pattern_id, "Shift pattern")
    # validate full set first
    seen: set[tuple[int, int]] = set()
    for slot in payload.slots:
        if slot.week_index < 0 or slot.week_index >= pattern.cycle_weeks:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail=(
                    f"week_index {slot.week_index} out of range for cycle_weeks "
                    f"{pattern.cycle_weeks}"
                ),
                errors=[{"field": "week_index", "code": "out_of_range"}],
            )
        if slot.weekday < 1 or slot.weekday > 7:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="weekday must be 1..7",
                errors=[{"field": "weekday", "code": "out_of_range"}],
            )
        key = (slot.week_index, slot.weekday)
        if key in seen:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail=f"Duplicate slot {key}",
                errors=[{"field": "slots", "code": "duplicate_slot"}],
            )
        seen.add(key)
        if slot.shift_template_id is not None:
            tmpl = _get_or_404(db, ShiftTemplate, slot.shift_template_id, "Shift template")
            ensure_same_site(
                resource_site_id=tmpl.site_id,
                expected_site_id=pattern.site_id,
                field="shift_template_id",
            )

    before_slots = [
        {"week_index": s.week_index, "weekday": s.weekday, "shift_template_id": s.shift_template_id}
        for s in db.scalars(
            select(ShiftPatternSlot)
            .where(ShiftPatternSlot.pattern_id == pattern.id)
            .order_by(ShiftPatternSlot.week_index, ShiftPatternSlot.weekday)
        ).all()
    ]
    # atomic replace
    db.execute(delete(ShiftPatternSlot).where(ShiftPatternSlot.pattern_id == pattern.id))
    new_rows: list[ShiftPatternSlot] = []
    for slot in payload.slots:
        row = ShiftPatternSlot(
            pattern_id=pattern.id,
            week_index=slot.week_index,
            weekday=slot.weekday,
            shift_template_id=slot.shift_template_id,
        )
        db.add(row)
        new_rows.append(row)
    db.flush()
    after_slots = [
        {"week_index": s.week_index, "weekday": s.weekday, "shift_template_id": s.shift_template_id}
        for s in payload.slots
    ]
    _audit_mutation(
        db,
        ctx=ctx,
        req=req,
        action="org.shift_pattern.update",
        resource_type="shift_pattern",
        resource_id=pattern.id,
        before={"slots": before_slots},
        after={"slots": after_slots, "slot_count": len(after_slots)},
    )
    db.flush()
    # return ordered
    slots = list(
        db.scalars(
            select(ShiftPatternSlot)
            .where(ShiftPatternSlot.pattern_id == pattern.id)
            .order_by(ShiftPatternSlot.week_index, ShiftPatternSlot.weekday)
        ).all()
    )
    return [PatternSlotOut.model_validate(s) for s in slots]
