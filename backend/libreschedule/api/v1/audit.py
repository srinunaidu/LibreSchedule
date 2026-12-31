# SPDX-License-Identifier: Apache-2.0
"""Audit log listing/export endpoints (append-only; no update/delete)."""

from __future__ import annotations

from datetime import datetime
from io import StringIO
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import AuthContext, get_db
from libreschedule.api.v1.deps_rbac import require_permission
from libreschedule.api.v1.schemas import AuditEntry, AuditPage
from libreschedule.core.pagination import page_response, parse_pagination
from libreschedule.core.permissions import ADMIN, ANALYST_AUDIT_ACTION_PREFIXES
from libreschedule.models import AuditLog

router = APIRouter(prefix="/audit", tags=["audit"])


def _build_query(
    *,
    role: str,
    actor_user_id: int | None,
    action: str | None,
    resource_type: str | None,
    resource_id: int | None,
    from_at: datetime | None,
    to_at: datetime | None,
) -> Select[Any]:
    stmt = select(AuditLog)
    # Analyst scope: workforce/schedule/import/forecast actions only (foundation §5).
    if role != ADMIN:
        stmt = stmt.where(
            or_(*[AuditLog.action.like(f"{prefix}%") for prefix in ANALYST_AUDIT_ACTION_PREFIXES])
        )
    if actor_user_id is not None:
        stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
    if action is not None:
        stmt = stmt.where(AuditLog.action == action)
    if resource_type is not None:
        stmt = stmt.where(AuditLog.resource_type == resource_type)
    if resource_id is not None:
        stmt = stmt.where(AuditLog.resource_id == resource_id)
    if from_at is not None:
        stmt = stmt.where(AuditLog.at >= from_at)
    if to_at is not None:
        stmt = stmt.where(AuditLog.at <= to_at)
    return stmt


def _base_filters(
    actor_user_id: int | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    resource_id: int | None = None,
    from_at: datetime | None = None,
    to_at: datetime | None = None,
) -> dict[str, Any]:
    return {
        "actor_user_id": actor_user_id,
        "action": action,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "from_at": from_at,
        "to_at": to_at,
    }


@router.get(
    "",
    operation_id="audit_list",
    response_model=AuditPage,
    summary="List audit events (paginated, filterable)",
    openapi_extra={"x-permission": "audit.read"},
)
def list_audit(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    actor_user_id: int | None = Query(default=None),
    action: str | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    resource_id: int | None = Query(default=None),
    from_at: datetime | None = Query(default=None, alias="from"),
    to_at: datetime | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_permission("audit.read")),
    db: OrmSession = Depends(get_db),
) -> AuditPage:
    paging = parse_pagination(page=page, page_size=page_size)
    stmt = _build_query(
        role=ctx.user.role_code,
        **_base_filters(actor_user_id, action, resource_type, resource_id, from_at, to_at),
    )
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(AuditLog.id.desc()).offset(paging.offset).limit(paging.page_size)
        ).all()
    )
    return AuditPage(
        **page_response([AuditEntry.model_validate(r) for r in rows], total, paging)
    )


@router.get(
    "/export",
    operation_id="audit_export",
    summary="Export audit events as CSV (Admin only)",
    openapi_extra={"x-permission": "audit.export"},
)
def export_audit(
    actor_user_id: int | None = Query(default=None),
    action: str | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    resource_id: int | None = Query(default=None),
    from_at: datetime | None = Query(default=None, alias="from"),
    to_at: datetime | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_permission("audit.export")),
    db: OrmSession = Depends(get_db),
) -> Response:
    stmt = _build_query(
        role=ctx.user.role_code,
        **_base_filters(actor_user_id, action, resource_type, resource_id, from_at, to_at),
    )
    rows = list(db.scalars(stmt.order_by(AuditLog.id.desc()).limit(10000)).all())
    buffer = StringIO()
    buffer.write("id,at,actor_user_id,actor_role,action,resource_type,resource_id,ip,request_id\n")
    for row in rows:
        at = row.at.isoformat() if row.at else ""
        buffer.write(
            f"{row.id},{at},{row.actor_user_id or ''},{row.actor_role or ''},"
            f"{row.action},{row.resource_type},{row.resource_id or ''},{row.ip or ''},"
            f"{row.request_id or ''}\n"
        )
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="audit.csv"'},
    )
