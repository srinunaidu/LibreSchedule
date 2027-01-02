# SPDX-License-Identifier: Apache-2.0
"""Phase 4 automation recipes: auto-publish, stale draft cleanup, shift reminders."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select

from libreschedule.core.audit import write_audit
from libreschedule.core.jobs import JobContext
from libreschedule.errors import ProblemError
from libreschedule.models.auth import User
from libreschedule.models.job import Job
from libreschedule.models.notification import Notification
from libreschedule.models.org import ShiftTemplate
from libreschedule.models.schedule import (
    Schedule,
    ScheduleAssignment,
    ScheduleStatus,
)
from libreschedule.services.notifications import notify, notify_schedule_published
from libreschedule.services.schedule import (
    delete_draft_schedule,
    editable_today,
    publish_schedule,
)
from libreschedule.services.schedule_audit import record_schedule_edit_audit

logger = logging.getLogger("libreschedule.automation_recipes")

AUTO_PUBLISH_KIND = "schedule.auto_publish"
STALE_CLEANUP_KIND = "schedule.stale_draft_cleanup"
SHIFT_REMINDER_KIND = "schedule.shift_reminders"


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def run_auto_publish(ctx: JobContext, job: Job) -> dict[str, Any]:
    payload = job.payload or {}
    site_id = payload.get("site_id")
    horizon_weeks = max(1, min(12, int(payload.get("horizon_weeks") or 2)))
    today = editable_today()
    start = _monday(today)
    end = start + timedelta(days=horizon_weeks * 7)
    stmt = (
        select(Schedule)
        .where(
            Schedule.status == ScheduleStatus.DRAFT,
            Schedule.week_start >= start,
            Schedule.week_start <= end,
        )
        .order_by(Schedule.week_start.asc(), Schedule.id.asc())
    )
    if site_id is not None:
        stmt = stmt.where(Schedule.site_id == int(site_id))
    drafts = list(ctx.db.scalars(stmt).all())
    published: list[int] = []
    failed: list[dict[str, Any]] = []
    total = max(1, len(drafts))
    for index, schedule in enumerate(drafts):
        try:
            prior = ctx.db.scalar(
                select(Schedule).where(
                    Schedule.site_id == schedule.site_id,
                    Schedule.week_start == schedule.week_start,
                    Schedule.status == ScheduleStatus.PUBLISHED,
                    Schedule.id != schedule.id,
                )
            )
            before = {
                "id": schedule.id,
                "status": schedule.status.value,
                "version": schedule.version,
                "site_id": schedule.site_id,
                "week_start": schedule.week_start.isoformat(),
            }
            published_row = publish_schedule(
                ctx.db, schedule=schedule, actor_user_id=job.created_by
            )
            write_audit(
                ctx.db,
                action="schedule.publish",
                resource_type="schedule",
                resource_id=published_row.id,
                before=before,
                after={"status": published_row.status.value, "trigger": "automation"},
                actor_user_id=job.created_by,
                actor_role="system",
                request_id=f"job:{job.id}",
            )
            record_schedule_edit_audit(
                ctx.db,
                schedule=published_row,
                action="schedule.publish",
                edit_date=published_row.week_start,
                reason="Auto-published by automation recipe",
                before=before,
                after={
                    "id": published_row.id,
                    "site_id": published_row.site_id,
                    "week_start": published_row.week_start.isoformat(),
                    "version": published_row.version,
                    "status": published_row.status.value,
                },
                actor_user_id=job.created_by,
                actor_role="system",
                request_id=f"job:{job.id}",
            )
            try:
                notify_schedule_published(
                    ctx.db, schedule=published_row, prior_published=prior
                )
            except Exception:
                logger.warning("auto_publish_notify_failed", exc_info=True)
            published.append(published_row.id)
        except ProblemError as exc:
            failed.append({"schedule_id": schedule.id, "error": exc.detail})
        except Exception as exc:  # pragma: no cover - defensive
            failed.append({"schedule_id": schedule.id, "error": str(exc)[:200]})
        ctx.set_progress(int(((index + 1) / total) * 100), "auto-publish progressing")
    ctx.db.flush()
    return {
        "ok": True,
        "published": len(published),
        "published_ids": published,
        "failed": failed,
        "candidates": len(drafts),
    }


def run_stale_draft_cleanup(ctx: JobContext, job: Job) -> dict[str, Any]:
    payload = job.payload or {}
    older_than_days = max(1, min(3650, int(payload.get("older_than_days") or 14)))
    today = editable_today()
    cutoff = datetime.now(UTC) - timedelta(days=older_than_days)
    current_monday = _monday(today)
    stmt = (
        select(Schedule)
        .where(
            Schedule.status == ScheduleStatus.DRAFT,
            Schedule.created_at < cutoff,
            Schedule.week_start < current_monday,
        )
        .order_by(Schedule.id.asc())
    )
    site_id = payload.get("site_id")
    if site_id is not None:
        stmt = stmt.where(Schedule.site_id == int(site_id))
    drafts = list(ctx.db.scalars(stmt).all())
    deleted_ids: list[int] = []
    for schedule in drafts:
        schedule_id = int(schedule.id)
        before = {
            "id": schedule_id,
            "site_id": schedule.site_id,
            "week_start": schedule.week_start.isoformat(),
            "status": schedule.status.value,
        }
        delete_draft_schedule(ctx.db, schedule)
        write_audit(
            ctx.db,
            action="schedule.delete",
            resource_type="schedule",
            resource_id=schedule_id,
            before=before,
            after={"deleted": True, "trigger": "automation_stale_cleanup"},
            actor_user_id=job.created_by,
            actor_role="system",
            request_id=f"job:{job.id}",
        )
        deleted_ids.append(schedule_id)
    ctx.db.flush()
    return {"ok": True, "deleted": len(deleted_ids), "deleted_ids": deleted_ids}


def run_shift_reminders(ctx: JobContext, job: Job) -> dict[str, Any]:
    payload = job.payload or {}
    days_ahead = max(0, min(30, int(payload.get("days_ahead") or 3)))
    today = editable_today()
    end_date = today + timedelta(days=days_ahead)
    rows = ctx.db.execute(
        select(ScheduleAssignment, Schedule, ShiftTemplate, User)
        .join(Schedule, Schedule.id == ScheduleAssignment.schedule_id)
        .join(
            ShiftTemplate,
            ShiftTemplate.id == ScheduleAssignment.shift_template_id,
        )
        .join(User, User.employee_id == ScheduleAssignment.employee_id)
        .where(
            Schedule.status == ScheduleStatus.PUBLISHED,
            ScheduleAssignment.employee_id.is_not(None),
            ScheduleAssignment.date >= today,
            ScheduleAssignment.date <= end_date,
            User.active.is_(True),
        )
        .order_by(ScheduleAssignment.date.asc(), ScheduleAssignment.id.asc())
    ).all()
    by_user: dict[int, list[dict[str, Any]]] = {}
    for assignment, _schedule, template, user in rows:
        by_user.setdefault(int(user.id), []).append(
            {
                "assignment_id": assignment.id,
                "date": assignment.date.isoformat(),
                "shift": str(template.name or template.code or f"Shift #{template.id}"),
            }
        )
    day_start = datetime.combine(today, time.min, tzinfo=UTC)
    notified = 0
    for user_id, shifts in by_user.items():
        existing = ctx.db.scalar(
            select(Notification.id)
            .where(
                Notification.user_id == user_id,
                Notification.kind == "shift_reminder",
                Notification.created_at >= day_start,
            )
            .limit(1)
        )
        if existing is not None:
            continue
        lines = [f"{s['date']}: {s['shift']}" for s in shifts[:10]]
        body = "Upcoming shifts:\n" + "\n".join(lines)
        if len(shifts) > 10:
            body += f"\n…and {len(shifts) - 10} more"
        notify(
            ctx.db,
            user_id=user_id,
            kind="shift_reminder",
            title="Upcoming shift reminder",
            body=body,
            link="/my-schedule",
            payload={"kind": "shift_reminder", "shifts": shifts},
            send_email=True,
        )
        notified += 1
    ctx.db.flush()
    return {"ok": True, "notified": notified, "assignments": len(rows)}
