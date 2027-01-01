# SPDX-License-Identifier: Apache-2.0
"""ESS/self profile endpoints (B21)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import (
    AuthContext,
    client_ip,
    client_user_agent,
    get_db,
    request_id,
)
from libreschedule.api.v1.deps_rbac import require_csrf, require_permission
from libreschedule.api.v1.schemas import UserOut
from libreschedule.core.audit import write_audit

router = APIRouter(tags=["me"])


class ProfileUpdateIn(BaseModel):
    # Only safe, self-owned display fields. No role/email/employee linkage/active.
    display_name: str | None = Field(default=None, max_length=255)


@router.get(
    "/me/profile",
    operation_id="me_profile_get",
    summary="Get my profile",
    openapi_extra={"x-permission": "profile.read_self"},
)
def me_profile_get(
    ctx: AuthContext = Depends(require_permission("profile.read_self")),
) -> UserOut:
    return UserOut.model_validate(ctx.user)


@router.patch(
    "/me/profile",
    operation_id="me_profile_update",
    summary="Update my profile (self-only, no role escalation)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "profile.update_self"},
)
def me_profile_update(
    payload: ProfileUpdateIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("profile.update_self")),
    db: OrmSession = Depends(get_db),
) -> UserOut:
    user = ctx.user
    before = {"display_name": user.display_name}
    if "display_name" in payload.model_fields_set:
        user.display_name = payload.display_name
    after = {"display_name": user.display_name}
    if before != after:
        write_audit(
            db,
            action="user.update_self",
            resource_type="user",
            resource_id=user.id,
            before=before,
            after=after,
            actor_user_id=user.id,
            actor_role=user.role_code,
            ip=client_ip(req),
            user_agent=client_user_agent(req),
            request_id=request_id(req),
        )
    db.flush()
    db.refresh(user)
    return UserOut.model_validate(user)
