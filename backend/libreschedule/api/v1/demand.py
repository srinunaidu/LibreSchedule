# SPDX-License-Identifier: Apache-2.0
"""Demand history endpoints (B14)."""

from __future__ import annotations

from datetime import UTC, datetime
from datetime import date as date_type
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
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
from libreschedule.core.pagination import page_response, parse_pagination
from libreschedule.errors import ProblemError
from libreschedule.models import (
    DemandHistory,
    DemandHistoryInterval,
    DemandTemplate,
    Team,
)
from libreschedule.services.demand import (
    DemandGrain,
    DemandIntervalGrain,
    generate_intervals_from_daily,
    purge_demand_history,
    resolve_and_validate_grain,
    upsert_interval_rows,
    upsert_rows,
    validate_headcount,
    validate_interval_minutes,
)
from libreschedule.services.demand import copy_week as copy_week_service
from libreschedule.services.demand_templates import (
    TemplateRowInput,
    replace_template_rows,
)
from libreschedule.services.demand_templates import apply_template as apply_template_service

router = APIRouter(prefix="/demand", tags=["demand"])


class DemandUpsertIn(BaseModel):
    team_id: int
    job_role_id: int
    shift_block_id: int
    date: date_type
    required_headcount: int = Field(ge=0, le=1000)


class DemandBulkUpsertIn(BaseModel):
    items: list[DemandUpsertIn] = Field(min_length=1, max_length=5000)
    site_id: int | None = None


class DemandCopyWeekIn(BaseModel):
    site_id: int
    team_id: int
    source_week_start: date_type
    target_week_start: date_type


class DemandPatchIn(BaseModel):
    required_headcount: int = Field(ge=0, le=1000)


class DemandPurgeIn(BaseModel):
    dry_run: bool = True
    batch_size: int = Field(default=1000, ge=1, le=5000)


class DemandOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    team_id: int
    job_role_id: int
    shift_block_id: int
    date: date_type
    required_headcount: int
    source: str
    updated_by: int | None
    updated_at: datetime


class DemandPage(BaseModel):
    items: list[DemandOut]
    total: int
    page: int
    page_size: int


class DemandUpsertResult(BaseModel):
    item: DemandOut
    created: bool
    updated: bool
    skipped: bool


class DemandBulkResult(BaseModel):
    created: int
    updated: int
    skipped: int
    total: int


class DemandCopyWeekResult(BaseModel):
    created: int
    updated: int
    skipped: int
    total: int
    source_week_start: str
    target_week_start: str


class DemandPurgeResult(BaseModel):
    ok: bool
    dry_run: bool
    cutoff_date: str
    eligible: int
    deleted: int


def _snapshot(row: DemandHistory) -> dict[str, Any]:
    return {
        "id": row.id,
        "team_id": row.team_id,
        "job_role_id": row.job_role_id,
        "shift_block_id": row.shift_block_id,
        "date": row.date.isoformat(),
        "required_headcount": row.required_headcount,
        "source": row.source,
        "updated_by": row.updated_by,
    }


