# SPDX-License-Identifier: Apache-2.0
"""Role-shaped dashboard endpoint (B25)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import AuthContext, get_db
from libreschedule.api.v1.deps_rbac import require_permission
from libreschedule.services.dashboard import build_dashboard

router = APIRouter(tags=["dashboard"])


class DashboardOut(BaseModel):
    role: str
    generated_at: datetime
    redirect: str | None = None
    checklist: list[dict[str, Any]] = Field(default_factory=list)
    system: dict[str, Any] = Field(default_factory=dict)
    update: dict[str, Any] = Field(default_factory=dict)
    counts: dict[str, Any] = Field(default_factory=dict)
    drafts: list[dict[str, Any]] = Field(default_factory=list)
    approvals: dict[str, Any] = Field(default_factory=dict)
    shortages: dict[str, Any] = Field(default_factory=dict)
    alerts: dict[str, Any] = Field(default_factory=dict)


@router.get(
    "/dashboard",
    operation_id="dashboard_get",
    response_model=DashboardOut,
    summary="Role-shaped dashboard summary",
    openapi_extra={"x-permission": "dashboard.read"},
)
def dashboard_get(
    ctx: AuthContext = Depends(require_permission("dashboard.read")),
    db: OrmSession = Depends(get_db),
) -> DashboardOut:
    payload = build_dashboard(db, user=ctx.user)
    payload.setdefault("generated_at", datetime.now(UTC))
    return DashboardOut.model_validate(payload)
