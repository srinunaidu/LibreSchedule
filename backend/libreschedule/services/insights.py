# SPDX-License-Identifier: Apache-2.0
"""Insights & alerts service (B24).

Computes forecast accuracy, demand variability, fairness and trend metrics from
existing forecast/demand/schedule/solver data, manages alert rules, and runs
the idempotent ``alerts.evaluate`` job.
"""

from __future__ import annotations

import logging
import math
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.core.audit import write_audit
from libreschedule.core.jobs import JobContext, is_registered_kind, register_handler
from libreschedule.errors import ProblemError
from libreschedule.models.auth import User
from libreschedule.models.demand import DemandHistory
from libreschedule.models.forecast import ForecastEvaluation
from libreschedule.models.insights import ALERT_KINDS, AlertRule
from libreschedule.models.job import Job
from libreschedule.models.notification import Notification
from libreschedule.models.org import ShiftTemplate, Site, Team
from libreschedule.models.schedule import (
    Schedule,
    ScheduleAssignment,
    ScheduleStatus,
    SolverRun,
)
from libreschedule.models.workforce import Employee
from libreschedule.services.notifications import notify

logger = logging.getLogger("libreschedule.insights")

ALERT_EVALUATE_KIND = "alerts.evaluate"
DEFAULT_RANGE_DAYS = 28
MAX_RANGE_DAYS = 366
ALLOWED_SCOPE_KEYS = frozenset({"site_id", "team_id"})


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _round(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(float(value), digits)


def resolve_date_range(
    date_from: date | None,
    date_to: date | None,
    *,
    default_days: int = DEFAULT_RANGE_DAYS,
) -> tuple[date, date]:
    today = _utcnow().date()
    end = date_to or today
    start = date_from or (end - timedelta(days=default_days - 1))
    if end < start:
        raise ProblemError(
            status=400,
            code="invalid_range",
            detail="date_from must be on or before date_to.",
            errors=[{"field": "date_to", "code": "invalid_range"}],
        )
    if (end - start).days > MAX_RANGE_DAYS:
        raise ProblemError(
            status=400,
            code="invalid_range",
            detail=f"Date range must be <= {MAX_RANGE_DAYS} days.",
            errors=[{"field": "date_to", "code": "range_too_large"}],
        )
    return start, end


def validate_scope(
    db: OrmSession, scope: dict[str, Any] | None
) -> dict[str, int]:
    raw = scope or {}
    if not isinstance(raw, dict):
        raise ProblemError(status=422, code="validation_error", detail="scope must be an object.")
    extra = set(raw) - ALLOWED_SCOPE_KEYS
    if extra:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="scope only supports site_id and team_id.",
            errors=[{"field": "scope", "code": "invalid_keys"}],
        )
    out: dict[str, int] = {}
    for key in ("site_id", "team_id"):
        val = raw.get(key)
        if val is None or val == "":
            continue
        try:
            ival = int(val)
        except (TypeError, ValueError) as exc:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail=f"scope.{key} must be an integer.",
                errors=[{"field": f"scope.{key}", "code": "invalid"}],
            ) from exc
        if ival <= 0:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail=f"scope.{key} must be positive.",
                errors=[{"field": f"scope.{key}", "code": "invalid"}],
            )
        out[key] = ival
    site_id = out.get("site_id")
    team_id = out.get("team_id")
    if site_id is not None and db.get(Site, site_id) is None:
        raise ProblemError(status=404, code="not_found", detail="Site not found.")
    if team_id is not None:
        team = db.get(Team, team_id)
        if team is None:
            raise ProblemError(status=404, code="not_found", detail="Team not found.")
        if site_id is not None and team.site_id != site_id:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Team does not belong to the selected site.",
                errors=[{"field": "scope.team_id", "code": "site_mismatch"}],
            )
    return out


def _validate_scope_ids(
    db: OrmSession, site_id: int | None, team_id: int | None
) -> tuple[int | None, int | None]:
    scope = validate_scope(
        db,
        {
            k: v
            for k, v in (("site_id", site_id), ("team_id", team_id))
            if v is not None
        },
    )
    return scope.get("site_id"), scope.get("team_id")