def _audit(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    action: str,
    resource_id: int | None,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    write_audit(
        db,
        action=action,
        resource_type="demand_history",
        resource_id=resource_id,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


def _get_or_404(db: OrmSession, demand_id: int) -> DemandHistory:
    row = db.get(DemandHistory, demand_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Demand history row not found.")
    return row


def _upsert_one(
    db: OrmSession,
    *,
    payload: DemandUpsertIn,
    ctx: AuthContext,
    req: Request,
    expected_site_id: int | None = None,
) -> DemandUpsertResult:
    grain = DemandGrain(
        team_id=payload.team_id,
        job_role_id=payload.job_role_id,
        shift_block_id=payload.shift_block_id,
        date=payload.date,
        required_headcount=payload.required_headcount,
    )
    # Resolve for site validation (also gives 404/400/422 as needed)
    resolve_and_validate_grain(
        db,
        team_id=grain.team_id,
        job_role_id=grain.job_role_id,
        shift_block_id=grain.shift_block_id,
        demand_date=grain.date,
        required_headcount=grain.required_headcount,
        expected_site_id=expected_site_id,
    )
    existing = db.scalar(
        select(DemandHistory).where(
            DemandHistory.team_id == grain.team_id,
            DemandHistory.job_role_id == grain.job_role_id,
            DemandHistory.shift_block_id == grain.shift_block_id,
            DemandHistory.date == grain.date,
        )
    )
    before = _snapshot(existing) if existing is not None else None
    result = upsert_rows(
        db,
        grains=[grain],
        source="manual",
        updated_by=ctx.user.id,
        expected_site_id=expected_site_id,
    )
    row = db.scalar(
        select(DemandHistory).where(
            DemandHistory.team_id == grain.team_id,
            DemandHistory.job_role_id == grain.job_role_id,
            DemandHistory.shift_block_id == grain.shift_block_id,
            DemandHistory.date == grain.date,
        )
    )
    assert row is not None
    action = "demand_history.create" if before is None else "demand_history.update"
    _audit(
        db,
        ctx=ctx,
        req=req,
        action=action,
        resource_id=row.id,
        before=before,
        after=_snapshot(row),
    )
    db.refresh(row)
    return DemandUpsertResult(
        item=DemandOut.model_validate(row),
        created=result["created"] == 1,
        updated=result["updated"] == 1,
        skipped=result["skipped"] == 1,
    )


@router.get(
    "",
    operation_id="demand_list",
    summary="List demand history",
    openapi_extra={"x-permission": "demand_history.read"},
)
def list_demand(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=100),
    site_id: int | None = Query(default=None),
    team_id: int | None = Query(default=None),
    job_role_id: int | None = Query(default=None),
    shift_block_id: int | None = Query(default=None),
    date_from: date_type | None = Query(default=None),
    date_to: date_type | None = Query(default=None),
    _ctx: AuthContext = Depends(require_permission("demand_history.read")),
    db: OrmSession = Depends(get_db),
) -> DemandPage:
    stmt = select(DemandHistory)
    if site_id is not None:
        stmt = stmt.join(Team, Team.id == DemandHistory.team_id).where(Team.site_id == site_id)
    if team_id is not None:
        stmt = stmt.where(DemandHistory.team_id == team_id)
    if job_role_id is not None:
        stmt = stmt.where(DemandHistory.job_role_id == job_role_id)
    if shift_block_id is not None:
        stmt = stmt.where(DemandHistory.shift_block_id == shift_block_id)
    if date_from is not None:
        stmt = stmt.where(DemandHistory.date >= date_from)
    if date_to is not None:
        stmt = stmt.where(DemandHistory.date <= date_to)
    paging = parse_pagination(page=page, page_size=page_size)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    items = list(
        db.scalars(
            stmt.order_by(
                DemandHistory.date,
                DemandHistory.team_id,
                DemandHistory.job_role_id,
                DemandHistory.shift_block_id,
                DemandHistory.id,
            )
            .offset(paging.offset)
            .limit(paging.page_size)
        ).all()
    )
    return DemandPage(**page_response([DemandOut.model_validate(x) for x in items], total, paging))


@router.post(
    "/upsert",
    operation_id="demand_upsert",
    summary="Upsert demand history row (idempotent grain key)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "demand_history.create"},
)
def upsert_demand(
    payload: DemandUpsertIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("demand_history.create")),
    db: OrmSession = Depends(get_db),
) -> DemandUpsertResult:
    result = _upsert_one(db, payload=payload, ctx=ctx, req=req)
    db.flush()
    return result


@router.post(
    "/bulk-upsert",
    operation_id="demand_bulk_upsert",
    summary="Bulk upsert demand history rows (atomic)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "demand_history.create"},
)
def bulk_upsert_demand(
    payload: DemandBulkUpsertIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("demand_history.create")),
    db: OrmSession = Depends(get_db),
) -> DemandBulkResult:
    grains = [
        DemandGrain(
            team_id=i.team_id,
            job_role_id=i.job_role_id,
            shift_block_id=i.shift_block_id,
            date=i.date,
            required_headcount=i.required_headcount,
        )
        for i in payload.items
    ]
    result = upsert_rows(
        db,
        grains=grains,
        source="manual",
        updated_by=ctx.user.id,
        expected_site_id=payload.site_id,
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="demand_history.bulk_upsert",
        resource_id=None,
        before=None,
        after={
            "site_id": payload.site_id,
            "count": len(grains),
            **result,
        },
    )
    return DemandBulkResult(**result)


