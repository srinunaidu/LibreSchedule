# SPDX-License-Identifier: Apache-2.0
"""Role-shaped dashboard read model (B25)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.models.auth import User
from libreschedule.models.demand import DemandHistory
from libreschedule.models.forecast import Forecast
from libreschedule.models.notification import Notification
from libreschedule.models.org import ShiftTemplate, Site, Skill, Team
from libreschedule.models.schedule import (
    ChangeRequestStatus,
    Schedule,
    ScheduleAssignment,
    ScheduleChangeRequest,
    ScheduleStatus,
)
from libreschedule.models.swap import SwapRequest, SwapStatus
from libreschedule.models.time_off import TimeOffRequest, TimeOffStatus
from libreschedule.models.workforce import Employee
from libreschedule.services.system_ops import get_system_status


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _count(db: OrmSession, model: Any, *where: Any) -> int:
    stmt = select(func.count()).select_from(model)
    for clause in where:
        stmt = stmt.where(clause)
    return int(db.scalar(stmt) or 0)


def _admin_dashboard(db: OrmSession) -> dict[str, Any]:
    sites = _count(db, Site, Site.archived_at.is_(None))
    employees = _count(db, Employee, Employee.archived_at.is_(None))
    skills = _count(db, Skill, Skill.archived_at.is_(None))
    templates = _count(db, ShiftTemplate, ShiftTemplate.archived_at.is_(None))
    demand_rows = _count(db, DemandHistory)
    forecasts = _count(db, Forecast)
    published = _count(
        db, Schedule, Schedule.status == ScheduleStatus.PUBLISHED
    )
    checklist = [
        {"key": "sites", "done": sites > 0, "count": sites, "link": "/org/sites"},
        {
            "key": "employees",
            "done": employees > 0,
            "count": employees,
            "link": "/associates",
        },
        {"key": "skills", "done": skills > 0, "count": skills, "link": "/org/job-roles-skills"},
        {
            "key": "shift_templates",
            "done": templates > 0,
            "count": templates,
            "link": "/org/shift-templates",
        },
        {"key": "demand", "done": demand_rows > 0, "count": demand_rows, "link": "/demand"},
        {"key": "forecast", "done": forecasts > 0, "count": forecasts, "link": "/forecast"},
        {
            "key": "published_schedule",
            "done": published > 0,
            "count": published,
            "link": "/schedules",
        },
    ]
    system = get_system_status(db)
    update = system.get("update_check") or {}
    return {
        "role": "admin",
        "generated_at": _utcnow(),
        "checklist": checklist,
        "counts": {
            "users": _count(db, User, User.active.is_(True)),
            "employees": employees,
            "sites": sites,
            "teams": _count(db, Team, Team.archived_at.is_(None)),
            "published_schedules": published,
        },
        "system": {
            "version": system.get("version"),
            "git_sha": system.get("git_sha"),
            "db": system.get("db"),
            "worker": system.get("worker"),
            "queue": system.get("queue"),
            "last_backup": system.get("last_backup"),
        },
        "update": update,
    }


def _ops_dashboard(db: OrmSession, *, role: str) -> dict[str, Any]:
    today = _utcnow().date()
    monday = today - timedelta(days=today.weekday())
    horizon_end = monday + timedelta(days=28)
    drafts = list(
        db.scalars(
            select(Schedule)
            .where(Schedule.status == ScheduleStatus.DRAFT)
            .order_by(Schedule.week_start.asc(), Schedule.id.desc())
            .limit(20)
        ).all()
    )
    pending_schedule_approvals = _count(
        db, Schedule, Schedule.status == ScheduleStatus.PENDING_APPROVAL
    )
    pending_time_off = _count(
        db, TimeOffRequest, TimeOffRequest.status == TimeOffStatus.SUBMITTED
    )
    pending_swaps = _count(
        db, SwapRequest, SwapRequest.status == SwapStatus.PENDING_APPROVAL
    )
    pending_change_requests = _count(
        db,
        ScheduleChangeRequest,
        ScheduleChangeRequest.status == ChangeRequestStatus.PENDING_REVIEW,
    )
    pending_approvals = (
        pending_time_off
        + pending_swaps
        + pending_change_requests
        + pending_schedule_approvals
    )
    draft_items: list[dict[str, Any]] = []
    for schedule in drafts:
        site = db.get(Site, schedule.site_id)
        draft_items.append(
            {
                "id": int(schedule.id),
                "site_id": int(schedule.site_id),
                "site_name": site.name if site is not None else None,
                "week_start": schedule.week_start.isoformat(),
                "version": int(schedule.version),
                "status": schedule.status.value
                if hasattr(schedule.status, "value")
                else str(schedule.status),
                "link": f"/schedules/{schedule.id}",
            }
        )
    shortage_rows = list(
        db.execute(
            select(
                Schedule.id,
                Schedule.site_id,
                Site.name,
                Schedule.week_start,
                func.count(ScheduleAssignment.id),
            )
            .join(Site, Site.id == Schedule.site_id)
            .join(
                ScheduleAssignment,
                ScheduleAssignment.schedule_id == Schedule.id,
            )
            .where(
                Schedule.status == ScheduleStatus.PUBLISHED,
                Schedule.week_start >= monday,
                Schedule.week_start <= horizon_end,
                ScheduleAssignment.employee_id.is_(None),
            )
            .group_by(Schedule.id, Schedule.site_id, Site.name, Schedule.week_start)
            .order_by(Schedule.week_start.asc(), Schedule.id.asc())
            .limit(10)
        ).all()
    )
    shortage_items: list[dict[str, Any]] = [
        {
            "schedule_id": int(r[0]),
            "site_id": int(r[1]),
            "site_name": str(r[2]),
            "week_start": r[3].isoformat(),
            "open_shifts": int(r[4] or 0),
            "link": "/schedules/view",
        }
        for r in shortage_rows
    ]
    open_shifts_total = sum(item["open_shifts"] for item in shortage_items)
    return {
        "role": role,
        "generated_at": _utcnow(),
        "counts": {
            "associates": _count(db, Employee, Employee.archived_at.is_(None)),
            "sites": _count(db, Site, Site.archived_at.is_(None)),
            "drafts": len(drafts),
            "pending_approvals": pending_approvals,
            "open_shifts": open_shifts_total,
        },
        "drafts": draft_items,
        "approvals": {
            "total": pending_approvals,
            "time_off": pending_time_off,
            "swaps": pending_swaps,
            "change_requests": pending_change_requests,
            "schedules": pending_schedule_approvals,
            "link": "/approvals",
        },
        "shortages": {
            "open_shifts": open_shifts_total,
            "schedules": shortage_items,
            "link": "/open-shifts",
        },
    }


def _ess_dashboard(db: OrmSession, *, user: User) -> dict[str, Any]:
    unread = int(
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.user_id == user.id,
                Notification.read_at.is_(None),
            )
        )
        or 0
    )
    return {
        "role": "ess",
        "generated_at": _utcnow(),
        "redirect": "/my-schedule",
        "counts": {"unread_notifications": unread},
    }


def build_dashboard(db: OrmSession, *, user: User) -> dict[str, Any]:
    role = str(user.role_code)
    if role == "admin":
        return _admin_dashboard(db)
    if role in {"analyst", "manager"}:
        result = _ops_dashboard(db, role=role)
        alert_rows = list(
            db.scalars(
                select(Notification)
                .where(
                    Notification.user_id == user.id,
                    Notification.kind == "alert",
                )
                .order_by(Notification.created_at.desc(), Notification.id.desc())
                .limit(5)
            ).all()
        )
        unread_alerts = int(
            db.scalar(
                select(func.count())
                .select_from(Notification)
                .where(
                    Notification.user_id == user.id,
                    Notification.kind == "alert",
                    Notification.read_at.is_(None),
                )
            )
            or 0
        )
        result["alerts"] = {
            "unread": unread_alerts,
            "items": [
                {
                    "id": int(n.id),
                    "title": n.title,
                    "body": n.body,
                    "link": n.link or "/insights",
                    "read_at": n.read_at.isoformat() if n.read_at else None,
                    "created_at": n.created_at.isoformat() if n.created_at else None,
                }
                for n in alert_rows
            ],
            "link": "/insights",
        }
        return result
    return _ess_dashboard(db, user=user)
