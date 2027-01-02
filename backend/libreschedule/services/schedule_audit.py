# SPDX-License-Identifier: Apache-2.0
"""Write immutable schedule edit audit records (Admin-only visibility)."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.orm import Session as OrmSession

from libreschedule.models.schedule import Schedule, ScheduleAssignment
from libreschedule.models.schedule_audit import ScheduleEditAudit


def assignment_snapshot(a: ScheduleAssignment) -> dict[str, Any]:
    return {
        "id": a.id,
        "schedule_id": a.schedule_id,
        "employee_id": a.employee_id,
        "shift_template_id": a.shift_template_id,
        "date": a.date.isoformat(),
        "locked": bool(a.locked),
        "source": a.source,
    }


def schedule_snapshot(s: Schedule) -> dict[str, Any]:
    return {
        "id": s.id,
        "site_id": s.site_id,
        "week_start": s.week_start.isoformat(),
        "version": s.version,
        "status": s.status.value if hasattr(s.status, "value") else str(s.status),
        "notes": s.notes,
    }


def record_schedule_edit_audit(
    db: OrmSession,
    *,
    schedule: Schedule | None,
    action: str,
    actor_user_id: int | None,
    actor_role: str | None,
    schedule_id: int | None = None,
    site_id: int | None = None,
    week_start: date | None = None,
    assignment_id: int | None = None,
    edit_date: date | None = None,
    reason: str | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
) -> ScheduleEditAudit:
    """Insert one append-only schedule edit audit row. Caller owns the transaction."""
    clean_reason = reason.strip()[:1000] if isinstance(reason, str) and reason.strip() else None
    row = ScheduleEditAudit(
        schedule_id=schedule.id if schedule is not None else schedule_id,
        site_id=schedule.site_id if schedule is not None else site_id,
        week_start=schedule.week_start if schedule is not None else week_start,
        assignment_id=assignment_id,
        edit_date=edit_date,
        action=action[:200],
        reason=clean_reason,
        before=before,
        after=after,
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        ip=ip,
        user_agent=user_agent[:1000] if user_agent else None,
        request_id=request_id,
    )
    db.add(row)
    db.flush()
    return row
