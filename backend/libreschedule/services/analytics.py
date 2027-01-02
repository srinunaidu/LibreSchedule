# SPDX-License-Identifier: Apache-2.0
"""Phase 4 multi-site / multi-team analytics overview."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.models.org import ShiftTemplate, Site, Team
from libreschedule.models.schedule import Schedule, ScheduleAssignment, ScheduleStatus
from libreschedule.models.time_off import TimeOffDay, TimeOffStatus
from libreschedule.models.workforce import Employee


def _date_range(date_from: date | None, date_to: date | None) -> tuple[date, date]:
    today = datetime.now(UTC).date()
    end = date_to or today
    start = date_from or (end - timedelta(days=27))
    if end < start:
        start, end = end, start
    return start, end


def multi_site_analytics(
    db: OrmSession,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    start, end = _date_range(date_from, date_to)
    weeks = max(1.0, ((end - start).days + 1) / 7.0)
    sites = list(
        db.scalars(
            select(Site).where(Site.archived_at.is_(None)).order_by(Site.id.asc())
        ).all()
    )
    items: list[dict[str, Any]] = []
    totals: dict[str, Any] = {
        "sites": len(sites),
        "employees": 0,
        "teams": 0,
        "published_schedules": 0,
        "assignments": 0,
        "assigned_shifts": 0,
        "open_shifts": 0,
        "scheduled_hours": 0.0,
        "overtime_hours": 0.0,
        "absence_days": 0,
    }
    for site in sites:
        employee_count = int(
            db.scalar(
                select(func.count())
                .select_from(Employee)
                .where(Employee.site_id == site.id, Employee.archived_at.is_(None))
            )
            or 0
        )
        team_count = int(
            db.scalar(
                select(func.count())
                .select_from(Team)
                .where(Team.site_id == site.id, Team.archived_at.is_(None))
            )
            or 0
        )
        schedule_count = int(
            db.scalar(
                select(func.count())
                .select_from(Schedule)
                .where(Schedule.site_id == site.id, Schedule.status == ScheduleStatus.PUBLISHED)
            )
            or 0
        )
        rows = db.execute(
            select(
                ScheduleAssignment.employee_id,
                ShiftTemplate.duration_minutes,
                ShiftTemplate.break_minutes,
                Employee.contracted_hours_per_week,
            )
            .join(Schedule, Schedule.id == ScheduleAssignment.schedule_id)
            .join(ShiftTemplate, ShiftTemplate.id == ScheduleAssignment.shift_template_id)
            .outerjoin(Employee, Employee.id == ScheduleAssignment.employee_id)
            .where(
                Schedule.site_id == site.id,
                Schedule.status == ScheduleStatus.PUBLISHED,
                ScheduleAssignment.date >= start,
                ScheduleAssignment.date <= end,
            )
        ).all()
        total_assignments = len(rows)
        open_shifts = sum(1 for r in rows if r[0] is None)
        assigned_shifts = total_assignments - open_shifts
        scheduled_hours = 0.0
        hours_by_employee: dict[int, float] = {}
        for emp_id, duration, break_min, contracted in rows:
            net = max(0.0, float(duration or 0) - float(break_min or 0)) / 60.0
            scheduled_hours += net
            if emp_id is not None and contracted is not None:
                hours_by_employee[int(emp_id)] = hours_by_employee.get(int(emp_id), 0.0) + net
        # Contracted hours lookup for overtime estimate.
        contracted_map: dict[int, float] = {}
        if hours_by_employee:
            for emp_id, contracted in db.execute(
                select(Employee.id, Employee.contracted_hours_per_week).where(
                    Employee.id.in_(list(hours_by_employee))
                )
            ).all():
                contracted_map[int(emp_id)] = float(contracted or 0.0)
        overtime_hours = 0.0
        for emp_id, hours in hours_by_employee.items():
            expected = contracted_map.get(emp_id, 0.0) * weeks
            if hours > expected:
                overtime_hours += hours - expected
        absence_days = int(
            db.scalar(
                select(func.count())
                .select_from(TimeOffDay)
                .join(Employee, Employee.id == TimeOffDay.employee_id)
                .where(
                    Employee.site_id == site.id,
                    TimeOffDay.status == TimeOffStatus.APPROVED,
                    TimeOffDay.date >= start,
                    TimeOffDay.date <= end,
                )
            )
            or 0
        )
        fill_rate = (
            round((assigned_shifts / total_assignments) * 100.0, 2)
            if total_assignments
            else None
        )
        item = {
            "site_id": site.id,
            "site_code": site.code,
            "site_name": site.name,
            "employees": employee_count,
            "teams": team_count,
            "published_schedules": schedule_count,
            "assignments": total_assignments,
            "assigned_shifts": assigned_shifts,
            "open_shifts": open_shifts,
            "fill_rate_pct": fill_rate,
            "scheduled_hours": round(scheduled_hours, 2),
            "overtime_hours": round(overtime_hours, 2),
            "absence_days": absence_days,
        }
        items.append(item)
        for key in (
            "employees",
            "teams",
            "published_schedules",
            "assignments",
            "assigned_shifts",
            "open_shifts",
            "scheduled_hours",
            "overtime_hours",
            "absence_days",
        ):
            totals[key] += item[key]
    totals["scheduled_hours"] = round(float(totals["scheduled_hours"]), 2)
    totals["overtime_hours"] = round(float(totals["overtime_hours"]), 2)
    totals["fill_rate_pct"] = (
        round((int(totals["assigned_shifts"]) / int(totals["assignments"])) * 100.0, 2)
        if totals["assignments"]
        else None
    )
    return {
        "date_from": start.isoformat(),
        "date_to": end.isoformat(),
        "generated_at": datetime.now(UTC),
        "items": items,
        "totals": totals,
    }
