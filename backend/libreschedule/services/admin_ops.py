# SPDX-License-Identifier: Apache-2.0
"""Admin center helpers: jobs, sessions, overview, data quality, exports."""

from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session as OrmSession

from libreschedule.models import (
    Announcement,
    AvailabilityRule,
    DemandHistory,
    Employee,
    EmployeeSkill,
    Holiday,
    Job,
    JobRole,
    PatternAssignment,
    Schedule,
    ScheduleAssignment,
    ScheduleStatus,
    Session,
    Setting,
    ShiftBlock,
    ShiftPattern,
    ShiftPatternSlot,
    ShiftTemplate,
    Site,
    Skill,
    Team,
    TimeOffRequest,
    TimeOffType,
    User,
)
from libreschedule.services.settings import default_for

EXPORT_TYPES: tuple[str, ...] = (
    "sites",
    "teams",
    "job_roles",
    "skills",
    "shift_blocks",
    "shift_templates",
    "shift_patterns",
    "pattern_slots",
    "holidays",
    "employees",
    "employee_skills",
    "pattern_assignments",
    "availability",
    "time_off",
    "demand_history",
    "users",
)

WEEKDAY_CODES = {1: "mon", 2: "tue", 3: "wed", 4: "thu", 5: "fri", 6: "sat", 7: "sun"}


def load_runtime(db: OrmSession) -> dict[str, Any]:
    row = db.get(Setting, "runtime")
    if row is None or not isinstance(row.value, dict):
        return default_for("runtime")
    return {**default_for("runtime"), **row.value}


def runtime_flag(db: OrmSession, name: str) -> bool:
    return bool(load_runtime(db).get(name, True))


def ensure_runtime_flag(db: OrmSession, name: str, detail: str) -> None:
    """Raise 409 when an Admin feature flag disables a feature."""
    from libreschedule.errors import ProblemError

    if not runtime_flag(db, name):
        raise ProblemError(status=409, code="feature_disabled", detail=detail)


def _time_str(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "strftime"):
        return str(value.strftime("%H:%M"))
    return str(value)[:5]


