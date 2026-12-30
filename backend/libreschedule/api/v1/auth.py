# SPDX-License-Identifier: Apache-2.0
"""Auth endpoints: login, logout, me, csrf, change-password, token acceptance."""

from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import (
    AuthContext,
    clear_session_cookie,
    client_ip,
    client_user_agent,
    get_db,
    request_id,
    set_session_cookie,
)
from libreschedule.api.v1.deps_rbac import require_csrf, require_permission
from libreschedule.api.v1.schemas import (
    AcceptTokenRequest,
    ChangePasswordRequest,
    CsrfResponse,
    LoginRequest,
    LoginResponse,
    LogoutResponse,
    UserOut,
)
from libreschedule.config import get_settings
from libreschedule.core.audit import write_audit
from libreschedule.core.csrf import csrf_token_hash, generate_csrf_token
from libreschedule.core.rate_limit import (
    FixedWindowRateLimiter,
    compute_lockout,
    is_locked,
)
from libreschedule.core.security import hash_token, verify_password, verify_password_or_dummy
from libreschedule.core.sessions import (
    create_session,
    is_session_expired,
    load_session_by_token,
    revoke_session,
    revoke_user_sessions,
    touch_session,
)
from libreschedule.errors import (
    CODE_ACCOUNT_LOCKED,
    CODE_INVALID_CREDENTIALS,
    CODE_INVALID_TOKEN,
    ProblemError,
)
from libreschedule.models import TokenKind, User, UserToken
from libreschedule.services.auth import set_user_password

router = APIRouter(prefix="/auth", tags=["auth"])

_ip_limiter: FixedWindowRateLimiter | None = None
_account_limiter: FixedWindowRateLimiter | None = None


def _login_limiters() -> tuple[FixedWindowRateLimiter, FixedWindowRateLimiter]:
    global _ip_limiter, _account_limiter
    settings = get_settings()
    if _ip_limiter is None:
        _ip_limiter = FixedWindowRateLimiter(
            settings.login_rate_limit_per_ip, settings.rate_limit_window_seconds
        )
        _account_limiter = FixedWindowRateLimiter(
            settings.login_rate_limit_per_account, settings.rate_limit_window_seconds
        )
    assert _ip_limiter is not None and _account_limiter is not None  # noqa: S101
    return _ip_limiter, _account_limiter


def _retry_after(locked_until: datetime) -> str:
    seconds = max(1, int((locked_until - datetime.now(UTC)).total_seconds()))
    return str(seconds)


