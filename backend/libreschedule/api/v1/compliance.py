# SPDX-License-Identifier: Apache-2.0
"""Phase 5 compliance pack and role/permission matrix (Admin only)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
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
from libreschedule.core.permissions import PERMISSIONS
from libreschedule.models import (
    Announcement,
    AuditLog,
    Employee,
    ReportRun,
    Role,
    Schedule,
    ScheduleEditAudit,
    Setting,
    User,
)
from libreschedule.services.schedule_audit import verify_audit_chain
from libreschedule.services.settings import default_for

router = APIRouter(prefix="/admin", tags=["admin-compliance"])


class RoleMatrixRoleOut(BaseModel):
    code: str
    name: str
    description: str | None = None


class PermissionCellOut(BaseModel):
    cell: str
    roles: list[str]


class PermissionMatrixOut(BaseModel):
    roles: list[RoleMatrixRoleOut]
    permissions: list[PermissionCellOut]


@router.get(
    "/permissions/matrix",
    operation_id="permissions_matrix_get",
    response_model=PermissionMatrixOut,
    summary="List roles and permission matrix (Admin)",
    openapi_extra={"x-permission": "roles.read"},
)
def permissions_matrix(
    _ctx: AuthContext = Depends(require_permission("roles.read")),
    db: OrmSession = Depends(get_db),
) -> PermissionMatrixOut:
    role_rows = list(db.scalars(select(Role).order_by(Role.code.asc())).all())
    roles = [
        RoleMatrixRoleOut(
            code=str(r.code),
            name=str(getattr(r, "name", r.code)),
            description=getattr(r, "description", None),
        )
        for r in role_rows
    ]
    permissions = [
        PermissionCellOut(cell=cell, roles=sorted(ALLOWED))
        for cell, ALLOWED in sorted(PERMISSIONS.items())
    ]
    return PermissionMatrixOut(roles=roles, permissions=permissions)


def _count(db: OrmSession, model: Any) -> int:
    return int(db.scalar(select(func.count()).select_from(model)) or 0)


@router.get(
    "/compliance/pack",
    operation_id="compliance_pack_export",
    summary="Download a JSON compliance pack (Admin)",
    openapi_extra={"x-permission": "compliance.export"},
)
def compliance_pack(
    request: Request,
    ctx: AuthContext = Depends(require_permission("compliance.export")),
    db: OrmSession = Depends(get_db),
) -> Response:
    row = db.get(Setting, "compliance")
    compliance_cfg = {**default_for("compliance"), **((row.value or {}) if row else {})}
    audit_rows = list(
        db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(100)).all()
    )
    payload: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "generated_by": {
            "user_id": ctx.user.id,
            "email": ctx.user.email,
            "role": ctx.user.role_code,
        },
        "compliance": compliance_cfg,
        "counts": {
            "users": _count(db, User),
            "employees": _count(db, Employee),
            "schedules": _count(db, Schedule),
            "audit_logs": _count(db, AuditLog),
            "schedule_edit_audits": _count(db, ScheduleEditAudit),
            "report_runs": _count(db, ReportRun),
            "announcements": _count(db, Announcement),
        },
        "schedule_audit_chain": verify_audit_chain(db),
        "recent_audit": [
            {
                "id": a.id,
                "at": a.at.isoformat() if a.at else None,
                "actor_user_id": a.actor_user_id,
                "actor_role": a.actor_role,
                "action": a.action,
                "resource_type": a.resource_type,
                "resource_id": a.resource_id,
                "before": a.before,
                "after": a.after,
                "request_id": a.request_id,
            }
            for a in audit_rows
        ],
    }
    write_audit(
        db,
        action="compliance.pack.export",
        resource_type="compliance_pack",
        resource_id=None,
        before=None,
        after={"counts": payload["counts"], "legal_hold": compliance_cfg.get("legal_hold")},
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return Response(
        content=json.dumps(payload, default=str, indent=2).encode("utf-8"),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="openschedule-compliance-{stamp}.json"'
        },
    )
