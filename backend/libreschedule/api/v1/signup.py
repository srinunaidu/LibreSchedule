# SPDX-License-Identifier: Apache-2.0
"""Public signup and admin signup-request review endpoints (B03a)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import (
    AuthContext,
    client_ip,
    client_user_agent,
    get_db,
)
from libreschedule.api.v1.deps_auth import request_id as req_id
from libreschedule.api.v1.deps_rbac import require_csrf, require_permission, require_public_csrf
from libreschedule.api.v1.schemas import (
    SignupApproveRequest,
    SignupRejectRequest,
    SignupRequestIn,
    SignupRequestOut,
    SignupRequestPage,
    SignupRequestReceived,
    SignupStatusOut,
    SmtpStatusResponse,
    SmtpTestRequest,
    SmtpTestResponse,
)
from libreschedule.config import get_settings
from libreschedule.core.audit import write_audit
from libreschedule.core.mailer import (
    send_signup_approved,
    send_signup_confirmation,
    send_test,
    smtp_configured,
)
from libreschedule.core.pagination import page_response, parse_pagination
from libreschedule.core.rate_limit import FixedWindowRateLimiter
from libreschedule.db import get_engine
from libreschedule.errors import CODE_EMAIL_EXISTS, ProblemError
from libreschedule.models import Role, SignupRequest, SignupStatus, User
from libreschedule.services.auth import validate_and_hash_password

logger = logging.getLogger("libreschedule.signup")

router = APIRouter(tags=["signup"])

_signup_ip_minute: FixedWindowRateLimiter | None = None
_signup_ip_hour: FixedWindowRateLimiter | None = None


def _signup_limiters() -> tuple[FixedWindowRateLimiter, FixedWindowRateLimiter]:
    global _signup_ip_minute, _signup_ip_hour
    settings = get_settings()
    if _signup_ip_minute is None:
        _signup_ip_minute = FixedWindowRateLimiter(
            settings.signup_rate_limit_per_ip_per_minute,
            settings.signup_rate_limit_window_minute_seconds,
        )
        _signup_ip_hour = FixedWindowRateLimiter(
            settings.signup_rate_limit_per_ip_per_hour,
            settings.signup_rate_limit_window_hour_seconds,
        )
    assert _signup_ip_minute is not None and _signup_ip_hour is not None  # noqa: S101
    return _signup_ip_minute, _signup_ip_hour


def _rate_limit_or_429(ip: str) -> None:
    minute, hour = _signup_limiters()
    key = f"signup:ip:{ip}"
    if not minute.is_allowed(key):
        raise ProblemError(
            status=429,
            code="rate_limited",
            detail="Too many signup attempts from this address.",
            headers={"Retry-After": str(minute.retry_after_seconds(key))},
        )
    if not hour.is_allowed(f"signup:hr:{ip}"):
        raise ProblemError(
            status=429,
            code="rate_limited",
            detail="Too many signup attempts from this address.",
            headers={"Retry-After": str(hour.retry_after_seconds(f"signup:hr:{ip}"))},
        )


def _generic_received(request_row: SignupRequest) -> SignupRequestReceived:
    return SignupRequestReceived(status="received", request_id=request_row.id)


def _get_signup_request_or_404(db: OrmSession, request_id_value: int) -> SignupRequest:
    row = db.get(SignupRequest, request_id_value)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Signup request not found.")
    return row


def _public_snapshot(row: SignupRequest) -> dict[str, object]:
    # Never include password_hash.
    return {
        "id": row.id,
        "email": row.email,
        "display_name": row.display_name,
        "status": row.status,
        "requested_at": row.requested_at.isoformat() if row.requested_at else None,
        "reviewed_by": row.reviewed_by,
        "review_reason": row.review_reason,
        "resolved_user_id": row.resolved_user_id,
    }


@router.post(
    "/auth/signup",
    operation_id="auth_signup",
    response_model=SignupRequestReceived,
    status_code=202,
    summary="Request access (public self-signup, admin approval required)",
    dependencies=[Depends(require_public_csrf)],
)
def signup(
    payload: SignupRequestIn,
    request: Request,
    db: OrmSession = Depends(get_db),
) -> SignupRequestReceived:
    store_ip = client_ip(request)
    rate_ip = store_ip or "unknown"
    _rate_limit_or_429(rate_ip)

    # Validate fields (422 on bad input; no existence leak).
    email = str(payload.email).strip().lower()
    display_name = payload.display_name.strip()
    if not display_name:
        raise ProblemError(status=422, code="validation_error", detail="Display name is required.")
    if len(display_name) > 120:
        raise ProblemError(status=422, code="validation_error", detail="Display name is too long.")
    if len(email) > 254:
        raise ProblemError(status=422, code="validation_error", detail="Email is too long.")

    # Always hash for timing uniformity / to enforce policy before any DB branching.
    password_hash = validate_and_hash_password(payload.password)

    # Enumeration-safe: if a pending request exists, return it generically.
    pending = db.scalars(
        select(SignupRequest).where(
            func.lower(SignupRequest.email) == email,
            SignupRequest.status == SignupStatus.PENDING.value,
        )
    ).first()
    if pending is not None:
        return _generic_received(pending)

    # If a user already exists, do NOT create an active account; create no row that
    # leaks existence. But we still need a real request_id for a consistent 202 shape.
    # Create a pending request row only when no pending exists; on approve it will
    # surface email_exists to Admin only (contract §4). This keeps response uniform.
    existing_user = db.scalars(select(User).where(func.lower(User.email) == email)).first()
    row = SignupRequest(
        email=email,
        display_name=display_name,
        password_hash=password_hash,
        status=SignupStatus.PENDING.value,
    )
    db.add(row)
    db.flush()
    request_id = row.id

    write_audit(
        db,
        action="signup_request.submitted",
        resource_type="signup_request",
        resource_id=request_id,
        after={
            "id": request_id,
            "email": email,
            "display_name": display_name,
            "status": row.status,
        },
        ip=store_ip,
        user_agent=client_user_agent(request),
        request_id=req_id(request),
    )
    db.flush()

    # Commit before best-effort confirmation email so SMTP latency/failure cannot
    # hold the transaction or roll back the received request.
    db.commit()

    if smtp_configured():
        settings = get_settings()
        mail = send_signup_confirmation(
            to_email=email,
            display_name=display_name,
            reference_id=request_id,
            site_url=settings.base_url.rstrip("/") + "/",
            discord_url=settings.discord_invite_url,
        )
        try:
            with OrmSession(get_engine()) as audit_db:
                write_audit(
                    audit_db,
                    action="signup_request.confirmation_email",
                    resource_type="signup_request",
                    resource_id=request_id,
                    after={"sent": mail.ok, "detail": mail.detail},
                    ip=store_ip,
                    user_agent=client_user_agent(request),
                    request_id=req_id(request),
                )
                audit_db.commit()
        except Exception:
            logger.warning(
                "signup_confirmation_email_audit_failed",
                extra={"signup_request_id": request_id, "mail_ok": mail.ok},
            )

    # If the email belongs to an existing user, the row exists but approval will be
    # blocked with 409 email_exists (admin-only). The public response is identical.
    _ = existing_user  # intentional: no branching in response
    return SignupRequestReceived(status="received", request_id=request_id)


@router.get(
    "/auth/signup/{request_id}",
    operation_id="auth_signup_status",
    response_model=SignupStatusOut,
    summary="Check signup request status by opaque id (public)",
)
def signup_status(
    request_id: int,
    request: Request,
    db: OrmSession = Depends(get_db),
) -> SignupStatusOut:
    # Light rate limit by IP to avoid scraping.
    store_ip = client_ip(request) or "unknown"
    minute, _hour = _signup_limiters()
    key = f"signup-status:ip:{store_ip}"
    if not minute.is_allowed(key):
        raise ProblemError(
            status=429,
            code="rate_limited",
            detail="Too many requests.",
            headers={"Retry-After": str(minute.retry_after_seconds(key))},
        )
    row = db.get(SignupRequest, request_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Signup request not found.")
    return SignupStatusOut(status=row.status)


@router.get(
    "/admin/signup-requests",
    operation_id="admin_signup_requests_list",
    response_model=SignupRequestPage,
    summary="List signup requests (Admin/Analyst)",
    openapi_extra={"x-permission": "signup_requests.read"},
)
def list_signup_requests(
    status: str | None = Query(default="pending"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _ctx: AuthContext = Depends(require_permission("signup_requests.read")),
    db: OrmSession = Depends(get_db),
) -> SignupRequestPage:
    paging = parse_pagination(page=page, page_size=page_size)
    stmt = select(SignupRequest)
    if status:
        stmt = stmt.where(SignupRequest.status == status)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(stmt.order_by(SignupRequest.id.desc()).offset(paging.offset).limit(paging.page_size)).all()
    )
    return SignupRequestPage(
        **page_response([SignupRequestOut.model_validate(r) for r in rows], total, paging)
    )


@router.get(
    "/admin/signup-requests/{request_id}",
    operation_id="admin_signup_requests_get",
    response_model=SignupRequestOut,
    summary="Get a signup request (Admin/Analyst)",
    openapi_extra={"x-permission": "signup_requests.read"},
)
def get_signup_request(
    request_id: int,
    _ctx: AuthContext = Depends(require_permission("signup_requests.read")),
    db: OrmSession = Depends(get_db),
) -> SignupRequestOut:
    return SignupRequestOut.model_validate(_get_signup_request_or_404(db, request_id))


@router.post(
    "/admin/signup-requests/{request_id}/approve",
    operation_id="admin_signup_requests_approve",
    response_model=SignupRequestOut,
    summary="Approve a signup request (creates user)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "signup_requests.approve"},
)
def approve_signup_request(
    request_id: int,
    payload: SignupApproveRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission("signup_requests.approve")),
    db: OrmSession = Depends(get_db),
) -> SignupRequestOut:
    # Lock row for single-use atomic decision.
    row = db.scalars(
        select(SignupRequest).where(SignupRequest.id == request_id).with_for_update()
    ).first()
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Signup request not found.")
    if row.status != SignupStatus.PENDING.value:
        raise ProblemError(
            status=409, code="invalid_transition", detail="Signup request is not pending."
        )

    role_code = (payload.role_code or "ess").strip().lower()
    if role_code not in {"admin", "analyst", "ess"}:
        raise ProblemError(status=422, code="validation_error", detail="Invalid role.")
    role = db.get(Role, role_code)
    if role is None:
        raise ProblemError(status=422, code="validation_error", detail="Unknown role.")

    existing_user = db.scalars(
        select(User).where(func.lower(User.email) == row.email.lower())
    ).first()
    if existing_user is not None:
        raise ProblemError(
            status=409, code=CODE_EMAIL_EXISTS, detail="A user with this email already exists."
        )

    before = _public_snapshot(row)
    user = User(
        email=row.email,
        display_name=row.display_name,
        password_hash=row.password_hash,
        role_code=role_code,
        active=True,
        must_change_password=False,
    )
    db.add(user)
    db.flush()

    row.status = SignupStatus.APPROVED.value
    row.reviewed_at = datetime.now(UTC)
    row.reviewed_by = ctx.user.id
    row.review_reason = payload.review_reason
    row.resolved_user_id = user.id

    write_audit(
        db,
        action="signup_request.approved",
        resource_type="signup_request",
        resource_id=row.id,
        before=before,
        after=_public_snapshot(row),
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=req_id(request),
    )
    write_audit(
        db,
        action="user.create",
        resource_type="user",
        resource_id=user.id,
        after={
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "role_code": user.role_code,
            "active": user.active,
            "must_change_password": user.must_change_password,
            "source": "signup",
        },
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=req_id(request),
    )
    db.flush()
    response = SignupRequestOut.model_validate(row)
    approved_email = row.email
    approved_name = row.display_name
    approved_id = row.id
    # Commit approval before best-effort email/audit so a later DB failure cannot
    # roll back an already-approved user (and an already-sent email).
    db.commit()

    # Best-effort email + audit. Never block/rollback the committed approval.
    # Use a fresh session for the audit so a post-send DB failure cannot touch the
    # request-scoped session (which get_db will finalize on return).
    if smtp_configured():
        login_url = get_settings().base_url.rstrip("/") + "/signin"
        mail = send_signup_approved(
            to_email=approved_email,
            display_name=approved_name,
            login_url=login_url,
            discord_url=get_settings().discord_invite_url,
        )
        try:
            with OrmSession(get_engine()) as audit_db:
                write_audit(
                    audit_db,
                    action="signup_request.approval_email",
                    resource_type="signup_request",
                    resource_id=approved_id,
                    after={"sent": mail.ok, "detail": mail.detail},
                    actor_user_id=ctx.user.id,
                    actor_role=ctx.user.role_code,
                    ip=client_ip(request),
                    user_agent=client_user_agent(request),
                    request_id=req_id(request),
                )
                audit_db.commit()
        except Exception:
            logger.warning(
                "signup_approval_email_audit_failed",
                extra={"signup_request_id": approved_id, "mail_ok": mail.ok},
            )

    return response


@router.post(
    "/admin/signup-requests/{request_id}/reject",
    operation_id="admin_signup_requests_reject",
    response_model=SignupRequestOut,
    summary="Reject a signup request",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "signup_requests.reject"},
)
def reject_signup_request(
    request_id: int,
    payload: SignupRejectRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission("signup_requests.reject")),
    db: OrmSession = Depends(get_db),
) -> SignupRequestOut:
    row = db.scalars(
        select(SignupRequest).where(SignupRequest.id == request_id).with_for_update()
    ).first()
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Signup request not found.")
    if row.status != SignupStatus.PENDING.value:
        raise ProblemError(
            status=409, code="invalid_transition", detail="Signup request is not pending."
        )
    reason = payload.review_reason.strip()
    if not reason:
        raise ProblemError(status=422, code="validation_error", detail="Review reason is required.")

    before = _public_snapshot(row)
    row.status = SignupStatus.REJECTED.value
    row.reviewed_at = datetime.now(UTC)
    row.reviewed_by = ctx.user.id
    row.review_reason = reason

    write_audit(
        db,
        action="signup_request.rejected",
        resource_type="signup_request",
        resource_id=row.id,
        before=before,
        after=_public_snapshot(row),
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=req_id(request),
    )
    db.flush()
    return SignupRequestOut.model_validate(row)


@router.get(
    "/admin/smtp/status",
    operation_id="admin_smtp_status",
    response_model=SmtpStatusResponse,
    summary="SMTP status (Admin, no secrets)",
    openapi_extra={"x-permission": "smtp.test"},
)
def smtp_status(
    _ctx: AuthContext = Depends(require_permission("smtp.test")),
) -> SmtpStatusResponse:
    settings = get_settings()
    return SmtpStatusResponse(
        enabled=settings.smtp_enabled,
        configured=smtp_configured(),
        host=settings.smtp_host,
        port=settings.smtp_port,
        from_address=settings.smtp_from,
        tls=settings.smtp_tls,
    )


@router.post(
    "/admin/smtp/test",
    operation_id="admin_smtp_test",
    response_model=SmtpTestResponse,
    summary="Send a test email (Admin, SMTP must be enabled)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "smtp.test"},
)
def smtp_test(
    payload: SmtpTestRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission("smtp.test")),
    db: OrmSession = Depends(get_db),
) -> SmtpTestResponse:
    if not smtp_configured():
        raise ProblemError(status=409, code="smtp_disabled", detail="SMTP is not enabled.")
    result = send_test(to_email=str(payload.to_email))
    write_audit(
        db,
        action="smtp.test",
        resource_type="smtp",
        after={"ok": result.ok, "detail": result.detail, "to": str(payload.to_email)},
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=req_id(request),
    )
    db.flush()
    if not result.ok:
        # Do not block "the action" semantically? it's a test endpoint; report failure clearly.
        raise ProblemError(
            status=502,
            code="smtp_send_failed",
            detail=f"SMTP test failed: {result.detail}",
        )
    return SmtpTestResponse(status="sent", detail=result.detail)
