# SPDX-License-Identifier: Apache-2.0
"""Admin-only complete schedule edit audit listing/export."""

from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import (
    AuthContext,
    client_ip,
    client_user_agent,
    get_db,
    request_id,
)
from libreschedule.api.v1.deps_rbac import require_csrf, require_permission
from libreschedule.core.audit import write_audit
from libreschedule.errors import ProblemError
from libreschedule.models import Schedule, ScheduleAssignment, ScheduleEditAudit, User
from libreschedule.models.schedule import ScheduleStatus
from libreschedule.services.schedule import (
    add_assignment,
    delete_assignment,
    ensure_not_past_date,
    update_assignment,
)
from libreschedule.services.schedule_audit import (
    assignment_snapshot,
    record_schedule_edit_audit,
    verify_audit_chain,
)

router = APIRouter(prefix="/admin/schedule-audit", tags=["admin-schedule-audit"])


class ScheduleAuditEntryOut(BaseModel):
    id: int
    created_at: datetime
    schedule_id: int | None = None
    site_id: int | None = None
    week_start: date | None = None
    assignment_id: int | None = None
    edit_date: date | None = None
    action: str
    reason: str | None = None
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    actor_user_id: int | None = None
    actor_role: str | None = None
    actor_email: str | None = None
    ip: str | None = None
    user_agent: str | None = None
    request_id: str | None = None


class ScheduleAuditPageOut(BaseModel):
    items: list[ScheduleAuditEntryOut]
    total: int
    page: int = 1
    page_size: int = 50


class ScheduleAuditVerifyOut(BaseModel):
    valid: bool
    total: int
    hashed_entries: int
    legacy_unhashed: int
    broken_at_id: int | None = None
    reason: str | None = None
    last_hash: str
    checked_at: datetime


