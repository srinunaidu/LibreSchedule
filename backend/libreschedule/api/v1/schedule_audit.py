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
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import (
    AuthContext,
    client_ip,
    client_user_agent,
    get_db,
    request_id,
)
from libreschedule.api.v1.deps_rbac import require_permission
from libreschedule.core.audit import write_audit
from libreschedule.models import ScheduleEditAudit, User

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
