# SPDX-License-Identifier: Apache-2.0
"""User administration endpoints (Admin-only)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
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
from libreschedule.api.v1.schemas import (
    BulkUserActionRequest,
    CreateUserRequest,
    IssuedTokenResponse,
    UpdateUserRequest,
    UserOut,
    UserPage,
)
from libreschedule.config import get_settings
from libreschedule.core.audit import write_audit
from libreschedule.core.pagination import page_response, parse_pagination
from libreschedule.core.permissions import permission_allowed
from libreschedule.core.security import generate_token, hash_password, hash_token
from libreschedule.core.sessions import revoke_user_sessions
from libreschedule.errors import CODE_EMAIL_EXISTS, ProblemError
from libreschedule.models import Employee, Role, TokenKind, User, UserToken
from libreschedule.services import manager_scope
from libreschedule.services.auth import issue_user_token
from libreschedule.services.users import last_admin_guard_violation, public_snapshot

router = APIRouter(prefix="/users", tags=["users"])


def _get_user_or_404(db: OrmSession, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise ProblemError(status=404, code="not_found", detail="User not found.")
    return user


def _require_role(db: OrmSession, role_code: str) -> None:
    if db.get(Role, role_code) is None:
        raise ProblemError(status=422, code="validation_error", detail=f"Unknown role: {role_code}")


def _validate_employee_link(
    db: OrmSession, *, employee_id: int | None, user_id: int | None = None
) -> None:
    if employee_id is None:
        return
    if db.get(Employee, employee_id) is None:
        raise ProblemError(status=422, code="validation_error", detail="Unknown employee_id.")
    existing = db.scalar(
        select(User).where(User.employee_id == employee_id, User.id != (user_id or -1))
    )
    if existing is not None:
        raise ProblemError(
            status=409, code="conflict", detail="This employee is already linked to another user."
        )


def _other_active_admins(db: OrmSession, user: User) -> int:
    stmt = (
        select(func.count())
        .select_from(User)
        .where(User.role_code == "admin", User.active.is_(True), User.id != user.id)
    )
    return int(db.scalar(stmt) or 0)


def _token_expiry(db: OrmSession, raw_token: str) -> datetime:
    value = db.scalar(
        select(UserToken.expires_at).where(UserToken.token_hash == hash_token(raw_token))
    )
    assert value is not None  # noqa: S101 - the token was just inserted above
    return value


@router.get(
    "",
    operation_id="users_list",
    response_model=UserPage,
    summary="List users (paginated)",
    openapi_extra={"x-permission": "users.read"},
)
def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _ctx: AuthContext = Depends(require_permission("users.read")),
    db: OrmSession = Depends(get_db),
) -> UserPage:
    paging = parse_pagination(page=page, page_size=page_size)
    total = int(db.scalar(select(func.count()).select_from(User)) or 0)
    users = list(
        db.scalars(
            select(User).order_by(User.id).offset(paging.offset).limit(paging.page_size)
        ).all()
    )
    return UserPage(**page_response([UserOut.model_validate(u) for u in users], total, paging))


@router.post(
    "",
    operation_id="users_create",
    response_model=UserOut,
    status_code=201,
    summary="Create a user",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "users.create"},
)
def create_user(
    payload: CreateUserRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission("users.create")),
    db: OrmSession = Depends(get_db),
) -> UserOut:
    _require_role(db, payload.role_code)
    _validate_employee_link(db, employee_id=payload.employee_id)
    existing = db.scalars(select(User).where(User.email == str(payload.email))).first()
    if existing is not None:
        raise ProblemError(
            status=409, code=CODE_EMAIL_EXISTS, detail="A user with this email already exists."
        )
    user = User(
        email=str(payload.email),
        display_name=payload.display_name,
        role_code=payload.role_code,
        employee_id=payload.employee_id,
        # Unverifiable placeholder when no password is supplied; the invite/reset
        # token flow sets the real password. Otherwise force change at first login.
        password_hash=(
            hash_password(payload.password) if payload.password else hash_password(generate_token())
        ),
        active=True,
        must_change_password=True,
    )
    db.add(user)
    db.flush()
    write_audit(
        db,
        action="user.create",
        resource_type="user",
        resource_id=user.id,
        after=public_snapshot(user),
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    return UserOut.model_validate(user)


@router.post(
    "/bulk-actions",
    operation_id="users_bulk_actions",
    summary="Apply a bulk action to users (Admin)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "users.update"},
)
def bulk_user_actions(
    payload: BulkUserActionRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission("users.update")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    if payload.action == "set_role":
        if not payload.role_code:
            raise ProblemError(
                status=422, code="validation_error", detail="role_code is required for set_role."
            )
        _require_role(db, payload.role_code)
    results: list[dict[str, Any]] = []
    seen: set[int] = set()
    for uid in payload.user_ids:
        if uid in seen:
            continue
        seen.add(uid)
        user = db.get(User, uid)
        if user is None:
            results.append({"user_id": uid, "ok": False, "error": "not_found"})
            continue
        before = public_snapshot(user)
        if payload.action in {"activate", "deactivate"}:
            new_active = payload.action == "activate"
            if not new_active and last_admin_guard_violation(
                target_role=user.role_code,
                target_active=user.active,
                new_role=None,
                new_active=False,
                other_active_admins=_other_active_admins(db, user),
            ):
                results.append({"user_id": uid, "ok": False, "error": "last_admin"})
                continue
            user.active = new_active
            if not new_active:
                revoke_user_sessions(db, user.id)
            audit_action = "user.disable" if not new_active else "user.update"
        else:
            assert payload.role_code is not None
            if last_admin_guard_violation(
                target_role=user.role_code,
                target_active=user.active,
                new_role=payload.role_code,
                new_active=None,
                other_active_admins=_other_active_admins(db, user),
            ):
                results.append({"user_id": uid, "ok": False, "error": "last_admin"})
                continue
            user.role_code = payload.role_code
            audit_action = "user.update"
        db.flush()
        write_audit(
            db,
            action=audit_action,
            resource_type="user",
            resource_id=user.id,
            before=before,
            after=public_snapshot(user),
            actor_user_id=ctx.user.id,
            actor_role=ctx.user.role_code,
            ip=client_ip(request),
            user_agent=client_user_agent(request),
            request_id=request_id(request),
        )
        results.append({"user_id": uid, "ok": True, "error": None})
    db.flush()
    return {"action": payload.action, "results": results}


class ManagerScopeIn(BaseModel):
    site_ids: list[int] = Field(default_factory=list, max_length=200)
    team_ids: list[int] = Field(default_factory=list, max_length=500)


class ManagerScopeOut(BaseModel):
    user_id: int
    site_ids: list[int]
    team_ids: list[int]


@router.get(
    "/{user_id}/scopes",
    operation_id="users_scopes_get",
    response_model=ManagerScopeOut,
    summary="Get manager site/team scopes (Admin)",
    openapi_extra={"x-permission": "users.scopes"},
)
def get_manager_scopes(
    user_id: int,
    _ctx: AuthContext = Depends(require_permission("users.scopes")),
    db: OrmSession = Depends(get_db),
) -> ManagerScopeOut:
    user = _get_user_or_404(db, user_id)
    site_ids, team_ids = manager_scope.get_user_scopes(db, user.id)
    return ManagerScopeOut(user_id=user.id, site_ids=site_ids, team_ids=team_ids)


@router.put(
    "/{user_id}/scopes",
    operation_id="users_scopes_update",
    response_model=ManagerScopeOut,
    summary="Set manager site/team scopes (Admin)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "users.scopes"},
)
def update_manager_scopes(
    user_id: int,
    payload: ManagerScopeIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("users.scopes")),
    db: OrmSession = Depends(get_db),
) -> ManagerScopeOut:
    user = _get_user_or_404(db, user_id)
    before_sites, before_teams = manager_scope.get_user_scopes(db, user.id)
    site_ids, team_ids = manager_scope.set_user_scopes(
        db, user_id=user.id, site_ids=payload.site_ids, team_ids=payload.team_ids
    )
    write_audit(
        db,
        action="user.scopes.update",
        resource_type="user",
        resource_id=user.id,
        before={"site_ids": before_sites, "team_ids": before_teams},
        after={"site_ids": site_ids, "team_ids": team_ids},
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    return ManagerScopeOut(user_id=user.id, site_ids=site_ids, team_ids=team_ids)


@router.get(
    "/{user_id}",
    operation_id="users_get",
    response_model=UserOut,
    summary="Get a single user",
    openapi_extra={"x-permission": "users.read"},
)
def get_user(
    user_id: int,
    _ctx: AuthContext = Depends(require_permission("users.read")),
    db: OrmSession = Depends(get_db),
) -> UserOut:
    return UserOut.model_validate(_get_user_or_404(db, user_id))


@router.patch(
    "/{user_id}",
    operation_id="users_update",
    response_model=UserOut,
    summary="Update a user (role, activation, display name)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "users.update"},
)
def update_user(
    user_id: int,
    payload: UpdateUserRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission("users.update")),
    db: OrmSession = Depends(get_db),
) -> UserOut:
    user = _get_user_or_404(db, user_id)
    before = public_snapshot(user)

    new_role = payload.role_code
    if new_role is not None and new_role != user.role_code:
        _require_role(db, new_role)
        if not permission_allowed(ctx.user.role_code, "users.update.role"):
            raise ProblemError(
                status=403, code="forbidden", detail="Not permitted to change roles."
            )

    if last_admin_guard_violation(
        target_role=user.role_code,
        target_active=user.active,
        new_role=payload.role_code,
        new_active=payload.active,
        other_active_admins=_other_active_admins(db, user),
    ):
        raise ProblemError(
            status=409,
            code="conflict",
            detail="Cannot deactivate or demote the last active administrator.",
        )

    if payload.display_name is not None:
        user.display_name = payload.display_name
    if new_role is not None:
        user.role_code = new_role
    if "employee_id" in payload.model_fields_set:
        _validate_employee_link(db, employee_id=payload.employee_id, user_id=user.id)
        user.employee_id = payload.employee_id
    deactivated = False
    if payload.active is not None and payload.active is not user.active:
        user.active = payload.active
        deactivated = not payload.active

    db.flush()

    action = "user.disable" if deactivated else "user.update"
    if deactivated:
        revoke_user_sessions(db, user.id)
    write_audit(
        db,
        action=action,
        resource_type="user",
        resource_id=user.id,
        before=before,
        after=public_snapshot(user),
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    return UserOut.model_validate(user)


@router.post(
    "/{user_id}/reset-password",
    operation_id="users_reset_password",
    response_model=IssuedTokenResponse,
    summary="Issue a one-time password reset token",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "users.reset"},
)
def reset_password(
    user_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("users.reset")),
    db: OrmSession = Depends(get_db),
) -> IssuedTokenResponse:
    user = _get_user_or_404(db, user_id)
    settings = get_settings()
    token = issue_user_token(db, user, TokenKind.RESET, settings.reset_token_ttl_hours)
    write_audit(
        db,
        action="user.reset",
        resource_type="user",
        resource_id=user.id,
        before=public_snapshot(user),
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    return IssuedTokenResponse(token=token, expires_at=_token_expiry(db, token))


@router.post(
    "/{user_id}/invite",
    operation_id="users_invite",
    response_model=IssuedTokenResponse,
    summary="Issue a one-time invite token",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "users.invite"},
)
def invite_user(
    user_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("users.invite")),
    db: OrmSession = Depends(get_db),
) -> IssuedTokenResponse:
    user = _get_user_or_404(db, user_id)
    settings = get_settings()
    token = issue_user_token(db, user, TokenKind.INVITE, settings.invite_token_ttl_hours)
    write_audit(
        db,
        action="user.invite",
        resource_type="user",
        resource_id=user.id,
        before=public_snapshot(user),
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    return IssuedTokenResponse(token=token, expires_at=_token_expiry(db, token))
