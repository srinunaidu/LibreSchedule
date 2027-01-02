# SPDX-License-Identifier: Apache-2.0
"""Write immutable schedule edit audit records (Admin-only visibility)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.models.schedule import Schedule, ScheduleAssignment
from libreschedule.models.schedule_audit import ScheduleEditAudit

GENESIS_HASH = "0" * 64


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
        "submitted_by": s.submitted_by,
        "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
        "approval_note": s.approval_note,
    }


def _iso_dt(value: datetime) -> str:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC).isoformat()
    return value.astimezone(UTC).isoformat()


def hash_payload(row: ScheduleEditAudit) -> dict[str, Any]:
    return {
        "schedule_id": row.schedule_id,
        "site_id": row.site_id,
        "week_start": row.week_start.isoformat() if row.week_start else None,
        "assignment_id": row.assignment_id,
        "edit_date": row.edit_date.isoformat() if row.edit_date else None,
        "action": row.action,
        "reason": row.reason,
        "before": row.before,
        "after": row.after,
        "actor_user_id": row.actor_user_id,
        "actor_role": row.actor_role,
        "ip": str(row.ip) if row.ip is not None else None,
        "user_agent": row.user_agent,
        "request_id": row.request_id,
        "created_at": _iso_dt(row.created_at),
    }


def compute_entry_hash(prev_hash: str, row: ScheduleEditAudit) -> str:
    canonical = json.dumps(hash_payload(row), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(f"{prev_hash}|{canonical}".encode()).hexdigest()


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
    """Insert one append-only, hash-chained schedule edit audit row."""
    clean_reason = reason.strip()[:1000] if isinstance(reason, str) and reason.strip() else None
    last = db.scalar(select(ScheduleEditAudit).order_by(ScheduleEditAudit.id.desc()).limit(1))
    prev_hash = last.entry_hash if last is not None and last.entry_hash else GENESIS_HASH
    now = datetime.now(UTC)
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
        created_at=now,
        prev_hash=prev_hash,
    )
    row.entry_hash = compute_entry_hash(prev_hash, row)
    db.add(row)
    db.flush()
    return row


def verify_audit_chain(db: OrmSession) -> dict[str, Any]:
    """Recompute the hash chain over all hashed audit rows."""
    rows = list(
        db.scalars(
            select(ScheduleEditAudit)
            .where(ScheduleEditAudit.entry_hash.is_not(None))
            .order_by(ScheduleEditAudit.id.asc())
        ).all()
    )
    total = int(db.scalar(select(func.count()).select_from(ScheduleEditAudit)) or 0)
    expected_prev = GENESIS_HASH
    broken_at_id: int | None = None
    reason: str | None = None
    last_hash = GENESIS_HASH
    for row in rows:
        if row.prev_hash != expected_prev:
            broken_at_id = row.id
            reason = "previous_hash_mismatch"
            break
        expected_hash = compute_entry_hash(row.prev_hash or GENESIS_HASH, row)
        if row.entry_hash != expected_hash:
            broken_at_id = row.id
            reason = "entry_hash_mismatch"
            break
        expected_prev = row.entry_hash
        last_hash = row.entry_hash
    return {
        "valid": broken_at_id is None,
        "total": total,
        "hashed_entries": len(rows),
        "legacy_unhashed": total - len(rows),
        "broken_at_id": broken_at_id,
        "reason": reason,
        "last_hash": last_hash,
        "checked_at": datetime.now(UTC),
    }