@router.post(
    "/copy-week",
    operation_id="demand_copy_week",
    summary="Copy demand week to a target ISO week (same site/team)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "demand_history.create"},
)
def copy_week(
    payload: DemandCopyWeekIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("demand_history.create")),
    db: OrmSession = Depends(get_db),
) -> DemandCopyWeekResult:
    result = copy_week_service(
        db,
        site_id=payload.site_id,
        team_id=payload.team_id,
        source_week_start=payload.source_week_start,
        target_week_start=payload.target_week_start,
        actor_user_id=ctx.user.id,
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="demand_history.copy_week",
        resource_id=None,
        before=None,
        after={
            "site_id": payload.site_id,
            "team_id": payload.team_id,
            **result,
        },
    )
    return DemandCopyWeekResult(**result)


class DemandTemplateRowIn(BaseModel):
    day_of_week: int = Field(ge=0, le=6)
    job_role_id: int
    shift_block_id: int
    interval_start_minutes: int | None = Field(default=None, ge=0, lt=1440)
    required_headcount: int = Field(ge=0, le=1000)


class DemandTemplateCreateIn(BaseModel):
    site_id: int
    team_id: int
    name: str = Field(min_length=1, max_length=200)
    rows: list[DemandTemplateRowIn] = Field(default_factory=list, max_length=5000)


class DemandTemplateUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    active: bool | None = None
    rows: list[DemandTemplateRowIn] | None = Field(default=None, max_length=5000)


class DemandTemplateRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    day_of_week: int
    job_role_id: int
    shift_block_id: int
    interval_start_minutes: int | None
    required_headcount: int


class DemandTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    site_id: int
    team_id: int
    name: str
    active: bool
    created_by: int | None
    updated_at: datetime
    rows: list[DemandTemplateRowOut] = []


class DemandTemplatePage(BaseModel):
    items: list[DemandTemplateOut]
    total: int
    page: int
    page_size: int


class DemandTemplateApplyIn(BaseModel):
    date_from: date_type
    date_to: date_type
    dry_run: bool = False


class DemandTemplateApplyResult(BaseModel):
    template_id: int
    date_from: str
    date_to: str
    dry_run: bool
    created: int
    updated: int
    skipped: int
    total: int
    daily_rows: int
    interval_rows: int


def _snapshot_template(t: DemandTemplate) -> dict[str, Any]:
    return {
        "id": t.id,
        "site_id": t.site_id,
        "team_id": t.team_id,
        "name": t.name,
        "active": t.active,
        "rows": [
            {
                "day_of_week": r.day_of_week,
                "job_role_id": r.job_role_id,
                "shift_block_id": r.shift_block_id,
                "interval_start_minutes": r.interval_start_minutes,
                "required_headcount": r.required_headcount,
            }
            for r in t.rows
        ],
    }


def _template_or_404(db: OrmSession, template_id: int) -> DemandTemplate:
    t = db.get(DemandTemplate, template_id)
    if t is None:
        raise ProblemError(status=404, code="not_found", detail="Demand template not found.")
    return t


