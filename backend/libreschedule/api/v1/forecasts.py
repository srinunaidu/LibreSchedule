# SPDX-License-Identifier: Apache-2.0
"""Forecasting endpoints (B15)."""

from __future__ import annotations

from datetime import UTC, datetime
from datetime import date as date_type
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
from libreschedule.core.jobs import request_cancel
from libreschedule.core.pagination import page_response, parse_pagination
from libreschedule.errors import ProblemError
from libreschedule.models import (
    ForecastEvaluation,
    ForecastOverride,
    ForecastRun,
    Job,
)
from libreschedule.services.forecasting import (
    create_forecast_run,
    get_effective_forecast_rows,
    get_run_or_404,
    mark_run_cancelled,
    reconcile_run_status,
)
from libreschedule.services.forecasting.registry import list_models

router = APIRouter(tags=["forecasts"])


class ForecastRunCreateIn(BaseModel):
    site_id: int | None = None
    horizon_start: date_type | None = None
    horizon_weeks: int | None = Field(default=None, ge=1, le=12)
    method: Literal["dow_trend", "dow_median"] | None = None
    model_id: str | None = Field(default=None, min_length=1, max_length=128)


class ForecastRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    site_id: int | None
    horizon_start: date_type
    horizon_end: date_type
    method: str
    model_id: str | None = None
    selection_scope: str | None = None
    params: dict[str, Any]
    status: str
    wmape: float | None
    mae: float | None
    bias: float | None
    created_by: int | None
    created_at: datetime
    finished_at: datetime | None
    job_id: int | None = None


class ForecastRunPage(BaseModel):
    items: list[ForecastRunOut]
    total: int
    page: int
    page_size: int


class ForecastRunCreateOut(BaseModel):
    run: ForecastRunOut
    job_id: int


class ForecastModelOut(BaseModel):
    model_id: str
    name: str
    description: str
    min_history: int
    supports_intervals: bool
    supports_p10_p90: bool
    engine_version: str


class ForecastModelListOut(BaseModel):
    items: list[ForecastModelOut]


class ForecastOut(BaseModel):
    id: int
    run_id: int
    team_id: int
    job_role_id: int
    shift_block_id: int
    date: date_type
    required_headcount: int
    p10: float
    p90: float
    method: str
    is_fallback: bool = False
    override_id: int | None = None
    effective_required_headcount: int
    is_override: bool
    override_reason: str | None = None


class ForecastPage(BaseModel):
    items: list[ForecastOut]
    total: int
    page: int
    page_size: int


class EvaluationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int
    team_id: int
    job_role_id: int
    shift_block_id: int
    eval_date: date_type
    predicted: float
    actual: int
    abs_error: float


class EvaluationPage(BaseModel):
    items: list[EvaluationOut]
    total: int
    page: int
    page_size: int


class OverrideCreateIn(BaseModel):
    team_id: int
    job_role_id: int
    shift_block_id: int
    date: date_type
    required_headcount: int = Field(ge=0)
    reason: str | None = Field(default=None, max_length=2000)


class OverridePatchIn(BaseModel):
    required_headcount: int | None = Field(default=None, ge=0)
    reason: str | None = Field(default=None, max_length=2000)


class OverrideOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    team_id: int
    job_role_id: int
    shift_block_id: int
    date: date_type
    required_headcount: int
    reason: str | None
    created_by: int | None
    updated_at: datetime


class OverridePage(BaseModel):
    items: list[OverrideOut]
    total: int
    page: int
    page_size: int


def _run_out(run: ForecastRun) -> ForecastRunOut:
    params = run.params or {}
    job_id = params.get("job_id") if isinstance(params, dict) else None
    model_id = params.get("model_id") if isinstance(params, dict) else None
    selection_scope = params.get("selection_scope") if isinstance(params, dict) else None
    return ForecastRunOut(
        id=run.id,
        site_id=run.site_id,
        horizon_start=run.horizon_start,
        horizon_end=run.horizon_end,
        method=run.method.value if hasattr(run.method, "value") else str(run.method),
        model_id=str(model_id) if isinstance(model_id, str) else None,
        selection_scope=str(selection_scope) if isinstance(selection_scope, str) else None,
        params=params if isinstance(params, dict) else {},
        status=run.status,
        wmape=float(run.wmape) if run.wmape is not None else None,
        mae=float(run.mae) if run.mae is not None else None,
        bias=float(run.bias) if run.bias is not None else None,
        created_by=run.created_by,
        created_at=run.created_at,
        finished_at=run.finished_at,
        job_id=int(job_id) if isinstance(job_id, int) else None,
    )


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