class ScheduleAuditRollbackIn(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class ScheduleAuditRollbackOut(BaseModel):
    rolled_back_audit_id: int
    schedule_id: int
    original_action: str
    action: str = "rollback"
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None


def _build_query(
    *,
    schedule_id: int | None,
    site_id: int | None,
    week_start: date | None,
    assignment_id: int | None,
    edit_date_from: date | None,
    edit_date_to: date | None,
    action: str | None,
    actor_user_id: int | None,
    from_at: datetime | None,
    to_at: datetime | None,
) -> Any:
    stmt: Any = select(ScheduleEditAudit, User.email).outerjoin(
        User, ScheduleEditAudit.actor_user_id == User.id
    )
    if schedule_id is not None:
        stmt = stmt.where(ScheduleEditAudit.schedule_id == schedule_id)
    if site_id is not None:
        stmt = stmt.where(ScheduleEditAudit.site_id == site_id)
    if week_start is not None:
        stmt = stmt.where(ScheduleEditAudit.week_start == week_start)
    if assignment_id is not None:
        stmt = stmt.where(ScheduleEditAudit.assignment_id == assignment_id)
    if edit_date_from is not None:
        stmt = stmt.where(ScheduleEditAudit.edit_date >= edit_date_from)
    if edit_date_to is not None:
        stmt = stmt.where(ScheduleEditAudit.edit_date <= edit_date_to)
    if action:
        stmt = stmt.where(ScheduleEditAudit.action == action)
    if actor_user_id is not None:
        stmt = stmt.where(ScheduleEditAudit.actor_user_id == actor_user_id)
    if from_at is not None:
        stmt = stmt.where(ScheduleEditAudit.created_at >= from_at)
    if to_at is not None:
        stmt = stmt.where(ScheduleEditAudit.created_at <= to_at)
    return stmt


def _entry(row: ScheduleEditAudit, actor_email: str | None) -> ScheduleAuditEntryOut:
    return ScheduleAuditEntryOut(
        id=row.id,
        created_at=row.created_at,
        schedule_id=row.schedule_id,
        site_id=row.site_id,
        week_start=row.week_start,
        assignment_id=row.assignment_id,
        edit_date=row.edit_date,
        action=row.action,
        reason=row.reason,
        before=row.before,
        after=row.after,
        actor_user_id=row.actor_user_id,
        actor_role=row.actor_role,
        actor_email=actor_email,
        ip=str(row.ip) if row.ip is not None else None,
        user_agent=row.user_agent,
        request_id=row.request_id,
    )


def _filters(
    *,
    schedule_id: int | None,
    site_id: int | None,
    week_start: date | None,
    assignment_id: int | None,
    edit_date_from: date | None,
    edit_date_to: date | None,
    action: str | None,
    actor_user_id: int | None,
    from_at: datetime | None,
    to_at: datetime | None,
) -> dict[str, Any]:
    return {
        "schedule_id": schedule_id,
        "site_id": site_id,
        "week_start": week_start,
        "assignment_id": assignment_id,
        "edit_date_from": edit_date_from,
        "edit_date_to": edit_date_to,
        "action": action,
        "actor_user_id": actor_user_id,
        "from_at": from_at,
        "to_at": to_at,
    }


@router.get(
    "",
    operation_id="schedule_audit_list",
    response_model=ScheduleAuditPageOut,
    summary="List complete schedule edit audit (Admin only)",
    openapi_extra={"x-permission": "schedule_audit.read"},
)
def schedule_audit_list(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    schedule_id: int | None = None,
    site_id: int | None = None,
    week_start: date | None = None,
    assignment_id: int | None = None,
    edit_date_from: date | None = Query(default=None, alias="edit_date_from"),
    edit_date_to: date | None = Query(default=None, alias="edit_date_to"),
    action: str | None = None,
    actor_user_id: int | None = None,
    from_at: datetime | None = Query(default=None, alias="from"),
    to_at: datetime | None = Query(default=None, alias="to"),
    _ctx: AuthContext = Depends(require_permission("schedule_audit.read")),
    db: OrmSession = Depends(get_db),
) -> ScheduleAuditPageOut:
    stmt = _build_query(
        **_filters(
            schedule_id=schedule_id,
            site_id=site_id,
            week_start=week_start,
            assignment_id=assignment_id,
            edit_date_from=edit_date_from,
            edit_date_to=edit_date_to,
            action=action,
            actor_user_id=actor_user_id,
            from_at=from_at,
            to_at=to_at,
        )
    )
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows: list[tuple[ScheduleEditAudit, str | None]] = list(
        db.execute(
            stmt.order_by(ScheduleEditAudit.created_at.desc(), ScheduleEditAudit.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return ScheduleAuditPageOut(
        items=[_entry(row, email) for row, email in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/export",
    operation_id="schedule_audit_export",
    summary="Export complete schedule edit audit as CSV (Admin only)",
    openapi_extra={"x-permission": "schedule_audit.export"},
)
def schedule_audit_export(
    request: Request,
    schedule_id: int | None = None,
    site_id: int | None = None,
    week_start: date | None = None,
    assignment_id: int | None = None,
    edit_date_from: date | None = None,
    edit_date_to: date | None = None,
    action: str | None = None,
    actor_user_id: int | None = None,
    from_at: datetime | None = Query(default=None, alias="from"),
    to_at: datetime | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_permission("schedule_audit.export")),
    db: OrmSession = Depends(get_db),
) -> Response:
    stmt = _build_query(
        **_filters(
            schedule_id=schedule_id,
            site_id=site_id,
            week_start=week_start,
            assignment_id=assignment_id,
            edit_date_from=edit_date_from,
            edit_date_to=edit_date_to,
            action=action,
            actor_user_id=actor_user_id,
            from_at=from_at,
            to_at=to_at,
        )
    )
    rows: list[tuple[ScheduleEditAudit, str | None]] = list(
        db.execute(stmt.order_by(ScheduleEditAudit.id.desc()).limit(50000)).all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "created_at",
            "schedule_id",
            "site_id",
            "week_start",
            "assignment_id",
            "edit_date",
            "action",
            "actor_user_id",
            "actor_role",
            "actor_email",
            "reason",
            "ip",
            "request_id",
            "before",
            "after",
            "prev_hash",
            "entry_hash",
        ]
    )
    for row, email in rows:
        writer.writerow(
            [
                row.id,
                row.created_at.isoformat() if row.created_at else "",
                row.schedule_id or "",
                row.site_id or "",
                row.week_start.isoformat() if row.week_start else "",
                row.assignment_id or "",
                row.edit_date.isoformat() if row.edit_date else "",
                row.action,
                row.actor_user_id or "",
                row.actor_role or "",
                email or "",
                row.reason or "",
                str(row.ip) if row.ip is not None else "",
                row.request_id or "",
                json.dumps(row.before, sort_keys=True) if row.before is not None else "",
                json.dumps(row.after, sort_keys=True) if row.after is not None else "",
                row.prev_hash or "",
                row.entry_hash or "",
            ]
        )
    write_audit(
        db,
        action="schedule_audit.export",
        resource_type="schedule_audit",
        resource_id=None,
        before=None,
        after={
            "filters": {
                "schedule_id": schedule_id,
                "site_id": site_id,
                "week_start": week_start.isoformat() if week_start else None,
                "action": action,
                "actor_user_id": actor_user_id,
            },
            "rows": len(rows),
        },
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    return Response(
        content=buf.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="schedule-edit-audit.csv"'},
    )


@router.get(
    "/verify",
    operation_id="schedule_audit_verify",
    response_model=ScheduleAuditVerifyOut,
    summary="Verify schedule audit hash chain (Admin only)",
    openapi_extra={"x-permission": "schedule_audit.read"},
)
def schedule_audit_verify(
    _ctx: AuthContext = Depends(require_permission("schedule_audit.read")),
    db: OrmSession = Depends(get_db),
) -> ScheduleAuditVerifyOut:
    return ScheduleAuditVerifyOut.model_validate(verify_audit_chain(db))


def _rollback_meta(
    db: OrmSession,
    *,
    schedule: Schedule,
    entry: ScheduleEditAudit,
    ctx: AuthContext,
    req: Request,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
    edit_date: date | None,
    assignment_id: int | None = None,
    reason: str,
) -> None:
    record_schedule_edit_audit(
        db,
        schedule=schedule,
        action="rollback",
        assignment_id=assignment_id,
        edit_date=edit_date,
        reason=reason,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )
    write_audit(
        db,
        action="schedule.audit.rollback",
        resource_type="schedule_audit",
        resource_id=entry.id,
        before={"audit_action": entry.action, "schedule_id": entry.schedule_id},
        after={"schedule_id": schedule.id, "rollback_action": "rollback"},
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


def _rollback_day(
    db: OrmSession,
    *,
    schedule: Schedule,
    target_date: date,
    snapshots: list[dict[str, Any]],
    actor_user_id: int | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    ensure_not_past_date(target_date)
    existing = list(
        db.scalars(
            select(ScheduleAssignment).where(
                ScheduleAssignment.schedule_id == schedule.id,
                ScheduleAssignment.date == target_date,
            )
        ).all()
    )
    before = [assignment_snapshot(a) for a in existing]
    for a in existing:
        delete_assignment(db, schedule=schedule, assignment=a)
    restored: list[dict[str, Any]] = []
    for snap in snapshots:
        day = date.fromisoformat(str(snap["date"]))
        ensure_not_past_date(day)
        row = add_assignment(
            db,
            schedule=schedule,
            employee_id=snap.get("employee_id"),
            shift_template_id=int(snap["shift_template_id"]),
            day=day,
            source=str(snap.get("source") or "manual"),
            locked=bool(snap.get("locked", False)),
            created_by=actor_user_id,
        )
        restored.append(assignment_snapshot(row))
    return before, restored


@router.post(
    "/{audit_id}/rollback",
    operation_id="schedule_audit_rollback",
    response_model=ScheduleAuditRollbackOut,
    summary="Rollback a schedule edit from its audit snapshot (Admin only)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "schedule_audit.rollback"},
)
def schedule_audit_rollback(
    audit_id: int,
    payload: ScheduleAuditRollbackIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("schedule_audit.rollback")),
    db: OrmSession = Depends(get_db),
) -> ScheduleAuditRollbackOut:
    entry = db.get(ScheduleEditAudit, audit_id)
    if entry is None:
        raise ProblemError(status=404, code="not_found", detail="Schedule audit entry not found.")
    if entry.schedule_id is None:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Audit entry has no schedule to roll back.",
        )
    schedule = db.get(Schedule, entry.schedule_id)
    if schedule is None:
        raise ProblemError(status=404, code="not_found", detail="Schedule not found.")
    if schedule.status != ScheduleStatus.DRAFT:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Only draft schedules can be rolled back.",
        )
    reason = (payload.reason or "").strip() or f"Rollback of audit #{entry.id}"
    before_payload: dict[str, Any] | None = None
    after_payload: dict[str, Any] | None = None
    edit_date: date | None = entry.edit_date

    if entry.action == "assignment.create":
        data = entry.after or {}
        aid = data.get("id") or entry.assignment_id
        assignment = db.get(ScheduleAssignment, int(aid)) if aid else None
        if assignment is None or assignment.schedule_id != schedule.id:
            raise ProblemError(
                status=409,
                code="conflict",
                detail="Assignment no longer exists; cannot roll back create.",
            )
        ensure_not_past_date(assignment.date)
        before_payload = assignment_snapshot(assignment)
        edit_date = assignment.date
        delete_assignment(db, schedule=schedule, assignment=assignment)
        _rollback_meta(
            db,
            schedule=schedule,
            entry=entry,
            ctx=ctx,
            req=req,
            before=before_payload,
            after=None,
            edit_date=edit_date,
            reason=reason,
        )
    elif entry.action == "assignment.update":
        data = entry.before or {}
        assignment = (
            db.get(ScheduleAssignment, entry.assignment_id)
            if entry.assignment_id is not None
            else None
        )
        if assignment is None or assignment.schedule_id != schedule.id:
            raise ProblemError(
                status=409,
                code="conflict",
                detail="Assignment no longer exists; cannot roll back update.",
            )
        if not data or data.get("date") is None:
            raise ProblemError(
                status=409, code="conflict", detail="Audit entry has no before snapshot."
            )
        ensure_not_past_date(assignment.date)
        target_date = date.fromisoformat(str(data["date"]))
        ensure_not_past_date(target_date)
        before_payload = assignment_snapshot(assignment)
        updated = update_assignment(
            db,
            schedule=schedule,
            assignment=assignment,
            employee_id=data.get("employee_id"),
            shift_template_id=int(data["shift_template_id"]),
            day=target_date,
            locked=bool(data.get("locked", False)),
        )
        after_payload = assignment_snapshot(updated)
        edit_date = updated.date
        _rollback_meta(
            db,
            schedule=schedule,
            entry=entry,
            ctx=ctx,
            req=req,
            before=before_payload,
            after=after_payload,
            edit_date=edit_date,
            assignment_id=updated.id,
            reason=reason,
        )
    elif entry.action == "assignment.delete":
        data = entry.before or {}
        if not data or data.get("date") is None:
            raise ProblemError(
                status=409, code="conflict", detail="Audit entry has no before snapshot."
            )
        target_date = date.fromisoformat(str(data["date"]))
        ensure_not_past_date(target_date)
        created = add_assignment(
            db,
            schedule=schedule,
            employee_id=data.get("employee_id"),
            shift_template_id=int(data["shift_template_id"]),
            day=target_date,
            source=str(data.get("source") or "manual"),
            locked=bool(data.get("locked", False)),
            created_by=ctx.user.id,
        )
        after_payload = assignment_snapshot(created)
        edit_date = created.date
        _rollback_meta(
            db,
            schedule=schedule,
            entry=entry,
            ctx=ctx,
            req=req,
            before=None,
            after=after_payload,
            edit_date=edit_date,
            assignment_id=created.id,
            reason=reason,
        )
    elif entry.action in {"bulk.copy_day", "bulk.clear_day"}:
        data = entry.before or {}
        target_raw = data.get("target_date") or (entry.after or {}).get("target_date")
        if not target_raw:
            raise ProblemError(
                status=409, code="conflict", detail="Audit entry has no target day snapshot."
            )
        target_date = date.fromisoformat(str(target_raw))
        before_rows, restored = _rollback_day(
            db,
            schedule=schedule,
            target_date=target_date,
            snapshots=list(data.get("assignments") or []),
            actor_user_id=ctx.user.id,
        )
        before_payload = {"target_date": target_date.isoformat(), "assignments": before_rows}
        after_payload = {"target_date": target_date.isoformat(), "assignments": restored}
        edit_date = target_date
        _rollback_meta(
            db,
            schedule=schedule,
            entry=entry,
            ctx=ctx,
            req=req,
            before=before_payload,
            after=after_payload,
            edit_date=edit_date,
            reason=reason,
        )
    else:
        raise ProblemError(
            status=409,
            code="rollback_not_supported",
            detail=f"Rollback is not supported for action '{entry.action}'.",
        )

    db.flush()
    return ScheduleAuditRollbackOut(
        rolled_back_audit_id=entry.id,
        schedule_id=schedule.id,
        original_action=entry.action,
        before=before_payload,
        after=after_payload,
    )