def _audit_template(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    action: str,
    resource_id: int | None,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    write_audit(
        db,
        action=action,
        resource_type="demand_template",
        resource_id=resource_id,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


@router.get(
    "/templates",
    operation_id="demand_templates_list",
    summary="List demand templates",
    openapi_extra={"x-permission": "demand_history.read"},
)
def list_demand_templates(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=100),
    site_id: int | None = Query(default=None),
    team_id: int | None = Query(default=None),
    active: bool | None = Query(default=None),
    _ctx: AuthContext = Depends(require_permission("demand_history.read")),
    db: OrmSession = Depends(get_db),
) -> DemandTemplatePage:
    stmt = select(DemandTemplate)
    if site_id is not None:
        stmt = stmt.where(DemandTemplate.site_id == site_id)
    if team_id is not None:
        stmt = stmt.where(DemandTemplate.team_id == team_id)
    if active is not None:
        stmt = stmt.where(DemandTemplate.active == active)
    paging = parse_pagination(page=page, page_size=page_size)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    items = list(
        db.scalars(
            stmt.order_by(DemandTemplate.id.desc()).offset(paging.offset).limit(paging.page_size)
        ).all()
    )
    # ensure rows loaded
    for t in items:
        _ = t.rows
    return DemandTemplatePage(
        **page_response([DemandTemplateOut.model_validate(x) for x in items], total, paging)
    )


@router.post(
    "/templates",
    operation_id="demand_templates_create",
    summary="Create demand template",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "demand_history.create"},
)
def create_demand_template(
    payload: DemandTemplateCreateIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("demand_history.create")),
    db: OrmSession = Depends(get_db),
) -> DemandTemplateOut:
    team = db.get(Team, payload.team_id)
    if team is None:
        raise ProblemError(status=404, code="not_found", detail="Team not found.")
    if team.site_id != payload.site_id:
        raise ProblemError(
            status=400,
            code="site_mismatch",
            detail="Team does not belong to site.",
            errors=[
                {
                    "field": "team_id",
                    "code": "site_mismatch",
                    "message": "team site does not match requested site",
                }
            ],
        )
    existing = db.scalar(
        select(DemandTemplate).where(
            DemandTemplate.site_id == payload.site_id,
            DemandTemplate.team_id == payload.team_id,
            DemandTemplate.name == payload.name,
        )
    )
    if existing is not None:
        raise ProblemError(
            status=409,
            code="conflict",
            detail="Demand template already exists for this site/team/name.",
        )
    t = DemandTemplate(
        site_id=payload.site_id,
        team_id=payload.team_id,
        name=payload.name,
        active=True,
        created_by=ctx.user.id,
        updated_at=datetime.now(UTC),
    )
    db.add(t)
    db.flush()
    row_inputs = [
        TemplateRowInput(
            day_of_week=r.day_of_week,
            job_role_id=r.job_role_id,
            shift_block_id=r.shift_block_id,
            interval_start_minutes=r.interval_start_minutes,
            required_headcount=r.required_headcount,
        )
        for r in payload.rows
    ]
    replace_template_rows(db, template=t, rows=row_inputs)
    db.flush()
    _audit_template(
        db,
        ctx=ctx,
        req=req,
        action="demand_template.create",
        resource_id=t.id,
        before=None,
        after=_snapshot_template(t),
    )
    db.refresh(t)
    _ = t.rows
    return DemandTemplateOut.model_validate(t)


@router.get(
    "/templates/{template_id}",
    operation_id="demand_templates_get",
    summary="Get demand template",
    openapi_extra={"x-permission": "demand_history.read"},
)
def get_demand_template(
    template_id: int,
    _ctx: AuthContext = Depends(require_permission("demand_history.read")),
    db: OrmSession = Depends(get_db),
) -> DemandTemplateOut:
    t = _template_or_404(db, template_id)
    _ = t.rows
    return DemandTemplateOut.model_validate(t)