@router.post(
    "/login",
    operation_id="auth_login",
    response_model=LoginResponse,
    summary="Email + password sign-in over cookie sessions",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: OrmSession = Depends(get_db),
) -> LoginResponse:
    store_ip = client_ip(request)
    rate_ip = store_ip or "unknown"
    user_agent = client_user_agent(request)
    email_key = str(payload.email).lower()

    ip_limiter, account_limiter = _login_limiters()
    if not ip_limiter.is_allowed(f"ip:{rate_ip}"):
        raise ProblemError(
            status=429,
            code="rate_limited",
            detail="Too many login attempts from this address.",
            headers={"Retry-After": str(ip_limiter.retry_after_seconds(f"ip:{rate_ip}"))},
        )
    if not account_limiter.is_allowed(f"acct:{email_key}"):
        raise ProblemError(
            status=429,
            code="rate_limited",
            detail="Too many login attempts for this account.",
            headers={
                "Retry-After": str(account_limiter.retry_after_seconds(f"acct:{email_key}"))
            },
        )

    user = db.scalars(select(User).where(User.email == str(payload.email))).first()

    if user is None:
        verify_password_or_dummy(payload.password, None)
        write_audit(
            db,
            action="auth.login.failure",
            resource_type="user",
            ip=store_ip,
            user_agent=user_agent,
            request_id=request_id(request),
        )
        db.commit()
        raise ProblemError(
            status=401, code=CODE_INVALID_CREDENTIALS, detail="Invalid email or password."
        )

    if is_locked(user.locked_until):
        assert user.locked_until is not None  # noqa: S101 - is_locked guarantees it
        write_audit(
            db,
            action="auth.login.failure",
            resource_type="user",
            resource_id=user.id,
            actor_user_id=user.id,
            actor_role=user.role_code,
            ip=store_ip,
            user_agent=user_agent,
            request_id=request_id(request),
        )
        db.commit()
        raise ProblemError(
            status=423,
            code=CODE_ACCOUNT_LOCKED,
            detail="Account locked due to repeated failed logins.",
            headers={"Retry-After": _retry_after(user.locked_until)},
        )

    if not user.active or not verify_password(payload.password, user.password_hash):
        if user.active:
            _record_failure(db, user, store_ip, user_agent, request)
        else:
            # Inactive users get the same 401; burn the same verify work.
            verify_password(payload.password, user.password_hash)
            write_audit(
                db,
                action="auth.login.failure",
                resource_type="user",
                resource_id=user.id,
                actor_user_id=user.id,
                actor_role=user.role_code,
                ip=store_ip,
                user_agent=user_agent,
                request_id=request_id(request),
            )
        db.commit()
        raise ProblemError(
            status=401, code=CODE_INVALID_CREDENTIALS, detail="Invalid email or password."
        )

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = datetime.now(UTC)
    session, token = create_session(db, user, ip=store_ip, user_agent=user_agent)
    write_audit(
        db,
        action="auth.login.success",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=user.id,
        actor_role=user.role_code,
        ip=store_ip,
        user_agent=user_agent,
        request_id=request_id(request),
    )
    db.flush()
    set_session_cookie(response, token)
    return LoginResponse(user=UserOut.model_validate(user))


def _record_failure(
    db: OrmSession, user: User, ip: str | None, user_agent: str | None, request: Request
) -> None:
    user.failed_login_attempts += 1
    locked_until = compute_lockout(user.failed_login_attempts)
    if locked_until is not None:
        user.locked_until = locked_until
        write_audit(
            db,
            action="auth.lockout",
            resource_type="user",
            resource_id=user.id,
            actor_user_id=user.id,
            actor_role=user.role_code,
            ip=ip,
            user_agent=user_agent,
            request_id=request_id(request),
        )
    write_audit(
        db,
        action="auth.login.failure",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=user.id,
        actor_role=user.role_code,
        ip=ip,
        user_agent=user_agent,
        request_id=request_id(request),
    )
    db.flush()


