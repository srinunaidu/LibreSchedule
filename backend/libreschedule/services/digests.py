# SPDX-License-Identifier: Apache-2.0
"""Daily/weekly schedule digest notifications (Phase 2)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.models.auth import User
from libreschedule.models.notification import Notification
from libreschedule.models.org import ShiftTemplate
from libreschedule.models.schedule import Schedule, ScheduleAssignment, ScheduleStatus
from libreschedule.models.swap import SwapRequest, SwapStatus
from libreschedule.models.workforce import Employee
from libreschedule.services.notifications import notify


def utc_today() -> date:
    return datetime.now(UTC).date()


def run_digest(
    db: OrmSession,
    *,
    period: str = "daily",
    user_ids: list[int] | None = None,
    actor_user_id: int | None = None,
) -> dict[str, Any]:
    """Create in-app + email digests for active employee-linked users."""
    _ = actor_user_id
    if period not in {"daily", "weekly"}:
        raise ValueError("period must be 'daily' or 'weekly'")
    today = utc_today()
    horizon_days = 7 if period == "daily" else 14
    end_date = today + timedelta(days=horizon_days)

    stmt = select(User).where(User.active.is_(True), User.employee_id.is_not(None))
    if user_ids:
        stmt = stmt.where(User.id.in_(user_ids))
    users = list(db.scalars(stmt.order_by(User.id.asc())).all())
    template_names = {
        int(row.id): str(row.name or row.code or f"Shift #{row.id}")
        for row in db.scalars(select(ShiftTemplate)).all()
    }
    notified = 0
    skipped = 0
    total_shifts = 0
    for user in users:
        if user.employee_id is None:
            continue
        emp = db.get(Employee, int(user.employee_id))
        if emp is None or emp.archived_at is not None:
            skipped += 1
            continue
        assignment_rows = db.execute(
            select(ScheduleAssignment, Schedule)
            .join(Schedule, Schedule.id == ScheduleAssignment.schedule_id)
            .where(
                ScheduleAssignment.employee_id == emp.id,
                Schedule.status == ScheduleStatus.PUBLISHED,
                ScheduleAssignment.date >= today,
                ScheduleAssignment.date <= end_date,
            )
            .order_by(ScheduleAssignment.date.asc(), ScheduleAssignment.id.asc())
        ).all()
        shifts = [
            {
                "date": a.date.isoformat(),
                "assignment_id": a.id,
                "schedule_id": s.id,
                "shift_template_id": a.shift_template_id,
                "shift_template_name": template_names.get(
                    int(a.shift_template_id), f"Shift #{a.shift_template_id}"
                ),
            }
            for a, s in assignment_rows
        ]
        pending_swaps = int(
            db.scalar(
                select(func.count())
                .select_from(SwapRequest)
                .where(
                    or_(
                        SwapRequest.requester_employee_id == emp.id,
                        SwapRequest.target_employee_id == emp.id,
                    ),
                    SwapRequest.status.in_([SwapStatus.OPEN, SwapStatus.PENDING_APPROVAL]),
                )
            )
            or 0
        )
        unread = int(
            db.scalar(
                select(func.count())
                .select_from(Notification)
                .where(Notification.user_id == user.id, Notification.read_at.is_(None))
            )
            or 0
        )
        if not shifts and pending_swaps == 0:
            skipped += 1
            continue
        period_label = "Daily" if period == "daily" else "Weekly"
        title = f"{period_label} schedule digest"
        lines: list[str] = []
        if shifts:
            lines.append(f"{len(shifts)} upcoming published shift(s):")
            for s in shifts[:10]:
                lines.append(f"- {s['date']}: {s['shift_template_name']}")
            if len(shifts) > 10:
                lines.append(f"- …and {len(shifts) - 10} more")
        if pending_swaps:
            lines.append(f"{pending_swaps} open/pending swap request(s).")
        body = " ".join(lines) if len(lines) == 1 else "\n".join(lines)
        payload = {
            "kind": f"digest_{period}",
            "period": period,
            "window_start": today.isoformat(),
            "window_end": end_date.isoformat(),
            "shifts": shifts,
            "pending_swaps": pending_swaps,
            "unread_notifications": unread,
        }
        notify(
            db,
            user_id=user.id,
            kind=f"digest_{period}",
            title=title,
            body=body,
            link="/my-schedule",
            payload=payload,
            send_email=True,
        )
        notified += 1
        total_shifts += len(shifts)
    db.flush()
    return {
        "period": period,
        "users_notified": notified,
        "users_skipped": skipped,
        "shifts_included": total_shifts,
    }