@router.put(
    "/templates/{template_id}",
    operation_id="demand_templates_update",
    summary="Update demand template",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "demand_history.update"},
)
def update_demand_template(
    template_id: int,
    payload: DemandTemplateUpdateIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("demand_history.update")),
    db: OrmSession = Depends(get_db),
) -> DemandTemplateOut:
    t = _template_or_404(db, template_id)
    before = _snapshot_template(t)
    if payload.name is not None:
        # uniqueness
        other = db.scalar(
            select(DemandTemplate).where(
                DemandTemplate.site_id == t.site_id,
                DemandTemplate.team_id == t.team_id,
                DemandTemplate.name == payload.name,
                DemandTemplate.id != t.id,
            )
        )
        if other is not None:
            raise ProblemError(
                status=409,
                code="conflict",
                detail="Demand template name already exists for this site/team.",
            )
        t.name = payload.name
    if payload.active is not None:
        t.active = payload.active
    if payload.rows is not None:
        row_inputs = [
            TemplateRowInput(
                day_of_week=r.day_of_week,
                job_role_id=r.job_role_id,
                shift_block_id=r.shift_block_id,
                interval_start_minutes=r.interval_start_minutes,
                required_headcount=r.required_headcount,
            )
            for r in payload.rows
        ]
        replace_template_rows(db, template=t, rows=row_inputs)
    t.updated_at = datetime.now(UTC)
    db.flush()
    _audit_template(
        db,
        ctx=ctx,
        req=req,
        action="demand_template.update",
        resource_id=t.id,
        before=before,
        after=_snapshot_template(t),
    )
    db.refresh(t)
    _ = t.rows
    return DemandTemplateOut.model_validate(t)


@router.post(
    "/templates/{template_id}/archive",
    operation_id="demand_templates_archive",
    summary="Archive demand template",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "demand_history.update"},
)
def archive_demand_template(
    template_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("demand_history.update")),
    db: OrmSession = Depends(get_db),
) -> DemandTemplateOut:
    t = _template_or_404(db, template_id)
    before = _snapshot_template(t)
    t.active = False
    t.updated_at = datetime.now(UTC)
    db.flush()
    _audit_template(
        db,
        ctx=ctx,
        req=req,
        action="demand_template.archive",
        resource_id=t.id,
        before=before,
        after=_snapshot_template(t),
    )
    db.refresh(t)
    _ = t.rows
    return DemandTemplateOut.model_validate(t)


@router.post(
    "/templates/{template_id}/apply",
    operation_id="demand_templates_apply",
    summary="Apply demand template to date range (dry-run supported)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "demand_history.create"},
)
def apply_demand_template(
    template_id: int,
    payload: DemandTemplateApplyIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("demand_history.create")),
    db: OrmSession = Depends(get_db),
) -> DemandTemplateApplyResult:
    t = _template_or_404(db, template_id)
    result = apply_template_service(
        db,
        template=t,
        date_from=payload.date_from,
        date_to=payload.date_to,
        actor_user_id=ctx.user.id,
        dry_run=payload.dry_run,
    )
    _audit_template(
        db,
        ctx=ctx,
        req=req,
        action="demand_template.apply",
        resource_id=t.id,
        before=None,
        after=result,
    )
    return DemandTemplateApplyResult(**result)



@router.patch(
    "/{demand_id}",
    operation_id="demand_update",
    summary="Update demand history headcount",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "demand_history.update"},
)
def update_demand(
    demand_id: int,
    payload: DemandPatchIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("demand_history.update")),
    db: OrmSession = Depends(get_db),
) -> DemandOut:
    row = _get_or_404(db, demand_id)
    before = _snapshot(row)
    validate_headcount(payload.required_headcount)
    row.required_headcount = payload.required_headcount
    row.source = "manual"
    row.updated_by = ctx.user.id
    row.updated_at = datetime.now(UTC)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="demand_history.update",
        resource_id=row.id,
        before=before,
        after=_snapshot(row),
    )
    db.refresh(row)
    return DemandOut.model_validate(row)