def _forecast_accuracy(
    db: OrmSession,
    *,
    start: date,
    end: date,
    site_id: int | None,
    team_id: int | None,
) -> dict[str, Any]:
    stmt = (
        select(
            ForecastEvaluation.eval_date,
            ForecastEvaluation.predicted,
            ForecastEvaluation.actual,
            ForecastEvaluation.abs_error,
            Team.site_id,
            Site.name,
        )
        .join(Team, Team.id == ForecastEvaluation.team_id)
        .join(Site, Site.id == Team.site_id)
        .where(ForecastEvaluation.eval_date >= start, ForecastEvaluation.eval_date <= end)
    )
    if site_id is not None:
        stmt = stmt.where(Team.site_id == site_id)
    if team_id is not None:
        stmt = stmt.where(ForecastEvaluation.team_id == team_id)
    rows = list(db.execute(stmt.order_by(ForecastEvaluation.eval_date.asc())).all())

    def summarize(items: list[Any]) -> dict[str, Any]:
        n = len(items)
        if n == 0:
            return {
                "evaluations": 0,
                "mae": None,
                "wmape": None,
                "bias": None,
                "actual_total": 0,
                "wmape_trend": None,
            }
        abs_sum = sum(float(r[3] or 0) for r in items)
        actual_sum = sum(int(r[2] or 0) for r in items)
        pred_sum = sum(float(r[1] or 0) for r in items)
        actual_total = sum(int(r[2] or 0) for r in items)
        wmape = (abs_sum / actual_sum * 100.0) if actual_sum > 0 else None
        daily: dict[date, list[Any]] = {}
        for r in items:
            daily.setdefault(r[0], []).append(r)
        dates = sorted(daily)
        trend: dict[str, Any] | None = None
        if len(dates) >= 2:
            mid = len(dates) // 2
            first_rows = [r for d in dates[:mid] for r in daily[d]]
            last_rows = [r for d in dates[mid:] for r in daily[d]]
            first_w = summarize_wmape(first_rows)
            last_w = summarize_wmape(last_rows)
            if first_w is not None and last_w is not None:
                delta = last_w - first_w
                trend = {
                    "first_wmape": _round(first_w),
                    "last_wmape": _round(last_w),
                    "change": _round(delta),
                    "direction": "up" if delta > 0.01 else "down" if delta < -0.01 else "flat",
                }
        return {
            "evaluations": n,
            "mae": _round(abs_sum / n),
            "wmape": _round(wmape),
            "bias": _round((pred_sum - actual_sum) / n),
            "actual_total": actual_total,
            "wmape_trend": trend,
        }

    def summarize_wmape(items: list[Any]) -> float | None:
        actual_sum = sum(int(r[2] or 0) for r in items)
        if actual_sum <= 0:
            return None
        return sum(float(r[3] or 0) for r in items) / actual_sum * 100.0

    overall = summarize(rows)
    by_site: list[dict[str, Any]] = []
    site_groups: dict[int, list[Any]] = {}
    site_names: dict[int, str] = {}
    for r in rows:
        sid = int(r[4])
        site_groups.setdefault(sid, []).append(r)
        site_names[sid] = str(r[5])
    for sid in sorted(site_groups):
        s = summarize(site_groups[sid])
        by_site.append(
            {
                "site_id": sid,
                "site_name": site_names[sid],
                "evaluations": s["evaluations"],
                "mae": s["mae"],
                "wmape": s["wmape"],
                "bias": s["bias"],
                "wmape_trend": s["wmape_trend"],
            }
        )
    overall["by_site"] = by_site
    return overall


def _series_stats(points: list[tuple[date, int]]) -> dict[str, Any]:
    ordered = sorted(points, key=lambda p: p[0])
    n = len(ordered)
    if n == 0:
        return {
            "points": 0,
            "mean": None,
            "stddev": None,
            "cv": None,
            "trend_slope": None,
            "trend_direction": "flat",
            "change_pct": None,
            "first_value": None,
            "last_value": None,
            "series": [],
        }
    values = [float(v) for _, v in ordered]
    mean = sum(values) / n
    variance = sum((v - mean) ** 2 for v in values) / n
    stddev = math.sqrt(variance)
    first_date = ordered[0][0]
    xs = [float((d - first_date).days) for d, _ in ordered]
    x_mean = sum(xs) / n
    denom = sum((x - x_mean) ** 2 for x in xs)
    slope = (
        sum((x - x_mean) * (y - mean) for x, y in zip(xs, values, strict=True)) / denom
        if denom > 0
        else 0.0
    )
    direction = "up" if slope > 0.01 else "down" if slope < -0.01 else "flat"
    first_val = ordered[0][1]
    last_val = ordered[-1][1]
    change_pct = ((last_val - first_val) / first_val * 100.0) if first_val > 0 else None
    return {
        "points": n,
        "mean": _round(mean),
        "stddev": _round(stddev),
        "cv": _round(stddev / mean) if mean > 0 else None,
        "trend_slope": _round(slope, 4),
        "trend_direction": direction,
        "change_pct": _round(change_pct),
        "first_value": first_val,
        "last_value": last_val,
        "series": [
            {"date": d.isoformat(), "required_headcount": int(v)} for d, v in ordered
        ],
    }