def _override_snapshot(row: ForecastOverride) -> dict[str, Any]:
    return {
        "id": row.id,
        "team_id": row.team_id,
        "job_role_id": row.job_role_id,
        "shift_block_id": row.shift_block_id,
        "date": row.date.isoformat(),
        "required_headcount": row.required_headcount,
        "reason": row.reason,
        "created_by": row.created_by,
    }


@router.get(
    "/forecasts/models",
    operation_id="forecast_models_list",
    summary="List available forecast models",
    openapi_extra={"x-permission": "forecast_runs.read"},
)
def list_forecast_models(
    _ctx: AuthContext = Depends(require_permission("forecast_runs.read")),
) -> ForecastModelListOut:
    return ForecastModelListOut(
        items=[
            ForecastModelOut(
                model_id=m.model_id,
                name=m.name,
                description=m.description,
                min_history=m.min_history,
                supports_intervals=m.supports_intervals,
                supports_p10_p90=m.supports_p10_p90,
                engine_version=m.engine_version,
            )
            for m in list_models()
        ]
    )


@router.post(
    "/forecasts/runs",
    operation_id="forecast_runs_create",
    summary="Create and enqueue a forecast run",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "forecast_runs.create"},
)
def create_run(
    payload: ForecastRunCreateIn,
    req: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_permission("forecast_runs.create")),
    db: OrmSession = Depends(get_db),
) -> ForecastRunCreateOut:
    run, job = create_forecast_run(
        db,
        site_id=payload.site_id,
        horizon_start=payload.horizon_start,
        horizon_weeks=payload.horizon_weeks,
        method=payload.method,
        model_id=payload.model_id,
        created_by=ctx.user.id,
        idempotency_key=idempotency_key,
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="forecast.run",
        resource_type="forecast_run",
        resource_id=run.id,
        before=None,
        after={
            "id": run.id,
            "site_id": run.site_id,
            "horizon_start": run.horizon_start.isoformat(),
            "horizon_end": run.horizon_end.isoformat(),
            "method": run.method.value if hasattr(run.method, "value") else str(run.method),
            "model_id": (run.params or {}).get("model_id"),
            "selection_scope": (run.params or {}).get("selection_scope"),
            "job_id": job.id,
            "params": run.params,
        },
    )
    db.flush()
    return ForecastRunCreateOut(run=_run_out(run), job_id=job.id)


@router.get(
    "/forecasts/runs",
    operation_id="forecast_runs_list",
    summary="List forecast runs",
    openapi_extra={"x-permission": "forecast_runs.read"},
)
def list_runs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=100),
    site_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    _ctx: AuthContext = Depends(require_permission("forecast_runs.read")),
    db: OrmSession = Depends(get_db),
) -> ForecastRunPage:
    stmt = select(ForecastRun)
    if site_id is not None:
        stmt = stmt.where(ForecastRun.site_id == site_id)
    if status is not None:
        stmt = stmt.where(ForecastRun.status == status)
    paging = parse_pagination(page=page, page_size=page_size)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    items = list(
        db.scalars(
            stmt.order_by(ForecastRun.created_at.desc(), ForecastRun.id.desc())
            .offset(paging.offset)
            .limit(paging.page_size)
        ).all()
    )
    for x in items:
        reconcile_run_status(db, x)
    return ForecastRunPage(**page_response([_run_out(x) for x in items], total, paging))


@router.get(
    "/forecasts/runs/{run_id}",
    operation_id="forecast_runs_get",
    summary="Get a forecast run",
    openapi_extra={"x-permission": "forecast_runs.read"},
)
def get_run(
    run_id: int,
    _ctx: AuthContext = Depends(require_permission("forecast_runs.read")),
    db: OrmSession = Depends(get_db),
) -> ForecastRunOut:
    run = get_run_or_404(db, run_id)
    return _run_out(run)