@router.delete(
    "/{demand_id}",
    operation_id="demand_delete",
    summary="Delete demand history row",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "demand_history.delete"},
)
def delete_demand(
    demand_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("demand_history.delete")),
    db: OrmSession = Depends(get_db),
) -> dict[str, bool]:
    row = _get_or_404(db, demand_id)
    before = _snapshot(row)
    db.delete(row)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="demand_history.delete",
        resource_id=demand_id,
        before=before,
        after=None,
    )
    return {"ok": True}


@router.post(
    "/retention/purge",
    operation_id="demand_retention_purge",
    summary="Purge demand history older than 3 years (dry-run/count supported)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "demand_history.delete"},
)
def purge_demand_retention(
    payload: DemandPurgeIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("demand_history.delete")),
    db: OrmSession = Depends(get_db),
) -> DemandPurgeResult:
    result = purge_demand_history(
        db,
        dry_run=payload.dry_run,
        batch_size=payload.batch_size,
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="demand_history.purge",
        resource_id=None,
        before=None,
        after=result,
    )
    return DemandPurgeResult(**result)


class DemandIntervalUpsertIn(BaseModel):
    team_id: int
    job_role_id: int
    shift_block_id: int
    date: date_type
    interval_start_minutes: int = Field(ge=0, lt=1440)
    required_headcount: int = Field(ge=0, le=1000)


class DemandIntervalBulkUpsertIn(BaseModel):
    items: list[DemandIntervalUpsertIn] = Field(min_length=1, max_length=5000)
    site_id: int | None = None


class DemandIntervalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    team_id: int
    job_role_id: int
    shift_block_id: int
    date: date_type
    interval_start_minutes: int
    required_headcount: int
    source: str
    updated_by: int | None
    updated_at: datetime


class DemandIntervalPage(BaseModel):
    items: list[DemandIntervalOut]
    total: int
    page: int
    page_size: int


class DemandIntervalBulkResult(BaseModel):
    created: int
    updated: int
    skipped: int
    total: int


class DemandGenerateIn(BaseModel):
    site_id: int
    team_id: int
    date_from: date_type
    date_to: date_type
    interval_minutes: int = Field(default=60)
    source: str = "daily"
    dry_run: bool = False


class DemandGenerateResult(BaseModel):
    created: int
    updated: int
    skipped: int
    total: int
    site_id: int
    team_id: int
    date_from: str
    date_to: str
    interval_minutes: int
    source_rows: int
    generated_rows: int
    skipped_no_window: list[dict[str, Any]]
    dry_run: bool


def _snapshot_interval(row: DemandHistoryInterval) -> dict[str, Any]:
    return {
        "id": row.id,
        "team_id": row.team_id,
        "job_role_id": row.job_role_id,
        "shift_block_id": row.shift_block_id,
        "date": row.date.isoformat(),
        "interval_start_minutes": row.interval_start_minutes,
        "required_headcount": row.required_headcount,
        "source": row.source,
        "updated_by": row.updated_by,
    }