def _demand_variability(
    db: OrmSession,
    *,
    start: date,
    end: date,
    site_id: int | None,
    team_id: int | None,
) -> dict[str, Any]:
    stmt = (
        select(
            DemandHistory.date,
            Team.site_id,
            Site.name,
            func.sum(DemandHistory.required_headcount),
        )
        .join(Team, Team.id == DemandHistory.team_id)
        .join(Site, Site.id == Team.site_id)
        .where(DemandHistory.date >= start, DemandHistory.date <= end)
    )
    if site_id is not None:
        stmt = stmt.where(Team.site_id == site_id)
    if team_id is not None:
        stmt = stmt.where(DemandHistory.team_id == team_id)
    rows = list(
        db.execute(
            stmt.group_by(DemandHistory.date, Team.site_id, Site.name).order_by(
                DemandHistory.date.asc()
            )
        ).all()
    )
    total_by_date: dict[date, int] = {}
    by_site_date: dict[int, dict[date, int]] = {}
    site_names: dict[int, str] = {}
    for d, sid_raw, site_name, total in rows:
        sid = int(sid_raw)
        val = int(total or 0)
        total_by_date[d] = total_by_date.get(d, 0) + val
        by_site_date.setdefault(sid, {})[d] = by_site_date.setdefault(sid, {}).get(d, 0) + val
        site_names[sid] = str(site_name)
    overall = _series_stats(list(total_by_date.items()))
    by_site: list[dict[str, Any]] = []
    for sid in sorted(by_site_date):
        stats = _series_stats(list(by_site_date[sid].items()))
        by_site.append(
            {
                "site_id": sid,
                "site_name": site_names[sid],
                "mean": stats["mean"],
                "stddev": stats["stddev"],
                "cv": stats["cv"],
                "trend_slope": stats["trend_slope"],
                "trend_direction": stats["trend_direction"],
                "change_pct": stats["change_pct"],
                "points": stats["points"],
            }
        )
    overall["by_site"] = by_site
    return overall


def _is_evening_or_night(
    *, start_time: time, end_time: time, crosses_midnight: bool
) -> bool:
    if crosses_midnight:
        return True
    start_min = start_time.hour * 60 + start_time.minute
    end_min = end_time.hour * 60 + end_time.minute
    return start_min >= 16 * 60 or end_min <= 6 * 60