@router.post(
    "/forecasts/runs/{run_id}/cancel",
    operation_id="forecast_runs_cancel",
    summary="Cancel a forecast run",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "forecast_runs.cancel"},
)
def cancel_run(
    run_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("forecast_runs.cancel")),
    db: OrmSession = Depends(get_db),
) -> ForecastRunOut:
    run = get_run_or_404(db, run_id)
    before = {"id": run.id, "status": run.status}
    # cancel linked job if present
    params = run.params or {}
    job_id = params.get("job_id") if isinstance(params, dict) else None
    if isinstance(job_id, int):
        job = db.get(Job, job_id)
        if job is not None:
            request_cancel(db, job)
    mark_run_cancelled(db, run_id=run.id)
    db.refresh(run)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="forecast.run",
        resource_type="forecast_run",
        resource_id=run.id,
        before=before,
        after={"id": run.id, "status": run.status, "cancel_requested": True},
    )
    db.flush()
    return _run_out(run)


@router.get(
    "/forecasts",
    operation_id="forecasts_list",
    summary="List forecasts (effective, with override marker)",
    openapi_extra={"x-permission": "forecasts.read"},
)
def list_forecasts(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=100),
    run_id: int | None = Query(default=None),
    site_id: int | None = Query(default=None),
    team_id: int | None = Query(default=None),
    job_role_id: int | None = Query(default=None),
    shift_block_id: int | None = Query(default=None),
    date_from: date_type | None = Query(default=None),
    date_to: date_type | None = Query(default=None),
    _ctx: AuthContext = Depends(require_permission("forecasts.read")),
    db: OrmSession = Depends(get_db),
) -> ForecastPage:
    items, total = get_effective_forecast_rows(
        db,
        run_id=run_id,
        site_id=site_id,
        team_id=team_id,
        job_role_id=job_role_id,
        shift_block_id=shift_block_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
    paging = parse_pagination(page=page, page_size=page_size)
    return ForecastPage(**page_response([ForecastOut(**x) for x in items], total, paging))


@router.get(
    "/forecasts/evaluations",
    operation_id="forecast_evaluations_list",
    summary="List forecast evaluations (backtest)",
    openapi_extra={"x-permission": "forecast_evaluations.read"},
)
def list_evaluations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=100),
    run_id: int | None = Query(default=None),
    site_id: int | None = Query(default=None),
    team_id: int | None = Query(default=None),
    job_role_id: int | None = Query(default=None),
    shift_block_id: int | None = Query(default=None),
    date_from: date_type | None = Query(default=None),
    date_to: date_type | None = Query(default=None),
    _ctx: AuthContext = Depends(require_permission("forecast_evaluations.read")),
    db: OrmSession = Depends(get_db),
) -> EvaluationPage:
    stmt = select(ForecastEvaluation)
    if run_id is not None:
        stmt = stmt.where(ForecastEvaluation.run_id == run_id)
    if site_id is not None:
        from libreschedule.models import Team as TeamModel

        stmt = stmt.join(TeamModel, TeamModel.id == ForecastEvaluation.team_id).where(
            TeamModel.site_id == site_id
        )
    if team_id is not None:
        stmt = stmt.where(ForecastEvaluation.team_id == team_id)
    if job_role_id is not None:
        stmt = stmt.where(ForecastEvaluation.job_role_id == job_role_id)
    if shift_block_id is not None:
        stmt = stmt.where(ForecastEvaluation.shift_block_id == shift_block_id)
    if date_from is not None:
        stmt = stmt.where(ForecastEvaluation.eval_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(ForecastEvaluation.eval_date <= date_to)
    paging = parse_pagination(page=page, page_size=page_size)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    items = list(
        db.scalars(
            stmt.order_by(
                ForecastEvaluation.eval_date,
                ForecastEvaluation.team_id,
                ForecastEvaluation.job_role_id,
                ForecastEvaluation.shift_block_id,
                ForecastEvaluation.id,
            )
            .offset(paging.offset)
            .limit(paging.page_size)
        ).all()
    )
    return EvaluationPage(
        **page_response([EvaluationOut.model_validate(x) for x in items], total, paging)
    )


@router.get(
    "/forecast-overrides",
    operation_id="forecast_overrides_list",
    summary="List forecast overrides",
    openapi_extra={"x-permission": "forecast_overrides.read"},
)
def list_overrides(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=100),
    team_id: int | None = Query(default=None),
    job_role_id: int | None = Query(default=None),
    shift_block_id: int | None = Query(default=None),
    date_from: date_type | None = Query(default=None),
    date_to: date_type | None = Query(default=None),
    _ctx: AuthContext = Depends(require_permission("forecast_overrides.read")),
    db: OrmSession = Depends(get_db),
) -> OverridePage:
    stmt = select(ForecastOverride)
    if team_id is not None:
        stmt = stmt.where(ForecastOverride.team_id == team_id)
    if job_role_id is not None:
        stmt = stmt.where(ForecastOverride.job_role_id == job_role_id)
    if shift_block_id is not None:
        stmt = stmt.where(ForecastOverride.shift_block_id == shift_block_id)
    if date_from is not None:
        stmt = stmt.where(ForecastOverride.date >= date_from)
    if date_to is not None:
        stmt = stmt.where(ForecastOverride.date <= date_to)
    paging = parse_pagination(page=page, page_size=page_size)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    items = list(
        db.scalars(
            stmt.order_by(
                ForecastOverride.date,
                ForecastOverride.team_id,
                ForecastOverride.job_role_id,
                ForecastOverride.shift_block_id,
                ForecastOverride.id,
            )
            .offset(paging.offset)
            .limit(paging.page_size)
        ).all()
    )
    return OverridePage(
        **page_response([OverrideOut.model_validate(x) for x in items], total, paging)
    )


