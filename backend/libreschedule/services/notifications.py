# SPDX-License-Identifier: Apache-2.0
"""In-app notification service (B21 / foundation §4, AC-21).

Owner-scoped rows only. Hooks must never roll back the triggering domain
transaction; callers wrap hook entry points in try/except and log failures.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.models.auth import User
from libreschedule.models.notification import Notification
from libreschedule.models.schedule import Schedule, ScheduleAssignment

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(UTC)


def notify(
    db: OrmSession,
    *,
    user_id: int,
    kind: str,
    title: str | None,
    body: str | None,
    link: str | None,
    payload: dict[str, Any] | None = None,
    send_email: bool = False,
) -> Notification:
    row = Notification(
        user_id=user_id,
        kind=kind,
        title=title,
        body=body,
        link=link,
        payload=payload,
        created_at=utcnow(),
    )
    db.add(row)
    db.flush()
    if send_email:
        send_notification_email_for_user(
            db,
            user_id=user_id,
            subject=title or "OpenSchedule update",
            body=body or "",
            link=link,
        )
    return row


def send_notification_email_for_user(
    db: OrmSession,
    *,
    user_id: int,
    subject: str,
    body: str,
    link: str | None = None,
) -> bool:
    """Best-effort email copy of a notification; never raises."""
    try:
        from libreschedule.core.mailer import send_notification_email

        user = db.get(User, user_id)
        if user is None or not user.active or not user.email:
            return False
        result = send_notification_email(
            to_email=str(user.email),
            subject=subject,
            body=body,
            link=link,
        )
        return bool(getattr(result, "ok", False))
    except Exception:
        logger.exception("notification_email_failed user_id=%s", user_id)
        return False


def _employee_user_ids(db: OrmSession, employee_ids: set[int]) -> dict[int, int]:
    if not employee_ids:
        return {}
    rows = db.execute(
        select(User.employee_id, User.id).where(
            User.employee_id.in_(employee_ids),
            User.active.is_(True),
        )
    ).all()
    out: dict[int, int] = {}
    for emp_id, user_id in rows:
        if emp_id is not None and user_id is not None:
            out[int(emp_id)] = int(user_id)
    return out


def _assignment_map(db: OrmSession, *, schedule_id: int) -> dict[int, list[tuple[str, int]]]:
    """Return employee_id -> sorted list of (date_iso, shift_template_id)."""
    rows = db.scalars(
        select(ScheduleAssignment).where(ScheduleAssignment.schedule_id == schedule_id)
    ).all()
    out: dict[int, list[tuple[str, int]]] = {}
    for a in rows:
        if a.employee_id is None:
            continue
        out.setdefault(int(a.employee_id), []).append(
            (a.date.isoformat(), int(a.shift_template_id))
        )
    for v in out.values():
        v.sort()
    return out


def notify_schedule_published(
    db: OrmSession, *, schedule: Schedule, prior_published: Schedule | None
) -> list[Notification]:
    """Create notifications for employees affected by a publish.

    - First publish (no prior): notify all employees with assignments in the new schedule.
    - Republish (prior exists): notify employees whose assignment set differs vs prior.
    Never raises; logs and returns what it created.
    """
    created: list[Notification] = []
    try:
        new_map = _assignment_map(db, schedule_id=schedule.id)
        old_map = (
            _assignment_map(db, schedule_id=prior_published.id)
            if prior_published is not None
            else {}
        )

        affected: dict[int, str] = {}  # employee_id -> kind
        if prior_published is None:
            for emp_id in new_map:
                affected[emp_id] = "schedule_published"
        else:
            all_emp_ids = set(new_map) | set(old_map)
            for emp_id in all_emp_ids:
                old_rows = old_map.get(emp_id, [])
                new_rows = new_map.get(emp_id, [])
                if old_rows != new_rows:
                    affected[emp_id] = "schedule_changed"

        if not affected:
            return []

        user_map = _employee_user_ids(db, set(affected))
        for emp_id, kind in affected.items():
            user_id = user_map.get(emp_id)
            if user_id is None:
                continue
            is_change = kind == "schedule_changed"
            old_rows = old_map.get(emp_id, [])
            new_rows = new_map.get(emp_id, [])
            if is_change:
                title = "Schedule updated"
                body = (
                    f"Your published schedule for week of {schedule.week_start.isoformat()} "
                    f"was updated. Review your latest shifts."
                )
            else:
                title = "Schedule published"
                body = (
                    f"Your schedule for week of {schedule.week_start.isoformat()} "
                    f"has been published."
                )
            payload = {
                "kind": kind,
                "schedule_id": schedule.id,
                "prior_schedule_id": prior_published.id if prior_published else None,
                "site_id": schedule.site_id,
                "week_start": schedule.week_start.isoformat(),
                "employee_id": emp_id,
                "old_assignments": [{"date": d, "shift_template_id": s} for d, s in old_rows]
                if is_change
                else [],
                "new_assignments": [{"date": d, "shift_template_id": s} for d, s in new_rows],
            }
            created.append(
                notify(
                    db,
                    user_id=user_id,
                    kind=kind,
                    title=title,
                    body=body,
                    link="/my-schedule",
                    payload=payload,
                    send_email=True,
                )
            )
        db.flush()
    except Exception:
        logger.exception("schedule publish notification hook failed (schedule_id=%s)", schedule.id)
    return created