def _fairness_employee_metrics(
    db: OrmSession,
    *,
    start: date,
    end: date,
    site_id: int | None,
    team_id: int | None,
    employee_id: int | None = None,
    include_open: bool = False,
) -> list[dict[str, Any]]:
    stmt = (
        select(
            ScheduleAssignment.employee_id,
            ScheduleAssignment.date,
            ShiftTemplate.duration_minutes,
            ShiftTemplate.break_minutes,
            ShiftTemplate.start_time,
            ShiftTemplate.end_time,
            ShiftTemplate.crosses_midnight,
            Schedule.site_id,
            Site.name,
            Employee.team_id,
            Employee.contracted_hours_per_week,
        )
        .join(Schedule, Schedule.id == ScheduleAssignment.schedule_id)
        .join(ShiftTemplate, ShiftTemplate.id == ScheduleAssignment.shift_template_id)
        .join(Site, Site.id == Schedule.site_id)
        .outerjoin(Employee, Employee.id == ScheduleAssignment.employee_id)
        .where(
            Schedule.status == ScheduleStatus.PUBLISHED,
            ScheduleAssignment.date >= start,
            ScheduleAssignment.date <= end,
        )
    )
    if not include_open:
        stmt = stmt.where(ScheduleAssignment.employee_id.is_not(None))
    if site_id is not None:
        stmt = stmt.where(Schedule.site_id == site_id)
    if team_id is not None:
        stmt = stmt.where(Employee.team_id == team_id)
    if employee_id is not None:
        stmt = stmt.where(ScheduleAssignment.employee_id == employee_id)
    rows = list(db.execute(stmt).mappings().all())
    weeks = max(1.0, ((end - start).days + 1) / 7.0)
    per_emp: dict[int, dict[str, Any]] = {}
    for row in rows:
        emp_id = row["employee_id"]
        if emp_id is None:
            continue
        d = row["date"]
        duration = row["duration_minutes"]
        break_min = row["break_minutes"]
        start_time = row["start_time"]
        end_time = row["end_time"]
        crosses = row["crosses_midnight"]
        sched_site_id = row["site_id"]
        site_name = row["name"]
        emp_team_id = row["team_id"]
        contracted = row["contracted_hours_per_week"]
        key = int(emp_id)
        rec = per_emp.setdefault(
            key,
            {
                "employee_id": key,
                "site_id": int(sched_site_id),
                "site_name": str(site_name),
                "team_id": int(emp_team_id) if emp_team_id is not None else None,
                "hours": 0.0,
                "weekend_shifts": 0,
                "night_shifts": 0,
                "contracted_hours_per_week": float(contracted or 0.0),
                "overtime_hours": 0.0,
            },
        )
        rec["hours"] += max(0.0, float(duration or 0) - float(break_min or 0)) / 60.0
        if d.weekday() >= 5:
            rec["weekend_shifts"] += 1
        if _is_evening_or_night(
            start_time=start_time, end_time=end_time, crosses_midnight=bool(crosses)
        ):
            rec["night_shifts"] += 1
    for rec in per_emp.values():
        expected = float(rec["contracted_hours_per_week"]) * weeks
        rec["overtime_hours"] = max(0.0, float(rec["hours"]) - expected)
        rec["hours"] = round(float(rec["hours"]), 2)
        rec["overtime_hours"] = round(float(rec["overtime_hours"]), 2)
    return [per_emp[k] for k in sorted(per_emp)]


def _spread(values: list[float]) -> float | None:
    if not values:
        return None
    return round(max(values) - min(values), 2)


def _summarize_fairness(records: list[dict[str, Any]]) -> dict[str, Any]:
    if not records:
        return {
            "employees": 0,
            "hours_spread": None,
            "weekend_shift_spread": None,
            "night_shift_spread": None,
            "overtime_hours_spread": None,
            "average_hours": None,
            "average_weekend_shifts": None,
            "average_night_shifts": None,
            "average_overtime_hours": None,
        }
    n = len(records)
    return {
        "employees": n,
        "hours_spread": _spread([float(r["hours"]) for r in records]),
        "weekend_shift_spread": _spread([float(r["weekend_shifts"]) for r in records]),
        "night_shift_spread": _spread([float(r["night_shifts"]) for r in records]),
        "overtime_hours_spread": _spread([float(r["overtime_hours"]) for r in records]),
        "average_hours": _round(sum(float(r["hours"]) for r in records) / n),
        "average_weekend_shifts": _round(
            sum(float(r["weekend_shifts"]) for r in records) / n
        ),
        "average_night_shifts": _round(
            sum(float(r["night_shifts"]) for r in records) / n
        ),
        "average_overtime_hours": _round(
            sum(float(r["overtime_hours"]) for r in records) / n
        ),
    }