@router.post(
    "/forecast-overrides",
    operation_id="forecast_overrides_upsert",
    summary="Create or upsert a forecast override",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "forecast_overrides.create"},
)
def upsert_override(
    payload: OverrideCreateIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("forecast_overrides.create")),
    db: OrmSession = Depends(get_db),
) -> OverrideOut:
    existing = db.scalar(
        select(ForecastOverride).where(
            ForecastOverride.team_id == payload.team_id,
            ForecastOverride.job_role_id == payload.job_role_id,
            ForecastOverride.shift_block_id == payload.shift_block_id,
            ForecastOverride.date == payload.date,
        )
    )
    before = _override_snapshot(existing) if existing is not None else None
    if existing is None:
        row = ForecastOverride(
            team_id=payload.team_id,
            job_role_id=payload.job_role_id,
            shift_block_id=payload.shift_block_id,
            date=payload.date,
            required_headcount=payload.required_headcount,
            reason=payload.reason,
            created_by=ctx.user.id,
            updated_at=datetime.now(UTC),
        )
        db.add(row)
        db.flush()
        action = "forecast.override.create"
    else:
        existing.required_headcount = payload.required_headcount
        existing.reason = payload.reason
        existing.updated_at = datetime.now(UTC)
        row = existing
        db.flush()
        action = "forecast.override.update"
    _audit(
        db,
        ctx=ctx,
        req=req,
        action=action,
        resource_type="forecast_override",
        resource_id=row.id,
        before=before,
        after=_override_snapshot(row),
    )
    db.refresh(row)
    return OverrideOut.model_validate(row)


@router.patch(
    "/forecast-overrides/{override_id}",
    operation_id="forecast_overrides_patch",
    summary="Update a forecast override",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "forecast_overrides.update"},
)
def patch_override(
    override_id: int,
    payload: OverridePatchIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("forecast_overrides.update")),
    db: OrmSession = Depends(get_db),
) -> OverrideOut:
    row = db.get(ForecastOverride, override_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Forecast override not found.")
    before = _override_snapshot(row)
    if payload.required_headcount is not None:
        row.required_headcount = payload.required_headcount
    if "reason" in payload.model_fields_set:
        row.reason = payload.reason
    row.updated_at = datetime.now(UTC)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="forecast.override.update",
        resource_type="forecast_override",
        resource_id=row.id,
        before=before,
        after=_override_snapshot(row),
    )
    db.refresh(row)
    return OverrideOut.model_validate(row)


@router.delete(
    "/forecast-overrides/{override_id}",
    operation_id="forecast_overrides_delete",
    summary="Delete a forecast override",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "forecast_overrides.delete"},
)
def delete_override(
    override_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("forecast_overrides.delete")),
    db: OrmSession = Depends(get_db),
) -> dict[str, bool]:
    row = db.get(ForecastOverride, override_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Forecast override not found.")
    before = _override_snapshot(row)
    db.delete(row)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="forecast.override.delete",
        resource_type="forecast_override",
        resource_id=override_id,
        before=before,
        after=None,
    )
    return {"ok": True}
