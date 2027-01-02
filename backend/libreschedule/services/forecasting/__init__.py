# SPDX-License-Identifier: Apache-2.0
"""Forecasting service (B15)."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.core.jobs import JobContext, enqueue_job, register_handler
from libreschedule.errors import ProblemError
from libreschedule.models import (
    DemandHistory,
    Forecast,
    ForecastEvaluation,
    ForecastMethod,
    ForecastOverride,
    ForecastRun,
    Job,
    Site,
    Team,
)
from libreschedule.models.setting import Setting
from libreschedule.services.forecast_engine import (
    BACKTEST_DAYS,
    ENGINE_VERSION,
    HistoryPoint,
    SeriesKey,
    forecast_series,
)
from libreschedule.services.forecasting.registry import default_model_id, resolve_model_id
from libreschedule.services.settings import default_for, validate_value

logger = logging.getLogger("libreschedule.forecasting")

KIND_FORECAST_RUN = "forecast.run"
HORIZON_MIN_WEEKS = 1
HORIZON_MAX_WEEKS = 12


def utcnow() -> datetime:
    return datetime.now(UTC)


def _bounds_from_weeks(*, start: date, weeks: int) -> tuple[date, date]:
    if weeks < HORIZON_MIN_WEEKS or weeks > HORIZON_MAX_WEEKS:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"horizon_weeks must be between {HORIZON_MIN_WEEKS} and {HORIZON_MAX_WEEKS}.",
        )
    end = start + timedelta(days=weeks * 7 - 1)
    return start, end


def _forecast_defaults(db: OrmSession) -> dict[str, Any]:
    row = db.get(Setting, "forecast.defaults")
    if row is None or not isinstance(row.value, dict):
        return default_for("forecast.defaults")
    try:
        return validate_value("forecast.defaults", row.value)
    except Exception:
        return default_for("forecast.defaults")


def _model_selection(db: OrmSession) -> dict[str, Any]:
    row = db.get(Setting, "forecast.model_selection")
    if row is None or not isinstance(row.value, dict):
        return default_for("forecast.model_selection")
    try:
        return validate_value("forecast.model_selection", row.value)
    except Exception:
        return default_for("forecast.model_selection")


def resolve_effective_model(
    db: OrmSession,
    *,
    model_id_override: str | None,
    site_id: int | None,
    team_id: int | None = None,
) -> tuple[str, str]:
    """Resolve model_id by precedence run override > team > site > global > defaults.

    Returns (canonical_model_id, selection_scope).
    """
    if model_id_override:
        return resolve_model_id(model_id_override), "run_override"

    sel = _model_selection(db)
    teams = sel.get("teams", {}) if isinstance(sel.get("teams"), dict) else {}
    sites = sel.get("sites", {}) if isinstance(sel.get("sites"), dict) else {}
    if team_id is not None:
        team_val = teams.get(str(team_id))
        if isinstance(team_val, str) and team_val:
            return resolve_model_id(team_val), f"team:{team_id}"
    if site_id is not None:
        site_val = sites.get(str(site_id))
        if isinstance(site_val, str) and site_val:
            return resolve_model_id(site_val), f"site:{site_id}"
    global_val = sel.get("global_model_id")
    if isinstance(global_val, str) and global_val:
        return resolve_model_id(global_val), "global"

    # Legacy fallback: forecast.defaults.method
    defaults = _forecast_defaults(db)
    method_val = str(defaults.get("method", "dow_trend"))
    try:
        return resolve_model_id(method_val), "global_legacy_default"
    except Exception:
        return default_model_id(), "global_default"


def resolve_horizon(
    db: OrmSession,
    *,
    horizon_start: date | None,
    horizon_weeks: int | None,
) -> tuple[date, date, int]:
    defaults = _forecast_defaults(db)
    weeks = int(horizon_weeks if horizon_weeks is not None else defaults.get("horizon_weeks", 4))
    if weeks < HORIZON_MIN_WEEKS or weeks > HORIZON_MAX_WEEKS:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"horizon_weeks must be between {HORIZON_MIN_WEEKS} and {HORIZON_MAX_WEEKS}.",
        )
    start = horizon_start or utcnow().date()
    hs, he = _bounds_from_weeks(start=start, weeks=weeks)
    return hs, he, weeks


def _resolve_site(db: OrmSession, site_id: int | None) -> Site | None:
    if site_id is None:
        return None
    site = db.get(Site, site_id)
    if site is None:
        raise ProblemError(status=404, code="not_found", detail="Site not found.")
    return site


def _scope_key(site_id: int | None) -> str:
    return "forecast:all" if site_id is None else f"forecast:site:{site_id}"


def create_forecast_run(
    db: OrmSession,
    *,
    site_id: int | None,
    horizon_start: date | None,
    horizon_weeks: int | None,
    method: str | None = None,
    model_id: str | None = None,
    created_by: int | None,
    idempotency_key: str | None,
) -> tuple[ForecastRun, Job]:
    _resolve_site(db, site_id)
    hs, he, weeks = resolve_horizon(db, horizon_start=horizon_start, horizon_weeks=horizon_weeks)
    # Prevent duplicate active run for same scope (AC-B15-5 / contract).
    scope = _scope_key(site_id)
    active = db.scalar(
        select(Job).where(
            Job.kind == KIND_FORECAST_RUN,
            Job.scope_key == scope,
            Job.status.in_(["queued", "running"]),
        )
    )
    if active is not None and not idempotency_key:
        # Return 409 with existing job info.
        raise ProblemError(
            status=409,
            code="conflict",
            detail="An active forecast run already exists for this scope.",
            errors=[
                {
                    "field": "scope",
                    "code": "active_run_exists",
                    "message": f"job_id={active.id}",
                }
            ],
        )
    # Resolve model: explicit model_id wins, then legacy method, then scoped config.
    override = model_id or method
    resolved_model_id, selection_scope = resolve_effective_model(
        db, model_id_override=override, site_id=site_id, team_id=None
    )
    # Backward compat: DB enum stores legacy method name.
    legacy_method = "dow_trend"
    if idempotency_key:
        existing_job = db.scalar(select(Job).where(Job.idempotency_key == idempotency_key))
        if existing_job is not None:
            payload = existing_job.payload or {}
            rid = payload.get("forecast_run_id") if isinstance(payload, dict) else None
            if isinstance(rid, int):
                existing_run = db.get(ForecastRun, rid)
                if existing_run is not None:
                    return existing_run, existing_job
    params = {
        "engine_version": ENGINE_VERSION,
        "horizon_weeks": weeks,
        "method": legacy_method,
        "model_id": resolved_model_id,
        "selection_scope": selection_scope,
        "backtest_days": BACKTEST_DAYS,
        "damp_phi": 0.9,
    }
    run = ForecastRun(
        site_id=site_id,
        horizon_start=hs,
        horizon_end=he,
        method=ForecastMethod(legacy_method),
        params=params,
        status="queued",
        created_by=created_by,
        created_at=utcnow(),
    )
    db.add(run)
    db.flush()
    job = enqueue_job(
        db,
        kind=KIND_FORECAST_RUN,
        payload={"forecast_run_id": run.id},
        scope_key=_scope_key(site_id),
        idempotency_key=idempotency_key,
        created_by=created_by,
    )
    # If enqueue returned an existing job due to race, map to its run.
    if idempotency_key and job.payload and job.payload.get("forecast_run_id") != run.id:
        existing_run = db.get(ForecastRun, int(job.payload["forecast_run_id"]))
        if existing_run is not None:
            # discard orphan run
            db.delete(run)
            db.flush()
            return existing_run, job
    run.params = {**params, "job_id": job.id}
    db.flush()
    return run, job


def _series_keys_for_scope(db: OrmSession, *, site_id: int | None) -> list[SeriesKey]:
    """Distinct demand-history series in scope (deterministic order)."""
    stmt = (
        select(DemandHistory.team_id, DemandHistory.job_role_id, DemandHistory.shift_block_id)
        .distinct()
        .order_by(DemandHistory.team_id, DemandHistory.job_role_id, DemandHistory.shift_block_id)
    )
    if site_id is not None:
        stmt = stmt.join(Team, Team.id == DemandHistory.team_id).where(Team.site_id == site_id)
    rows = db.execute(stmt).all()
    return [
        SeriesKey(team_id=int(r[0]), job_role_id=int(r[1]), shift_block_id=int(r[2]))
        for r in rows
    ]


def _load_history(
    db: OrmSession,
    *,
    key: SeriesKey,
    horizon_start: date,
) -> list[HistoryPoint]:
    # Need enough history for backtest window + baseline. Use up to 180 days before horizon.
    since = horizon_start - timedelta(days=180)
    until = horizon_start - timedelta(days=1)
    rows = db.execute(
        select(DemandHistory.date, DemandHistory.required_headcount)
        .where(
            DemandHistory.team_id == key.team_id,
            DemandHistory.job_role_id == key.job_role_id,
            DemandHistory.shift_block_id == key.shift_block_id,
            DemandHistory.date >= since,
            DemandHistory.date <= until,
        )
        .order_by(DemandHistory.date)
    ).all()
    return [HistoryPoint(day=r[0], value=int(r[1])) for r in rows]


def _compute_run_aggregates(db: OrmSession, *, run_id: int) -> dict[str, float | None]:
    row = db.execute(
        select(
            func.avg(ForecastEvaluation.abs_error),
            func.sum(ForecastEvaluation.abs_error),
            func.sum(ForecastEvaluation.actual),
            func.avg(ForecastEvaluation.predicted - ForecastEvaluation.actual),
            func.count(ForecastEvaluation.id),
        ).where(ForecastEvaluation.run_id == run_id)
    ).one()
    mae = float(row[0]) if row[0] is not None else None
    abs_sum = float(row[1]) if row[1] is not None else None
    actual_sum = float(row[2]) if row[2] is not None else None
    bias = float(row[3]) if row[3] is not None else None
    count = int(row[4] or 0)
    wmape = None
    if abs_sum is not None and actual_sum is not None and actual_sum > 0:
        wmape = abs_sum / actual_sum
    return {"mae": mae, "wmape": wmape, "bias": bias, "eval_count": count}


def _handle_forecast_run(ctx: JobContext, job: Job) -> dict[str, Any]:
    payload = job.payload or {}
    run_id = payload.get("forecast_run_id")
    if not isinstance(run_id, int):
        raise ValueError("forecast_run_id missing")
    run = ctx.db.get(ForecastRun, run_id)
    if run is None:
        raise ValueError(f"forecast_run {run_id} not found")

    run.status = "running"
    ctx.db.flush()

    keys = _series_keys_for_scope(ctx.db, site_id=run.site_id)
    total = max(1, len(keys))
    forecast_rows = 0
    eval_rows = 0
    methods_seen: set[str] = set()

    # Chunk by series for progress/cancel.
    for idx, key in enumerate(keys, start=1):
        ctx.check_cancel()
        history = _load_history(ctx.db, key=key, horizon_start=run.horizon_start)
        run_model_id = str((run.params or {}).get("model_id") or default_model_id())
        series = forecast_series(
            key=key,
            history=history,
            horizon_start=run.horizon_start,
            horizon_end=run.horizon_end,
            model_id=run_model_id,
        )
        methods_seen.add(series.method)
        for p in series.points:
            ctx.db.add(
                Forecast(
                    run_id=run.id,
                    team_id=key.team_id,
                    job_role_id=key.job_role_id,
                    shift_block_id=key.shift_block_id,
                    date=p.day,
                    required_headcount=p.required_headcount,
                    p10=p.p10,
                    p90=p.p90,
                    method=ForecastMethod(p.method),
                )
            )
            forecast_rows += 1
        for e in series.evaluations:
            ctx.db.add(
                ForecastEvaluation(
                    run_id=run.id,
                    team_id=key.team_id,
                    job_role_id=key.job_role_id,
                    shift_block_id=key.shift_block_id,
                    eval_date=e.day,
                    predicted=e.predicted,
                    actual=e.actual,
                    abs_error=e.abs_error,
                )
            )
            eval_rows += 1
        if idx % 25 == 0 or idx == total:
            ctx.db.flush()
        ctx.set_progress(
            int((idx / total) * 100),
            f"forecasted {idx}/{total} series",
        )

    # If no series at all, still complete deterministically.
    if not keys:
        ctx.set_progress(100, "no demand series in scope")

    aggs = _compute_run_aggregates(ctx.db, run_id=run.id)
    run.mae = aggs["mae"]
    run.wmape = aggs["wmape"]
    run.bias = aggs["bias"]
    run.status = "succeeded"
    run.finished_at = utcnow()
    # record actual methods seen
    run.params = {
        **(run.params or {}),
        "methods_seen": sorted(methods_seen),
        "series_count": len(keys),
        "forecast_rows": forecast_rows,
        "evaluation_rows": eval_rows,
        "engine_version": ENGINE_VERSION,
    }
    ctx.db.flush()
    return {
        "forecast_run_id": run.id,
        "status": "succeeded",
        "series_count": len(keys),
        "forecast_rows": forecast_rows,
        "evaluation_rows": eval_rows,
        "mae": aggs["mae"],
        "wmape": aggs["wmape"],
        "bias": aggs["bias"],
    }


def register_forecast_handlers() -> None:
    register_handler(KIND_FORECAST_RUN, _handle_forecast_run)


def reconcile_run_status(db: OrmSession, run: ForecastRun) -> ForecastRun:
    params = run.params or {}
    job_id = params.get("job_id") if isinstance(params, dict) else None
    if isinstance(job_id, int) and run.status in {"queued", "running"}:
        job = db.get(Job, job_id)
        if job is not None and job.status == "cancelled":
            run.status = "cancelled"
            run.finished_at = run.finished_at or utcnow()
            db.flush()
        elif job is not None and job.status == "succeeded" and run.status != "succeeded":
            # handler should have set it; but reconcile defensively
            run.status = "succeeded"
            db.flush()
        elif job is not None and job.status == "failed":
            run.status = "failed"
            run.finished_at = run.finished_at or utcnow()
            db.flush()
    return run


def get_run_or_404(db: OrmSession, run_id: int) -> ForecastRun:
    run = db.get(ForecastRun, run_id)
    if run is None:
        raise ProblemError(status=404, code="not_found", detail="Forecast run not found.")
    return reconcile_run_status(db, run)


def mark_run_cancelled(db: OrmSession, *, run_id: int) -> None:
    run = db.get(ForecastRun, run_id)
    if run is not None and run.status not in {"succeeded", "failed", "cancelled"}:
        run.status = "cancelled"
        run.finished_at = utcnow()
        db.flush()


def get_effective_forecast_rows(
    db: OrmSession,
    *,
    run_id: int | None,
    site_id: int | None,
    team_id: int | None,
    job_role_id: int | None,
    shift_block_id: int | None,
    date_from: date | None,
    date_to: date | None,
    page: int,
    page_size: int,
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(Forecast, ForecastOverride).outerjoin(
        ForecastOverride,
        and_(
            ForecastOverride.team_id == Forecast.team_id,
            ForecastOverride.job_role_id == Forecast.job_role_id,
            ForecastOverride.shift_block_id == Forecast.shift_block_id,
            ForecastOverride.date == Forecast.date,
        ),
    )
    if run_id is not None:
        stmt = stmt.where(Forecast.run_id == run_id)
    if site_id is not None:
        stmt = stmt.join(Team, Team.id == Forecast.team_id).where(Team.site_id == site_id)
    if team_id is not None:
        stmt = stmt.where(Forecast.team_id == team_id)
    if job_role_id is not None:
        stmt = stmt.where(Forecast.job_role_id == job_role_id)
    if shift_block_id is not None:
        stmt = stmt.where(Forecast.shift_block_id == shift_block_id)
    if date_from is not None:
        stmt = stmt.where(Forecast.date >= date_from)
    if date_to is not None:
        stmt = stmt.where(Forecast.date <= date_to)

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.execute(
        stmt.order_by(
            Forecast.date,
            Forecast.team_id,
            Forecast.job_role_id,
            Forecast.shift_block_id,
            Forecast.id,
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items: list[dict[str, Any]] = []
    for row in rows:
        f, ovr = row[0], row[1]
        effective = int(ovr.required_headcount) if ovr is not None else int(f.required_headcount)
        method = f.method.value if hasattr(f.method, "value") else str(f.method)
        items.append(
            {
                "id": f.id,
                "run_id": f.run_id,
                "team_id": f.team_id,
                "job_role_id": f.job_role_id,
                "shift_block_id": f.shift_block_id,
                "date": f.date,
                "required_headcount": int(f.required_headcount),
                "p10": float(f.p10),
                "p90": float(f.p90),
                "method": method,
                "is_fallback": method == "dow_median",
                "override_id": ovr.id if ovr is not None else None,
                "effective_required_headcount": effective,
                "is_override": ovr is not None,
                "override_reason": ovr.reason if ovr is not None else None,
            }
        )
    return items, total