@router.post(
    "/logout",
    operation_id="auth_logout",
    response_model=LogoutResponse,
    summary="Revoke the current session",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "auth.logout"},
)
def logout(
    request: Request,
    response: Response,
    ctx: AuthContext = Depends(require_permission("auth.logout")),
    db: OrmSession = Depends(get_db),
) -> LogoutResponse:
    revoke_session(ctx.session)
    write_audit(
        db,
        action="auth.logout",
        resource_type="session",
        resource_id=ctx.session.id,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    clear_session_cookie(response)
    return LogoutResponse(status="ok")


@router.get(
    "/me",
    operation_id="auth_me",
    response_model=UserOut,
    summary="Return the authenticated user",
    openapi_extra={"x-permission": "auth.me"},
)
def me(ctx: AuthContext = Depends(require_permission("auth.me"))) -> UserOut:
    return UserOut.model_validate(ctx.user)


@router.get(
    "/csrf",
    operation_id="auth_csrf",
    response_model=CsrfResponse,
    summary="Issue a CSRF token (session-bound when authenticated, double-submit cookie when not)",
)
def csrf(
    request: Request,
    response: Response,
    db: OrmSession = Depends(get_db),
) -> CsrfResponse:
    # Authenticated path: bind token to the session (existing B02 behavior).
    raw_session = request.cookies.get(get_settings().session_cookie_name)
    if raw_session:
        session = load_session_by_token(db, raw_session)
        if session is not None and not is_session_expired(session) and session.user.active:
            token = generate_csrf_token()
            session.csrf_token_hash = csrf_token_hash(token)
            touch_session(session)
            db.flush()
            return CsrfResponse(csrf_token=token)

    # Unauthenticated path: double-submit cookie for public forms (B03a signup).
    token = generate_csrf_token()
    settings = get_settings()
    secure = urlsplit(settings.base_url).scheme == "https"
    response.set_cookie(
        key="ls_csrf",
        value=token,
        httponly=False,
        samesite="lax",
        secure=secure,
        path="/",
    )
    return CsrfResponse(csrf_token=token)


@router.post(
    "/change-password",
    operation_id="auth_change_password",
    response_model=UserOut,
    summary="Change own password (rotates session, revokes others)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "auth.change_password"},
)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    ctx: AuthContext = Depends(require_permission("auth.change_password")),
    db: OrmSession = Depends(get_db),
) -> UserOut:
    user = ctx.user
    if not verify_password(payload.current_password, user.password_hash):
        raise ProblemError(
            status=401, code=CODE_INVALID_CREDENTIALS, detail="Current password is incorrect."
        )
    set_user_password(user, payload.new_password)
    revoke_user_sessions(db, user.id, except_session_id=ctx.session.id)
    revoke_session(ctx.session)
    session, token = create_session(
        db, user, ip=client_ip(request), user_agent=client_user_agent(request)
    )
    write_audit(
        db,
        action="auth.password_change",
        resource_type="user",
        resource_id=user.id,
        before={"password_hash": True, "must_change_password": True},
        after={"password_hash": True, "must_change_password": False},
        actor_user_id=user.id,
        actor_role=user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    set_session_cookie(response, token)
    return UserOut.model_validate(user)


@router.post(
    "/accept-invite",
    operation_id="auth_accept_invite",
    response_model=LoginResponse,
    summary="Consume an invite token to set a password and start a session",
)
def accept_invite(
    payload: AcceptTokenRequest,
    request: Request,
    response: Response,
    db: OrmSession = Depends(get_db),
) -> LoginResponse:
    return _accept_token(payload, request, response, db, TokenKind.INVITE)


@router.post(
    "/accept-reset",
    operation_id="auth_accept_reset",
    response_model=LoginResponse,
    summary="Consume a reset token to set a password and start a session",
)
def accept_reset(
    payload: AcceptTokenRequest,
    request: Request,
    response: Response,
    db: OrmSession = Depends(get_db),
) -> LoginResponse:
    return _accept_token(payload, request, response, db, TokenKind.RESET)


def _accept_token(
    payload: AcceptTokenRequest,
    request: Request,
    response: Response,
    db: OrmSession,
    kind: TokenKind,
) -> LoginResponse:
    user = _consume_token(db, payload.token, kind)
    if user is None:
        raise ProblemError(
            status=401, code=CODE_INVALID_TOKEN, detail="Invalid, used, or expired token."
        )
    set_user_password(user, payload.password)
    if kind is TokenKind.RESET:
        revoke_user_sessions(db, user.id)
    session, token = create_session(
        db, user, ip=client_ip(request), user_agent=client_user_agent(request)
    )
    write_audit(
        db,
        action="auth.password_change",
        resource_type="user",
        resource_id=user.id,
        before={"password_hash": True},
        after={"password_hash": True},
        actor_user_id=user.id,
        actor_role=user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    set_session_cookie(response, token)
    return LoginResponse(user=UserOut.model_validate(user))


def _consume_token(db: OrmSession, raw_token: str, kind: TokenKind) -> User | None:
    """Atomically mark a token used and return its user, or None if unusable."""
    token_hash = hash_token(raw_token)
    now = datetime.now(UTC)
    result = db.execute(
        update(UserToken)
        .where(
            UserToken.token_hash == token_hash,
            UserToken.kind == kind,
            UserToken.used_at.is_(None),
            UserToken.expires_at > now,
        )
        .values(used_at=now)
        .returning(UserToken.user_id)
    )
    row = result.first()
    if row is None:
        return None
    user = db.get(User, row.user_id)
    return user