def _audit_interval(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    action: str,
    resource_id: int | None,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    write_audit(
        db,
        action=action,
        resource_type="demand_history_interval",
        resource_id=resource_id,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


@router.get(
    "/intervals",
    operation_id="demand_intervals_list",
    summary="List interval demand history",
    openapi_extra={"x-permission": "demand_history.read"},
)
def list_demand_intervals(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=100),
    site_id: int | None = Query(default=None),
    team_id: int | None = Query(default=None),
    job_role_id: int | None = Query(default=None),
    shift_block_id: int | None = Query(default=None),
    date_from: date_type | None = Query(default=None),
    date_to: date_type | None = Query(default=None),
    _ctx: AuthContext = Depends(require_permission("demand_history.read")),
    db: OrmSession = Depends(get_db),
) -> DemandIntervalPage:
    stmt = select(DemandHistoryInterval)
    if site_id is not None:
        stmt = stmt.join(Team, Team.id == DemandHistoryInterval.team_id).where(
            Team.site_id == site_id
        )
    if team_id is not None:
        stmt = stmt.where(DemandHistoryInterval.team_id == team_id)
    if job_role_id is not None:
        stmt = stmt.where(DemandHistoryInterval.job_role_id == job_role_id)
    if shift_block_id is not None:
        stmt = stmt.where(DemandHistoryInterval.shift_block_id == shift_block_id)
    if date_from is not None:
        stmt = stmt.where(DemandHistoryInterval.date >= date_from)
    if date_to is not None:
        stmt = stmt.where(DemandHistoryInterval.date <= date_to)
    paging = parse_pagination(page=page, page_size=page_size)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    items = list(
        db.scalars(
            stmt.order_by(
                DemandHistoryInterval.date,
                DemandHistoryInterval.interval_start_minutes,
                DemandHistoryInterval.team_id,
                DemandHistoryInterval.job_role_id,
                DemandHistoryInterval.shift_block_id,
                DemandHistoryInterval.id,
            )
            .offset(paging.offset)
            .limit(paging.page_size)
        ).all()
    )
    return DemandIntervalPage(
        **page_response([DemandIntervalOut.model_validate(x) for x in items], total, paging)
    )


@router.post(
    "/intervals/bulk-upsert",
    operation_id="demand_intervals_bulk_upsert",
    summary="Bulk upsert interval demand rows (atomic)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "demand_history.create"},
)
def bulk_upsert_demand_intervals(
    payload: DemandIntervalBulkUpsertIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("demand_history.create")),
    db: OrmSession = Depends(get_db),
) -> DemandIntervalBulkResult:
    grains = [
        DemandIntervalGrain(
            team_id=i.team_id,
            job_role_id=i.job_role_id,
            shift_block_id=i.shift_block_id,
            date=i.date,
            interval_start_minutes=i.interval_start_minutes,
            required_headcount=i.required_headcount,
        )
        for i in payload.items
    ]
    result = upsert_interval_rows(
        db,
        grains=grains,
        source="manual",
        updated_by=ctx.user.id,
        expected_site_id=payload.site_id,
    )
    _audit_interval(
        db,
        ctx=ctx,
        req=req,
        action="demand_interval.bulk_upsert",
        resource_id=None,
        before=None,
        after={"site_id": payload.site_id, "count": len(grains), **result},
    )
    return DemandIntervalBulkResult(**result)


@router.post(
    "/generate",
    operation_id="demand_generate_intervals",
    summary="Generate interval demand from daily demand (deterministic, idempotent)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "demand_history.create"},
)
def generate_demand_intervals(
    payload: DemandGenerateIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("demand_history.create")),
    db: OrmSession = Depends(get_db),
) -> DemandGenerateResult:
    if payload.source != "daily":
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Unsupported generate source.",
            errors=[
                {
                    "field": "source",
                    "code": "unsupported_source",
                    "message": "supported sources: daily",
                }
            ],
        )
    validate_interval_minutes(payload.interval_minutes, field="interval_minutes")
    result = generate_intervals_from_daily(
        db,
        site_id=payload.site_id,
        team_id=payload.team_id,
        date_from=payload.date_from,
        date_to=payload.date_to,
        interval_minutes=payload.interval_minutes,
        actor_user_id=ctx.user.id,
        source="generated",
        dry_run=payload.dry_run,
    )
    _audit_interval(
        db,
        ctx=ctx,
        req=req,
        action="demand_interval.generate",
        resource_id=None,
        before=None,
        after={
            "site_id": payload.site_id,
            "team_id": payload.team_id,
            "date_from": payload.date_from.isoformat(),
            "date_to": payload.date_to.isoformat(),
            "interval_minutes": payload.interval_minutes,
            "source": payload.source,
            "dry_run": payload.dry_run,
            "created": result["created"],
            "updated": result["updated"],
            "skipped": result["skipped"],
            "total": result["total"],
            "source_rows": result["source_rows"],
            "generated_rows": result["generated_rows"],
        },
    )
    return DemandGenerateResult(**result)