def _fairness(
    db: OrmSession,
    *,
    start: date,
    end: date,
    site_id: int | None,
    team_id: int | None,
) -> dict[str, Any]:
    records = _fairness_employee_metrics(
        db, start=start, end=end, site_id=site_id, team_id=team_id
    )
    result = _summarize_fairness(records)
    by_site: list[dict[str, Any]] = []
    groups: dict[int, list[dict[str, Any]]] = {}
    site_names: dict[int, str] = {}
    for rec in records:
        sid = int(rec["site_id"])
        groups.setdefault(sid, []).append(rec)
        site_names[sid] = str(rec["site_name"])
    for sid in sorted(groups):
        summary = _summarize_fairness(groups[sid])
        summary["site_id"] = sid
        summary["site_name"] = site_names[sid]
        by_site.append(summary)
    result["by_site"] = by_site

    stmt = select(SolverRun).where(
        SolverRun.status == "succeeded",
        SolverRun.week_start.is_not(None),
        SolverRun.week_start >= start,
        SolverRun.week_start <= end,
    )
    if site_id is not None:
        stmt = stmt.where(SolverRun.site_id == site_id)
    runs = list(db.scalars(stmt).all())
    metric_keys = ("weekends", "evenings_nights", "total_hours", "overtime")
    metric_values: dict[str, list[float]] = {k: [] for k in metric_keys}
    stability_values: list[float] = []
    for run in runs:
        stats = run.stats or {}
        spread = stats.get("fairness_spread")
        if isinstance(spread, dict):
            for k in metric_keys:
                v = spread.get(k)
                if isinstance(v, (int, float)):
                    metric_values[k].append(float(v))
        stab = stats.get("stability_pct")
        if isinstance(stab, (int, float)):
            stability_values.append(float(stab))
    result["solver"] = {
        "runs": len(runs),
        "fairness_spread": {
            k: _round(sum(vals) / len(vals)) if vals else None
            for k, vals in metric_values.items()
        },
        "stability_pct": (
            _round(sum(stability_values) / len(stability_values))
            if stability_values
            else None
        ),
    }
    return result


def insight_overview(
    db: OrmSession,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    site_id: int | None = None,
    team_id: int | None = None,
) -> dict[str, Any]:
    start, end = resolve_date_range(date_from, date_to)
    site_id, team_id = _validate_scope_ids(db, site_id, team_id)
    forecast = _forecast_accuracy(db, start=start, end=end, site_id=site_id, team_id=team_id)
    demand = _demand_variability(db, start=start, end=end, site_id=site_id, team_id=team_id)
    fairness = _fairness(db, start=start, end=end, site_id=site_id, team_id=team_id)
    trends: list[dict[str, Any]] = []
    if demand.get("points"):
        trends.append(
            {
                "metric": "demand_headcount",
                "direction": demand["trend_direction"],
                "trend_slope": demand["trend_slope"],
                "change_pct": demand["change_pct"],
                "first_value": demand["first_value"],
                "last_value": demand["last_value"],
            }
        )
    f_trend = forecast.get("wmape_trend")
    if isinstance(f_trend, dict):
        trends.append(
            {
                "metric": "forecast_wmape",
                "direction": f_trend.get("direction"),
                "change": f_trend.get("change"),
                "first_value": f_trend.get("first_wmape"),
                "last_value": f_trend.get("last_wmape"),
            }
        )
    return {
        "date_from": start.isoformat(),
        "date_to": end.isoformat(),
        "generated_at": _utcnow(),
        "scope": {"site_id": site_id, "team_id": team_id},
        "forecast_accuracy": forecast,
        "demand_variability": demand,
        "fairness": fairness,
        "trends": trends,
    }


def my_fairness(
    db: OrmSession,
    *,
    user: User,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    if user.employee_id is None:
        raise ProblemError(
            status=404,
            code="employee_not_linked",
            detail="No employee record is linked to this account.",
        )
    start, end = resolve_date_range(date_from, date_to)
    employee = db.get(Employee, user.employee_id)
    if employee is None or employee.archived_at is not None:
        raise ProblemError(
            status=404, code="not_found", detail="Linked employee record not found."
        )
    own_records = _fairness_employee_metrics(
        db,
        start=start,
        end=end,
        site_id=None,
        team_id=None,
        employee_id=int(employee.id),
    )
    if own_records:
        rec = own_records[0]
        own = {
            "hours": rec["hours"],
            "weekend_shifts": rec["weekend_shifts"],
            "night_shifts": rec["night_shifts"],
            "overtime_hours": rec["overtime_hours"],
        }
    else:
        own = {
            "hours": 0.0,
            "weekend_shifts": 0,
            "night_shifts": 0,
            "overtime_hours": 0.0,
        }
    team_records = (
        _fairness_employee_metrics(
            db, start=start, end=end, site_id=None, team_id=int(employee.team_id)
        )
        if employee.team_id is not None
        else []
    )
    site_records = _fairness_employee_metrics(
        db, start=start, end=end, site_id=int(employee.site_id), team_id=None
    )
    return {
        "employee_id": int(employee.id),
        "date_from": start.isoformat(),
        "date_to": end.isoformat(),
        "own": own,
        "team_average": _summarize_fairness(team_records) if team_records else None,
        "site_average": _summarize_fairness(site_records) if site_records else None,
        "peer_counts": {"team": len(team_records), "site": len(site_records)},
    }


def list_alert_rules(db: OrmSession) -> list[AlertRule]:
    return list(db.scalars(select(AlertRule).order_by(AlertRule.id.asc())).all())


def _rule_snapshot(rule: AlertRule) -> dict[str, Any]:
    return {
        "id": rule.id,
        "kind": rule.kind,
        "scope": rule.scope,
        "threshold": float(rule.threshold),
        "enabled": bool(rule.enabled),
    }


def _validate_threshold(kind: str, threshold: float) -> float:
    if threshold < 0:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="threshold must be >= 0.",
            errors=[{"field": "threshold", "code": "invalid"}],
        )
    if kind == "coverage_below" and threshold > 100:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="coverage_below threshold must be between 0 and 100.",
            errors=[{"field": "threshold", "code": "invalid"}],
        )
    if kind not in ALERT_KINDS:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Unsupported alert rule kind.",
            errors=[{"field": "kind", "code": "invalid"}],
        )
    return round(float(threshold), 4)


