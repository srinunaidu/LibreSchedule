# SPDX-License-Identifier: Apache-2.0
"""Read-only operational reports (B20). Published schedules only."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.errors import ProblemError
from libreschedule.models.demand import DemandHistory
from libreschedule.models.org import ShiftTemplate, Site, Team
from libreschedule.models.schedule import Schedule, ScheduleAssignment, ScheduleStatus
from libreschedule.models.setting import Setting
from libreschedule.models.time_off import (
    PartialDay,
    TimeOffDay,
    TimeOffRequest,
    TimeOffStatus,
    TimeOffType,
)
from libreschedule.models.workforce import Employee
from libreschedule.services.settings import SCHEMAS, default_for

MAX_RANGE_DAYS = 366
SCHEDULED_VS_ACTUAL_DEFINITION = (
    "Actual derived from approved time-off only; attendance import post-MVP."
)


@dataclass(frozen=True)
class ReportFilters:
    site_id: int
    team_id: int | None
    date_from: date
    date_to: date
    page: int
    page_size: int


def validate_filters(
    *,
    site_id: int | None,
    team_id: int | None,
    date_from: date | None,
    date_to: date | None,
    page: int,
    page_size: int,
) -> ReportFilters:
    errors: list[dict[str, str]] = []
    if site_id is None or site_id <= 0:
        errors.append({"field": "site_id", "code": "required", "message": "site_id is required"})
    if date_from is None:
        errors.append(
            {"field": "date_from", "code": "required", "message": "date_from is required"}
        )
    if date_to is None:
        errors.append({"field": "date_to", "code": "required", "message": "date_to is required"})
    if date_from and date_to and date_from > date_to:
        errors.append(
            {
                "field": "date_to",
                "code": "invalid_range",
                "message": "date_from must be <= date_to",
            }
        )
    if date_from and date_to and (date_to - date_from).days > MAX_RANGE_DAYS:
        errors.append(
            {
                "field": "date_to",
                "code": "range_too_large",
                "message": f"date range must be <= {MAX_RANGE_DAYS} days",
            }
        )
    if page < 1:
        errors.append({"field": "page", "code": "invalid", "message": "page must be >= 1"})
    if page_size < 1 or page_size > 100:
        errors.append(
            {"field": "page_size", "code": "invalid", "message": "page_size must be 1..100"}
        )
    if errors:
        raise ProblemError(
            status=400,
            code="invalid_report_filter",
            detail="Invalid report filters.",
            errors=errors,
        )
    assert site_id is not None and date_from is not None and date_to is not None
    return ReportFilters(
        site_id=site_id,
        team_id=team_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )


def _ensure_site(db: OrmSession, site_id: int) -> Site:
    site = db.get(Site, site_id)
    if site is None:
        raise ProblemError(status=404, code="not_found", detail="Site not found.")
    return site


def _ensure_team_in_site(db: OrmSession, *, site_id: int, team_id: int) -> Team:
    team = db.get(Team, team_id)
    if team is None or team.site_id != site_id:
        raise ProblemError(
            status=400,
            code="invalid_report_filter",
            detail="Invalid report filters.",
            errors=[
                {"field": "team_id", "code": "invalid", "message": "team_id not found for site"}
            ],
        )
    return team


def _get_setting(db: OrmSession, key: str) -> dict[str, Any]:
    row = db.get(Setting, key)
    if row is None:
        return default_for(key)
    # stored values are already validated; fall back to defaults for safety
    schema = SCHEMAS.get(key)
    if schema is None:
        return default_for(key)
    try:
        return schema.model_validate(row.value).model_dump(mode="json")
    except Exception:
        return default_for(key)


def _date_range(date_from: date, date_to: date) -> list[date]:
    days = (date_to - date_from).days
    return [date_from + timedelta(days=i) for i in range(days + 1)]


def _published_assignment_base(db: OrmSession, *, f: ReportFilters) -> Any:
    # published schedules only, assignments in date range, site scoped
    q = (
        select(ScheduleAssignment, Schedule, ShiftTemplate, Employee)
        .join(Schedule, Schedule.id == ScheduleAssignment.schedule_id)
        .join(ShiftTemplate, ShiftTemplate.id == ScheduleAssignment.shift_template_id)
        .join(Employee, Employee.id == ScheduleAssignment.employee_id, isouter=True)
        .where(Schedule.site_id == f.site_id)
        .where(Schedule.status == ScheduleStatus.PUBLISHED)
        .where(ScheduleAssignment.date >= f.date_from)
        .where(ScheduleAssignment.date <= f.date_to)
    )
    if f.team_id is not None:
        # include assignments for employees in team; open shifts (employee_id null) are excluded
        # when team filter is specified because demand/team attribution is team-scoped.
        q = q.where(Employee.team_id == f.team_id)
    return q


def _demand_by_day(db: OrmSession, *, f: ReportFilters) -> dict[date, int] | None:
    # Required counts use demand_history (B14). If there are no demand rows for the scope
    # in the period, return None so callers emit required_headcount=null/not_available.
    team_ids_q = select(Team.id).where(Team.site_id == f.site_id)
    if f.team_id is not None:
        team_ids_q = team_ids_q.where(Team.id == f.team_id)
    team_ids = list(db.scalars(team_ids_q))
    if not team_ids:
        return None
    rows = db.execute(
        select(DemandHistory.date, func.sum(DemandHistory.required_headcount))
        .where(DemandHistory.team_id.in_(team_ids))
        .where(DemandHistory.date >= f.date_from)
        .where(DemandHistory.date <= f.date_to)
        .group_by(DemandHistory.date)
    ).all()
    if not rows:
        return None
    return {d: int(total or 0) for d, total in rows}


def _paginate(items: list[dict[str, Any]], *, page: int, page_size: int) -> list[dict[str, Any]]:
    start = (page - 1) * page_size
    return items[start : start + page_size]


def report_coverage(db: OrmSession, *, f: ReportFilters) -> dict[str, Any]:
    _ensure_site(db, f.site_id)
    if f.team_id is not None:
        _ensure_team_in_site(db, site_id=f.site_id, team_id=f.team_id)

    demand = _demand_by_day(db, f=f)
    # assignments per day
    q = _published_assignment_base(db, f=f)
    rows = db.execute(q).all()
    by_day: dict[date, dict[str, int]] = {}
    for row in rows:
        a, _s, _tpl, _emp = cast(tuple[ScheduleAssignment, Any, Any, Employee | None], row)
        d = a.date
        slot = by_day.setdefault(d, {"assigned": 0, "open": 0})
        if a.employee_id is None:
            slot["open"] += 1
        else:
            slot["assigned"] += 1

    items: list[dict[str, Any]] = []
    total_required = 0
    total_assigned = 0
    total_open = 0
    has_demand = demand is not None
    for day in _date_range(f.date_from, f.date_to):
        slot = by_day.get(day, {"assigned": 0, "open": 0})
        assigned = slot["assigned"]
        open_count = slot["open"]
        required = demand.get(day) if demand is not None else None
        if required is None:
            coverage_pct: float | str = "not_available"
        else:
            if required == 0 and assigned == 0:
                coverage_pct = 0.0
            elif required == 0:
                # required is 0 but assigned>0: no 100% cap
                coverage_pct = float(assigned) * 100.0
            else:
                coverage_pct = round((assigned / required) * 100.0, 2)
            total_required += required
        total_assigned += assigned
        total_open += open_count
        items.append(
            {
                "date": day.isoformat(),
                "required_headcount": required,
                "assigned_headcount": assigned,
                "open_shift_count": open_count,
                "coverage_pct": coverage_pct,
            }
        )

    if not has_demand:
        agg_coverage: float | str = "not_available"
        agg_required = None
    else:
        # Demand exists (possibly partial by day). Aggregate known demand days only.
        known_required_days = [
            d for d in _date_range(f.date_from, f.date_to) if d in (demand or {})
        ]
        if not known_required_days:
            agg_coverage = "not_available"
            agg_required = None
        else:
            agg_required = total_required
            known_assigned = sum(
                by_day.get(d, {"assigned": 0})["assigned"] for d in known_required_days
            )
            if agg_required == 0 and known_assigned == 0:
                agg_coverage = 0.0
            elif agg_required == 0:
                agg_coverage = round(float(known_assigned) * 100.0, 2)
            else:
                agg_coverage = round((known_assigned / agg_required) * 100.0, 2)

    summary = {
        "required_headcount": agg_required,
        "assigned_headcount": total_assigned,
        "open_shift_count": total_open,
        "coverage_pct": agg_coverage,
        "definition": {
            "coverage_pct": (
                "assigned/required*100; 0 when required=0 and assigned=0; "
                "not_available when no demand target"
            ),
            "scope": "published schedules only",
        },
    }
    total = len(items)
    return {
        "items": _paginate(items, page=f.page, page_size=f.page_size),
        "total": total,
        "page": f.page,
        "page_size": f.page_size,
        "summary": summary,
    }


def report_fill_rate(db: OrmSession, *, f: ReportFilters) -> dict[str, Any]:
    _ensure_site(db, f.site_id)
    if f.team_id is not None:
        _ensure_team_in_site(db, site_id=f.site_id, team_id=f.team_id)

    q = _published_assignment_base(db, f=f)
    rows = db.execute(q).all()
    by_day: dict[date, dict[str, int]] = {}
    for row in rows:
        a, _s, _tpl, _emp = cast(tuple[ScheduleAssignment, Any, Any, Employee | None], row)
        d = a.date
        slot = by_day.setdefault(d, {"filled": 0, "open": 0})
        if a.employee_id is None:
            slot["open"] += 1
        else:
            slot["filled"] += 1

    items: list[dict[str, Any]] = []
    total_filled = 0
    total_open = 0
    for day in _date_range(f.date_from, f.date_to):
        slot = by_day.get(day, {"filled": 0, "open": 0})
        filled = slot["filled"]
        open_count = slot["open"]
        total = filled + open_count
        if total == 0:
            fill_rate_pct: float | str = "not_available"
        else:
            fill_rate_pct = round((filled / total) * 100.0, 2)
        total_filled += filled
        total_open += open_count
        items.append(
            {
                "date": day.isoformat(),
                "filled_shifts": filled,
                "total_shifts": total,
                "open_shift_count": open_count,
                "fill_rate_pct": fill_rate_pct,
            }
        )

    agg_total = total_filled + total_open
    agg_pct: float | str = (
        round((total_filled / agg_total) * 100.0, 2) if agg_total > 0 else "not_available"
    )
    summary = {
        "filled_shifts": total_filled,
        "total_shifts": agg_total,
        "open_shift_count": total_open,
        "fill_rate_pct": agg_pct,
        "definition": {
            "fill_rate_pct": "filled_shifts / total_shifts * 100; not_available when no shifts",
            "scope": "published schedules only",
        },
    }
    return {
        "items": _paginate(items, page=f.page, page_size=f.page_size),
        "total": len(items),
        "page": f.page,
        "page_size": f.page_size,
        "summary": summary,
    }


def report_absences(db: OrmSession, *, f: ReportFilters) -> dict[str, Any]:
    _ensure_site(db, f.site_id)
    if f.team_id is not None:
        _ensure_team_in_site(db, site_id=f.site_id, team_id=f.team_id)

    q = (
        select(TimeOffDay, TimeOffRequest, TimeOffType, Employee, Team)
        .join(TimeOffRequest, TimeOffRequest.id == TimeOffDay.request_id)
        .join(TimeOffType, TimeOffType.id == TimeOffRequest.type_id)
        .join(Employee, Employee.id == TimeOffDay.employee_id)
        .join(Team, Team.id == Employee.team_id, isouter=True)
        .where(TimeOffDay.status == TimeOffStatus.APPROVED)
        .where(TimeOffDay.date >= f.date_from)
        .where(TimeOffDay.date <= f.date_to)
        .where(Employee.site_id == f.site_id)
    )
    if f.team_id is not None:
        q = q.where(Employee.team_id == f.team_id)
    q = q.order_by(
        TimeOffDay.date.asc(),
        Employee.last_name.asc(),
        Employee.first_name.asc(),
        TimeOffDay.request_id.asc(),
    )

    rows = db.execute(q).all()
    items: list[dict[str, Any]] = []
    total_absence_days = 0.0
    employees: set[int] = set()
    for day_row, req, to_type, emp, team in rows:
        partial = (
            req.partial_day.value if hasattr(req.partial_day, "value") else str(req.partial_day)
        )
        is_full = partial == PartialDay.FULL.value
        absence_value = 1.0 if is_full else 0.5
        total_absence_days += absence_value
        employees.add(emp.id)
        items.append(
            {
                "date": day_row.date.isoformat(),
                "employee_id": emp.id,
                "employee_name": f"{emp.last_name}, {emp.first_name}",
                "team_id": emp.team_id,
                "team_name": team.name if team else None,
                "time_off_type": to_type.name,
                "time_off_type_code": to_type.code,
                "partial_day": partial,
                "is_full_day": is_full,
                "absence_value": absence_value,
                "request_id": req.id,
            }
        )

    summary = {
        "absence_count": len(items),
        "absence_days_total": round(total_absence_days, 2),
        "unique_employees": len(employees),
        "definition": {
            "source": "approved time_off_days/time_off_requests only",
            "scope": "published schedules not required; absence source is approved time off",
        },
    }
    return {
        "items": _paginate(items, page=f.page, page_size=f.page_size),
        "total": len(items),
        "page": f.page,
        "page_size": f.page_size,
        "summary": summary,
    }


def _week_key(d: date) -> tuple[int, int]:
    iso = d.isocalendar()
    return (iso.year, iso.week)


def _scheduled_hours_for_assignment(tpl: ShiftTemplate) -> float:
    # duration_minutes is net (span minus break) per B05 contract validation.
    minutes = max(0, int(tpl.duration_minutes))
    return round(minutes / 60.0, 4)


def report_hours(db: OrmSession, *, f: ReportFilters) -> dict[str, Any]:
    _ensure_site(db, f.site_id)
    if f.team_id is not None:
        _ensure_team_in_site(db, site_id=f.site_id, team_id=f.team_id)

    overtime_rules = _get_setting(db, "overtime.rules")
    constraints = _get_setting(db, "schedule.constraints")
    overtime_rule = constraints.get("overtime_rule", "weekly_over_contracted")
    weekly_threshold_mode = overtime_rules.get("weekly_hours_threshold", "contracted")
    fixed_hours = overtime_rules.get("fixed_hours")

    q = _published_assignment_base(db, f=f).where(ScheduleAssignment.employee_id.is_not(None))
    rows = db.execute(q).all()

    # accumulate per employee per week/day
    by_emp: dict[int, dict[str, Any]] = {}
    for row in rows:
        a, _s, tpl, emp = cast(tuple[ScheduleAssignment, Any, ShiftTemplate, Employee | None], row)
        if emp is None:
            continue
        slot = by_emp.setdefault(
            emp.id,
            {
                "employee_id": emp.id,
                "employee_name": f"{emp.last_name}, {emp.first_name}",
                "team_id": emp.team_id,
                "team_name": None,
                "contracted_hours_per_week": float(emp.contracted_hours_per_week),
                "scheduled_hours": 0.0,
                "weekly_hours": {},
                "daily_hours": {},
            },
        )
        hrs = _scheduled_hours_for_assignment(tpl)
        slot["scheduled_hours"] += hrs
        wk = _week_key(a.date)
        slot["weekly_hours"][wk] = slot["weekly_hours"].get(wk, 0.0) + hrs
        dk = a.date.isoformat()
        slot["daily_hours"][dk] = slot["daily_hours"].get(dk, 0.0) + hrs

    # resolve team names
    team_ids = {v["team_id"] for v in by_emp.values() if v["team_id"] is not None}
    team_names: dict[int, str] = {}
    if team_ids:
        for t in db.scalars(select(Team).where(Team.id.in_(team_ids))):
            team_names[t.id] = t.name

    items: list[dict[str, Any]] = []
    total_scheduled = 0.0
    total_overtime = 0.0
    by_team: dict[str, dict[str, Any]] = {}

    def weekly_threshold_for(emp_slot: dict[str, Any]) -> float | None:
        if weekly_threshold_mode == "fixed":
            return float(fixed_hours) if fixed_hours is not None else None
        return float(emp_slot["contracted_hours_per_week"])

    daily_threshold = float(overtime_rules.get("daily_hours") or 8.0)

    for emp_id in sorted(by_emp.keys()):
        slot = by_emp[emp_id]
        overtime = 0.0
        if overtime_rule == "weekly_over_contracted":
            th = weekly_threshold_for(slot)
            if th is not None:
                for _wk, wk_hours in slot["weekly_hours"].items():
                    if wk_hours > th:
                        overtime += wk_hours - th
        elif overtime_rule == "daily_over_8":
            for _dk, d_hours in slot["daily_hours"].items():
                if d_hours > daily_threshold:
                    overtime += d_hours - daily_threshold
        else:
            # "seventh_day" and "none" (or unknown) -> 0 in MVP
            overtime = 0.0
        overtime = round(overtime, 2)
        scheduled = round(slot["scheduled_hours"], 2)
        total_scheduled += scheduled
        total_overtime += overtime
        team_name = team_names.get(slot["team_id"]) if slot["team_id"] is not None else None
        team_key = str(slot["team_id"]) if slot["team_id"] is not None else "_none"
        team_agg = by_team.setdefault(
            team_key,
            {
                "team_id": slot["team_id"],
                "team_name": team_name,
                "scheduled_hours": 0.0,
                "overtime_hours": 0.0,
                "employee_count": 0,
            },
        )
        team_agg["scheduled_hours"] = round(team_agg["scheduled_hours"] + scheduled, 2)
        team_agg["overtime_hours"] = round(team_agg["overtime_hours"] + overtime, 2)
        team_agg["employee_count"] += 1
        items.append(
            {
                "employee_id": slot["employee_id"],
                "employee_name": slot["employee_name"],
                "team_id": slot["team_id"],
                "team_name": team_name,
                "scheduled_hours": scheduled,
                "overtime_hours": overtime,
            }
        )

    # sort by name for stable output
    items.sort(key=lambda r: (r["employee_name"], r["employee_id"]))

    summary = {
        "scheduled_hours": round(total_scheduled, 2),
        "overtime_hours": round(total_overtime, 2),
        "employee_count": len(items),
        "team_totals": sorted(
            by_team.values(), key=lambda r: (str(r["team_name"] or ""), r["team_id"] or 0)
        ),
        "overtime_rule": overtime_rule,
        "weekly_hours_threshold": weekly_threshold_mode,
        "definition": {
            "scheduled_hours": (
                "sum(duration_minutes/60) over published assignments (net minutes)"
            ),
            "overtime_hours": ("weekly over contracted/fixed threshold (MVP default); else 0"),
            "scope": "published schedules only",
        },
    }
    return {
        "items": _paginate(items, page=f.page, page_size=f.page_size),
        "total": len(items),
        "page": f.page,
        "page_size": f.page_size,
        "summary": summary,
    }


def report_scheduled_vs_actual(db: OrmSession, *, f: ReportFilters) -> dict[str, Any]:
    _ensure_site(db, f.site_id)
    if f.team_id is not None:
        _ensure_team_in_site(db, site_id=f.site_id, team_id=f.team_id)

    # approved time off days in scope
    tof_q = (
        select(TimeOffDay, TimeOffRequest, TimeOffType, Employee, Team)
        .join(TimeOffRequest, TimeOffRequest.id == TimeOffDay.request_id)
        .join(TimeOffType, TimeOffType.id == TimeOffRequest.type_id)
        .join(Employee, Employee.id == TimeOffDay.employee_id)
        .join(Team, Team.id == Employee.team_id, isouter=True)
        .where(TimeOffDay.status == TimeOffStatus.APPROVED)
        .where(TimeOffDay.date >= f.date_from)
        .where(TimeOffDay.date <= f.date_to)
        .where(Employee.site_id == f.site_id)
    )
    if f.team_id is not None:
        tof_q = tof_q.where(Employee.team_id == f.team_id)
    tof_rows = db.execute(tof_q).all()
    time_off_by_emp_date: dict[tuple[int, date], dict[str, Any]] = {}
    for day_row, req, to_type, emp, team in tof_rows:
        partial = (
            req.partial_day.value if hasattr(req.partial_day, "value") else str(req.partial_day)
        )
        time_off_by_emp_date[(emp.id, day_row.date)] = {
            "employee_id": emp.id,
            "employee_name": f"{emp.last_name}, {emp.first_name}",
            "team_id": emp.team_id,
            "team_name": team.name if team else None,
            "date": day_row.date,
            "partial_day": partial,
            "time_off_type": to_type.name,
            "request_id": req.id,
        }

    # published scheduled assignments in scope
    q = _published_assignment_base(db, f=f).where(ScheduleAssignment.employee_id.is_not(None))
    rows = db.execute(q).all()

    items: list[dict[str, Any]] = []
    seen_absence_keys: set[tuple[int, date]] = set()
    absent_count = 0
    as_scheduled_count = 0

    for row in rows:
        a, _s, _tpl, emp_row = cast(tuple[ScheduleAssignment, Any, Any, Employee | None], row)
        if emp_row is None:
            continue
        key = (emp_row.id, a.date)
        tof = time_off_by_emp_date.get(key)
        team_name = None
        # resolve team name lazily
        if emp_row.team_id is not None:
            # look up from time off map or query; simple fallback
            team_name = None
        if tof is not None:
            actual = (
                "absent_time_off_partial"
                if tof["partial_day"] in (PartialDay.AM.value, PartialDay.PM.value)
                else "absent_time_off"
            )
            missed_due_to_approved_absence = True
            absent_count += 1
            seen_absence_keys.add(key)
            team_name = tof["team_name"]
        else:
            actual = "as_scheduled"
            missed_due_to_approved_absence = False
            as_scheduled_count += 1
        items.append(
            {
                "date": a.date.isoformat(),
                "employee_id": emp_row.id,
                "employee_name": f"{emp_row.last_name}, {emp_row.first_name}",
                "team_id": emp_row.team_id,
                "team_name": team_name,
                "assignment_id": a.id,
                "shift_template_id": a.shift_template_id,
                "scheduled": True,
                "actual": actual,
                "missed_due_to_approved_absence": missed_due_to_approved_absence,
                "time_off_type": tof["time_off_type"] if tof else None,
                "partial_day": tof["partial_day"] if tof else None,
            }
        )

    # include approved absences with no scheduled assignment
    # need team names for assignment rows too; fill them
    missing_team_ids = {
        it["team_id"] for it in items if it["team_id"] is not None and it["team_name"] is None
    }
    if missing_team_ids:
        names = {
            t.id: t.name for t in db.scalars(select(Team).where(Team.id.in_(missing_team_ids)))
        }
        for it in items:
            if it["team_name"] is None and it["team_id"] is not None:
                it["team_name"] = names.get(it["team_id"])

    for key, tof in time_off_by_emp_date.items():
        if key in seen_absence_keys:
            continue
        actual = (
            "absent_time_off_partial"
            if tof["partial_day"] in (PartialDay.AM.value, PartialDay.PM.value)
            else "absent_time_off"
        )
        absent_count += 1
        items.append(
            {
                "date": tof["date"].isoformat(),
                "employee_id": tof["employee_id"],
                "employee_name": tof["employee_name"],
                "team_id": tof["team_id"],
                "team_name": tof["team_name"],
                "assignment_id": None,
                "shift_template_id": None,
                "scheduled": False,
                "actual": actual,
                "missed_due_to_approved_absence": False,
                "time_off_type": tof["time_off_type"],
                "partial_day": tof["partial_day"],
            }
        )

    items.sort(
        key=lambda r: (r["date"], r["employee_name"], r["employee_id"], r["assignment_id"] or 0)
    )

    summary = {
        "scheduled_rows": sum(1 for i in items if i["scheduled"]),
        "as_scheduled_count": as_scheduled_count,
        "absent_time_off_count": sum(
            1 for i in items if str(i["actual"]).startswith("absent_time_off")
        ),
        "missed_due_to_approved_absence_count": sum(
            1 for i in items if i["missed_due_to_approved_absence"]
        ),
        "definition": SCHEDULED_VS_ACTUAL_DEFINITION,
        "scope": "published schedules only",
    }
    return {
        "items": _paginate(items, page=f.page, page_size=f.page_size),
        "total": len(items),
        "page": f.page,
        "page_size": f.page_size,
        "summary": summary,
        "definition": SCHEDULED_VS_ACTUAL_DEFINITION,
    }