def _iso(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return str(value.isoformat())
    return str(value)


def export_rows(db: OrmSession, export_type: str) -> tuple[list[str], list[list[Any]]]:
    """Return (headers, rows) for an admin export type."""
    headers: list[str] = []
    rows: list[list[Any]] = []
    if export_type == "sites":
        headers = ["site_code", "name", "timezone", "address"]
        rows = [
            [s.code, s.name, s.timezone, s.address or ""]
            for s in db.scalars(select(Site).order_by(Site.id))
        ]
    elif export_type == "teams":
        headers = ["team_code", "name", "site_code"]
        rows = [
            [t.code, t.name, s.code]
            for t, s in db.execute(
                select(Team, Site).join(Site, Team.site_id == Site.id).order_by(Team.id)
            )
        ]
    elif export_type == "job_roles":
        headers = ["role_code", "name"]
        rows = [[r.code, r.name] for r in db.scalars(select(JobRole).order_by(JobRole.id))]
    elif export_type == "skills":
        headers = ["skill_code", "name"]
        rows = [[s.code, s.name] for s in db.scalars(select(Skill).order_by(Skill.id))]
    elif export_type == "shift_blocks":
        headers = ["block_code", "name", "site_code", "start_time", "end_time"]
        rows = [
            [b.code, b.name, s.code, _time_str(b.window_start), _time_str(b.window_end)]
            for b, s in db.execute(
                select(ShiftBlock, Site)
                .join(Site, ShiftBlock.site_id == Site.id)
                .order_by(ShiftBlock.id)
            )
        ]
    elif export_type == "shift_templates":
        headers = [
            "template_code",
            "name",
            "site_code",
            "block_code",
            "start_time",
            "end_time",
            "break_minutes",
            "required_skill_code",
        ]
        rows = [
            [
                tpl.code,
                tpl.name,
                site.code,
                block.code,
                _time_str(tpl.start_time),
                _time_str(tpl.end_time),
                tpl.break_minutes,
                skill.code if skill else "",
            ]
            for tpl, site, block, skill in db.execute(
                select(ShiftTemplate, Site, ShiftBlock, Skill)
                .join(Site, ShiftTemplate.site_id == Site.id)
                .join(ShiftBlock, ShiftTemplate.shift_block_id == ShiftBlock.id)
                .outerjoin(Skill, ShiftTemplate.required_skill_id == Skill.id)
                .order_by(ShiftTemplate.id)
            )
        ]
    elif export_type == "shift_patterns":
        headers = ["pattern_code", "name", "site_code", "team_code", "cycle_weeks"]
        rows = [
            [p.code, p.name, site.code, team.code if team else "", p.cycle_weeks]
            for p, site, team in db.execute(
                select(ShiftPattern, Site, Team)
                .join(Site, ShiftPattern.site_id == Site.id)
                .outerjoin(Team, ShiftPattern.team_id == Team.id)
                .order_by(ShiftPattern.id)
            )
        ]
    elif export_type == "pattern_slots":
        headers = ["pattern_code", "week_index", "weekday", "template_code"]
        rows = [
            [p.code, sl.week_index, sl.weekday, tpl.code if tpl else ""]
            for sl, p, tpl in db.execute(
                select(ShiftPatternSlot, ShiftPattern, ShiftTemplate)
                .join(ShiftPattern, ShiftPatternSlot.pattern_id == ShiftPattern.id)
                .outerjoin(ShiftTemplate, ShiftPatternSlot.shift_template_id == ShiftTemplate.id)
                .order_by(ShiftPattern.id, ShiftPatternSlot.week_index, ShiftPatternSlot.weekday)
            )
        ]
    elif export_type == "holidays":
        headers = ["site_code", "date", "name"]
        rows = [
            [site.code, _iso(h.date), h.name]
            for h, site in db.execute(
                select(Holiday, Site).join(Site, Holiday.site_id == Site.id).order_by(Holiday.id)
            )
        ]
    elif export_type == "employees":
        headers = [
            "employee_number",
            "first_name",
            "last_name",
            "email",
            "site_code",
            "team_code",
            "role_code",
            "employment_status",
            "contracted_hours_per_week",
            "max_hours_per_week",
            "seniority_date",
            "create_ess_account",
        ]
        rows = [
            [
                e.employee_number,
                e.first_name,
                e.last_name,
                e.email or "",
                site.code,
                team.code if team else "",
                role.code,
                e.employment_status.value
                if hasattr(e.employment_status, "value")
                else str(e.employment_status),
                float(e.contracted_hours_per_week),
                float(e.max_hours_per_week),
                _iso(e.seniority_date),
                "false",
            ]
            for e, site, team, role in db.execute(
                select(Employee, Site, Team, JobRole)
                .join(Site, Employee.site_id == Site.id)
                .outerjoin(Team, Employee.team_id == Team.id)
                .join(JobRole, Employee.job_role_id == JobRole.id)
                .order_by(Employee.employee_number)
            )
        ]
    elif export_type == "employee_skills":
        headers = ["employee_number", "skill_code", "level"]
        rows = [
            [e.employee_number, s.code, es.level if es.level is not None else ""]
            for es, e, s in db.execute(
                select(EmployeeSkill, Employee, Skill)
                .join(Employee, EmployeeSkill.employee_id == Employee.id)
                .join(Skill, EmployeeSkill.skill_id == Skill.id)
                .order_by(Employee.employee_number, Skill.code)
            )
        ]
    elif export_type == "pattern_assignments":
        headers = ["employee_number", "pattern_code", "effective_from", "effective_to"]
        rows = [
            [e.employee_number, p.code, _iso(a.effective_from), _iso(a.effective_to)]
            for a, e, p in db.execute(
                select(PatternAssignment, Employee, ShiftPattern)
                .join(Employee, PatternAssignment.employee_id == Employee.id)
                .join(ShiftPattern, PatternAssignment.pattern_id == ShiftPattern.id)
                .order_by(Employee.employee_number, PatternAssignment.effective_from)
            )
        ]
    elif export_type == "availability":
        headers = ["employee_number", "weekday", "kind", "start_time", "end_time"]
        rows = [
            [
                e.employee_number,
                WEEKDAY_CODES.get(int(r.weekday), str(r.weekday)),
                r.kind.value if hasattr(r.kind, "value") else str(r.kind),
                _time_str(r.start_time),
                _time_str(r.end_time),
            ]
            for r, e in db.execute(
                select(AvailabilityRule, Employee)
                .join(Employee, AvailabilityRule.employee_id == Employee.id)
                .order_by(Employee.employee_number, AvailabilityRule.weekday, AvailabilityRule.id)
            )
        ]
    elif export_type == "time_off":
        headers = ["employee_number", "type_code", "start_date", "end_date", "partial_day"]
        rows = [
            [
                e.employee_number,
                t.code,
                _iso(r.start_date),
                _iso(r.end_date),
                r.partial_day.value if hasattr(r.partial_day, "value") else str(r.partial_day),
            ]
            for r, e, t in db.execute(
                select(TimeOffRequest, Employee, TimeOffType)
                .join(Employee, TimeOffRequest.employee_id == Employee.id)
                .join(TimeOffType, TimeOffRequest.type_id == TimeOffType.id)
                .order_by(TimeOffRequest.id)
            )
        ]
    elif export_type == "demand_history":
        headers = ["date", "team_code", "role_code", "block_code", "required_headcount"]
        rows = [
            [_iso(d.date), team.code, role.code, block.code, d.required_headcount]
            for d, team, role, block in db.execute(
                select(DemandHistory, Team, JobRole, ShiftBlock)
                .join(Team, DemandHistory.team_id == Team.id)
                .join(JobRole, DemandHistory.job_role_id == JobRole.id)
                .join(ShiftBlock, DemandHistory.shift_block_id == ShiftBlock.id)
                .order_by(DemandHistory.date, Team.code, JobRole.code, ShiftBlock.code)
            )
        ]
    elif export_type == "users":
        headers = ["email", "role_code", "employee_number", "display_name"]
        rows = [
            [u.email, u.role_code, e.employee_number if e else "", u.display_name or ""]
            for u, e in db.execute(
                select(User, Employee)
                .outerjoin(Employee, User.employee_id == Employee.id)
                .order_by(User.id)
            )
        ]
    else:
        raise ValueError(f"Unsupported export type: {export_type}")
    return headers, rows


def to_csv(headers: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def to_xlsx(headers: list[str], rows: list[list[Any]]) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "export"
    ws.append(headers)
    for row in rows:
        ws.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def list_sessions(
    db: OrmSession, *, user_id: int | None, active_only: bool, limit: int, offset: int
) -> tuple[list[dict[str, Any]], int]:
    now = datetime.now(UTC)
    stmt = select(Session, User).join(User, Session.user_id == User.id)
    if user_id is not None:
        stmt = stmt.where(Session.user_id == user_id)
    if active_only:
        stmt = stmt.where(Session.revoked_at.is_(None), Session.expires_at > now)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.execute(
        stmt.order_by(Session.created_at.desc(), Session.id.desc()).offset(offset).limit(limit)
    ).all()
    out = []
    for sess, user in rows:
        active = sess.revoked_at is None and sess.expires_at > now
        out.append(
            {
                "id": sess.id,
                "user_id": user.id,
                "user_email": user.email,
                "role_code": user.role_code,
                "created_at": sess.created_at,
                "last_seen_at": sess.last_seen_at,
                "expires_at": sess.expires_at,
                "revoked_at": sess.revoked_at,
                "ip": str(sess.ip) if sess.ip is not None else None,
                "user_agent": sess.user_agent,
                "active": active,
            }
        )
    return out, total


def overview(db: OrmSession) -> dict[str, Any]:
    def count(model: Any, *where: Any) -> int:
        stmt = select(func.count()).select_from(model)
        for w in where:
            stmt = stmt.where(w)
        return int(db.scalar(stmt) or 0)

    now = datetime.now(UTC)
    last_backup = None
    # last backup is filesystem-based; expose job-level info only here.
    last_backup_job = db.scalar(
        select(Job)
        .where(Job.kind == "backup", Job.status == "succeeded")
        .order_by(Job.id.desc())
        .limit(1)
    )
    if last_backup_job is not None:
        last_backup = {
            "job_id": last_backup_job.id,
            "finished_at": last_backup_job.finished_at,
        }
    return {
        "users_active": count(User, User.active.is_(True)),
        "employees": count(Employee, Employee.archived_at.is_(None)),
        "sites": count(Site, Site.archived_at.is_(None)),
        "published_schedules": count(Schedule, Schedule.status == ScheduleStatus.PUBLISHED),
        "open_shifts": count(ScheduleAssignment, ScheduleAssignment.employee_id.is_(None)),
        "failed_jobs": count(Job, Job.status == "failed"),
        "queued_jobs": count(Job, Job.status == "queued"),
        "running_jobs": count(Job, Job.status == "running"),
        "last_backup": last_backup,
        "checked_at": now,
    }


def data_quality(db: OrmSession) -> dict[str, Any]:
    def count(model: Any, *where: Any) -> int:
        stmt = select(func.count()).select_from(model)
        for w in where:
            stmt = stmt.where(w)
        return int(db.scalar(stmt) or 0)

    with_skill = select(EmployeeSkill.employee_id).distinct()
    with_avail = select(AvailabilityRule.employee_id).distinct()
    with_pattern = select(PatternAssignment.employee_id).distinct()
    today = datetime.now(UTC).date()
    week_start = today - timedelta(days=today.isoweekday() - 1)
    demand_dates = set(
        db.scalars(
            select(DemandHistory.date).where(
                DemandHistory.date >= week_start,
                DemandHistory.date < week_start + timedelta(days=14),
            )
        ).all()
    )
    missing_demand_days = max(0, 14 - len(demand_dates))
    stale_drafts = count(
        Schedule,
        Schedule.status == ScheduleStatus.DRAFT,
        Schedule.created_at < datetime.now(UTC) - timedelta(days=7),
    )
    return {
        "employees_without_team": count(
            Employee, Employee.archived_at.is_(None), Employee.team_id.is_(None)
        ),
        "employees_without_skills": count(
            Employee, Employee.archived_at.is_(None), Employee.id.not_in(with_skill)
        ),
        "employees_without_availability": count(
            Employee, Employee.archived_at.is_(None), Employee.id.not_in(with_avail)
        ),
        "employees_without_pattern": count(
            Employee, Employee.archived_at.is_(None), Employee.id.not_in(with_pattern)
        ),
        "sites_without_teams": count(
            Site,
            Site.archived_at.is_(None),
            Site.id.not_in(select(Team.site_id).where(Team.archived_at.is_(None))),
        ),
        "sites_without_shift_blocks": count(
            Site,
            Site.archived_at.is_(None),
            Site.id.not_in(select(ShiftBlock.site_id).where(ShiftBlock.archived_at.is_(None))),
        ),
        "missing_demand_days_next_2_weeks": missing_demand_days,
        "stale_draft_schedules": stale_drafts,
        "failed_jobs": count(Job, Job.status == "failed"),
        "checked_at": datetime.now(UTC),
    }


def matching_announcements(db: OrmSession, user: User) -> list[Announcement]:
    now = datetime.now(UTC)
    stmt = select(Announcement).where(
        Announcement.archived_at.is_(None),
        (Announcement.starts_at.is_(None)) | (Announcement.starts_at <= now),
        (Announcement.ends_at.is_(None)) | (Announcement.ends_at >= now),
        (Announcement.audience_role.is_(None)) | (Announcement.audience_role == user.role_code),
    )
    rows: list[Announcement] = list(db.scalars(stmt.order_by(Announcement.created_at.desc())).all())
    if user.employee_id is not None:
        from libreschedule.models import Employee

        emp = db.get(Employee, user.employee_id)
        if emp is not None:
            rows = [
                a
                for a in rows
                if (a.site_id is None or a.site_id == emp.site_id)
                and (a.team_id is None or a.team_id == emp.team_id)
            ]
    else:
        rows = [a for a in rows if a.site_id is None and a.team_id is None]
    return rows


def notify_ready(db: OrmSession) -> None:
    db.execute(text("NOTIFY jobs_ready"))


def today_utc() -> date:
    return datetime.now(UTC).date()