def create_alert_rule(
    db: OrmSession,
    *,
    kind: str,
    scope: dict[str, Any] | None,
    threshold: float,
    enabled: bool,
    actor_user_id: int | None,
) -> AlertRule:
    if kind not in ALERT_KINDS:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Unsupported alert rule kind.",
            errors=[{"field": "kind", "code": "invalid"}],
        )
    clean_scope = validate_scope(db, scope)
    clean_threshold = _validate_threshold(kind, threshold)
    existing = db.scalar(
        select(AlertRule).where(AlertRule.kind == kind, AlertRule.scope == clean_scope)
    )
    if existing is not None:
        raise ProblemError(
            status=409,
            code="alert_rule_exists",
            detail="An alert rule for this kind and scope already exists.",
        )
    rule = AlertRule(
        kind=kind,
        scope=clean_scope,
        threshold=clean_threshold,
        enabled=enabled,
        updated_by=actor_user_id,
        updated_at=_utcnow(),
    )
    db.add(rule)
    db.flush()
    return rule


def update_alert_rule(
    db: OrmSession,
    *,
    rule: AlertRule,
    changes: dict[str, Any],
    actor_user_id: int | None,
) -> AlertRule:
    new_kind = changes.get("kind", rule.kind)
    if new_kind not in ALERT_KINDS:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Unsupported alert rule kind.",
            errors=[{"field": "kind", "code": "invalid"}],
        )
    new_scope = (
        validate_scope(db, changes["scope"]) if "scope" in changes else dict(rule.scope)
    )
    new_threshold = (
        _validate_threshold(new_kind, float(changes["threshold"]))
        if "threshold" in changes
        else _validate_threshold(new_kind, float(rule.threshold))
    )
    new_enabled = bool(changes.get("enabled", rule.enabled))
    duplicate = db.scalar(
        select(AlertRule).where(
            AlertRule.kind == new_kind,
            AlertRule.scope == new_scope,
            AlertRule.id != rule.id,
        )
    )
    if duplicate is not None:
        raise ProblemError(
            status=409,
            code="alert_rule_exists",
            detail="An alert rule for this kind and scope already exists.",
        )
    rule.kind = new_kind
    rule.scope = new_scope
    rule.threshold = new_threshold
    rule.enabled = new_enabled
    rule.updated_by = actor_user_id
    rule.updated_at = _utcnow()
    db.flush()
    return rule


def delete_alert_rule(db: OrmSession, *, rule: AlertRule) -> None:
    db.delete(rule)
    db.flush()


def alert_rules_audit_snapshot(rule: AlertRule) -> dict[str, Any]:
    return _rule_snapshot(rule)


def _parse_optional_date(value: Any, field: str) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"{field} must be YYYY-MM-DD.",
            errors=[{"field": field, "code": "invalid_date"}],
        ) from exc


def _scope_site_id(db: OrmSession, scope: dict[str, Any]) -> int | None:
    site_id = scope.get("site_id")
    if isinstance(site_id, int):
        return site_id
    team_id = scope.get("team_id")
    if isinstance(team_id, int):
        team = db.get(Team, team_id)
        return int(team.site_id) if team is not None else None
    return None


def _rule_metric_value(
    db: OrmSession,
    *,
    rule: AlertRule,
    start: date,
    end: date,
) -> tuple[float | None, dict[str, Any]]:
    scope = rule.scope or {}
    site_id = scope.get("site_id")
    team_id = scope.get("team_id")
    site_id = int(site_id) if isinstance(site_id, int) else None
    team_id = int(team_id) if isinstance(team_id, int) else None
    if rule.kind == "forecast_wmape_above":
        data = _forecast_accuracy(db, start=start, end=end, site_id=site_id, team_id=team_id)
        value = data.get("wmape")
        return (float(value) if isinstance(value, (int, float)) else None), data
    if rule.kind in {"open_shifts_above", "coverage_below"}:
        open_site = site_id if site_id is not None else _scope_site_id(db, scope)
        rows = _published_assignment_rows(
            db,
            start=start,
            end=end,
            site_id=open_site,
            team_id=team_id,
            include_open=True,
        )
        total = len(rows)
        open_count = sum(1 for r in rows if r["employee_id"] is None)
        if team_id is not None:
            # open shifts cannot be attributed to a team; exclude them from team scope counts.
            team_rows = [r for r in rows if r["team_id"] == team_id]
            total = len(team_rows)
            open_count = 0
        if rule.kind == "open_shifts_above":
            return float(open_count), {"open_shifts": open_count, "assignments": total}
        if total == 0:
            return None, {"coverage_pct": None, "assignments": total}
        filled = total - open_count
        pct = round(filled / total * 100.0, 2)
        return float(pct), {
            "coverage_pct": pct,
            "assigned_shifts": filled,
            "assignments": total,
        }
    if rule.kind == "overtime_above":
        records = _fairness_employee_metrics(
            db, start=start, end=end, site_id=site_id, team_id=team_id
        )
        overtime = round(sum(float(r["overtime_hours"]) for r in records), 2)
        return overtime, {"overtime_hours": overtime, "employees": len(records)}
    if rule.kind == "fairness_spread_above":
        fairness = _fairness(db, start=start, end=end, site_id=site_id, team_id=team_id)
        candidates = [
            fairness.get("hours_spread"),
            fairness.get("weekend_shift_spread"),
            fairness.get("night_shift_spread"),
            fairness.get("overtime_hours_spread"),
        ]
        numeric = [float(v) for v in candidates if isinstance(v, (int, float))]
        if not numeric:
            return None, {"spreads": {}, "employees": fairness.get("employees", 0)}
        value = max(numeric)
        return value, {
            "hours_spread": fairness.get("hours_spread"),
            "weekend_shift_spread": fairness.get("weekend_shift_spread"),
            "night_shift_spread": fairness.get("night_shift_spread"),
            "overtime_hours_spread": fairness.get("overtime_hours_spread"),
            "employees": fairness.get("employees", 0),
        }
    return None, {}


def _published_assignment_rows(
    db: OrmSession,
    *,
    start: date,
    end: date,
    site_id: int | None,
    team_id: int | None,
    include_open: bool,
) -> list[dict[str, Any]]:
    stmt = (
        select(
            ScheduleAssignment.employee_id,
            ScheduleAssignment.date,
            Schedule.site_id,
            Employee.team_id,
        )
        .join(Schedule, Schedule.id == ScheduleAssignment.schedule_id)
        .outerjoin(Employee, Employee.id == ScheduleAssignment.employee_id)
        .where(
            Schedule.status == ScheduleStatus.PUBLISHED,
            ScheduleAssignment.date >= start,
            ScheduleAssignment.date <= end,
        )
    )
    if not include_open:
        stmt = stmt.where(ScheduleAssignment.employee_id.is_not(None))
    if site_id is not None:
        stmt = stmt.where(Schedule.site_id == site_id)
    if team_id is not None:
        stmt = stmt.where(Employee.team_id == team_id)
    rows = list(db.execute(stmt).all())
    return [
        {
            "employee_id": r[0],
            "date": r[1],
            "site_id": r[2],
            "team_id": r[3],
        }
        for r in rows
    ]


def _rule_condition(kind: str, value: float, threshold: float) -> bool:
    if kind == "coverage_below":
        return value < threshold
    return value > threshold


def evaluate_alerts(
    db: OrmSession,
    *,
    payload: dict[str, Any] | None = None,
    actor_user_id: int | None = None,
    job_id: int | None = None,
) -> dict[str, Any]:
    payload = payload or {}
    date_from = _parse_optional_date(payload.get("date_from"), "date_from")
    date_to = _parse_optional_date(payload.get("date_to"), "date_to")
    if date_from is None and date_to is None:
        today = _utcnow().date()
        start = today - timedelta(days=7)
        end = today + timedelta(days=28)
    else:
        start, end = resolve_date_range(
            date_from, date_to, default_days=35
        )
    window_key = str(payload.get("window_key") or f"{start.isoformat()}:{end.isoformat()}")
    rules = list(
        db.scalars(
            select(AlertRule)
            .where(AlertRule.enabled.is_(True))
            .order_by(AlertRule.id.asc())
        ).all()
    )
    recipients = list(
        db.scalars(
            select(User).where(
                User.active.is_(True), User.role_code.in_(["admin", "analyst"])
            ).order_by(User.id.asc())
        ).all()
    )
    evaluated: list[dict[str, Any]] = []
    triggered: list[dict[str, Any]] = []
    notifications_created = 0
    for rule in rules:
        value, details = _rule_metric_value(db, rule=rule, start=start, end=end)
        evaluated.append(
            {"rule_id": rule.id, "kind": rule.kind, "scope": rule.scope, "value": value}
        )
        if value is None:
            continue
        threshold = float(rule.threshold)
        if not _rule_condition(rule.kind, value, threshold):
            continue
        rounded_value = round(float(value), 4)
        dedupe_key = f"alert:{rule.id}:{window_key}:{rounded_value}"
        created_for_rule = 0
        for user in recipients:
            existing_rows = list(
                db.scalars(
                    select(Notification).where(
                        Notification.user_id == user.id,
                        Notification.kind == "alert",
                    )
                ).all()
            )
            if any(
                isinstance(n.payload, dict) and n.payload.get("dedupe_key") == dedupe_key
                for n in existing_rows
            ):
                continue
            notify(
                db,
                user_id=int(user.id),
                kind="alert",
                title=f"Alert: {rule.kind}",
                body=(
                    f"{rule.kind} is {rounded_value} (threshold {threshold:g}) "
                    f"for {window_key}."
                ),
                link="/insights",
                payload={
                    "kind": "alert",
                    "rule_id": rule.id,
                    "alert_kind": rule.kind,
                    "scope": rule.scope,
                    "value": rounded_value,
                    "threshold": threshold,
                    "window_key": window_key,
                    "date_from": start.isoformat(),
                    "date_to": end.isoformat(),
                    "dedupe_key": dedupe_key,
                    "details": details,
                },
                send_email=False,
            )
            notifications_created += 1
            created_for_rule += 1
        if created_for_rule > 0:
            triggered.append(
                {
                    "rule_id": rule.id,
                    "kind": rule.kind,
                    "scope": rule.scope,
                    "value": rounded_value,
                    "threshold": threshold,
                    "notifications": created_for_rule,
                    "dedupe_key": dedupe_key,
                }
            )
    write_audit(
        db,
        action="alerts.evaluate",
        resource_type="alert_rule",
        resource_id=None,
        before=None,
        after={
            "window_key": window_key,
            "date_from": start.isoformat(),
            "date_to": end.isoformat(),
            "rules_evaluated": len(rules),
            "triggered": triggered,
            "notifications_created": notifications_created,
        },
        actor_user_id=actor_user_id,
        actor_role="system",
        request_id=f"job:{job_id}" if job_id is not None else None,
    )
    db.flush()
    return {
        "ok": True,
        "window_key": window_key,
        "date_from": start.isoformat(),
        "date_to": end.isoformat(),
        "rules_evaluated": len(rules),
        "triggered": triggered,
        "notifications_created": notifications_created,
        "evaluated": evaluated,
    }


def run_alerts_evaluate(ctx: JobContext, job: Job) -> dict[str, Any]:
    result = evaluate_alerts(
        ctx.db,
        payload=job.payload if isinstance(job.payload, dict) else {},
        actor_user_id=job.created_by,
        job_id=job.id,
    )
    ctx.set_progress(100, "alerts evaluated")
    return result


def register_insight_handlers() -> None:
    if not is_registered_kind(ALERT_EVALUATE_KIND):
        register_handler(ALERT_EVALUATE_KIND, run_alerts_evaluate)
