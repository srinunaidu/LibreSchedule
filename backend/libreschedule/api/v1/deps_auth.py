# SPDX-License-Identifier: Apache-2.0
"""Authentication dependencies: DB session and cookie-session resolution."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from ipaddress import ip_address
from urllib.parse import urlsplit

from fastapi import Depends, Request, Response
from sqlalchemy.orm import Session as OrmSession

from libreschedule.config import get_settings
from libreschedule.core.sessions import (
    is_session_expired,
    load_session_by_token,
    touch_session,
)
from libreschedule.db import get_engine
from libreschedule.errors import ProblemError
from libreschedule.models import Session, User


def set_session_cookie(response: Response, token: str) -> None:
    """Set the ``ls_session`` cookie: HttpOnly, SameSite=Lax, Secure on https."""
    settings = get_settings()
    secure = urlsplit(settings.base_url).scheme == "https"
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    """Expire the ``ls_session`` cookie (logout)."""
    settings = get_settings()
    response.delete_cookie(key=settings.session_cookie_name, path="/")


def get_db() -> Iterator[OrmSession]:
    """Yield a SQLAlchemy session; commit on success, rollback on error."""
    engine = get_engine()
    with OrmSession(engine) as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise


@dataclass(frozen=True)
class AuthContext:
    """An authenticated request: the acting user and their session."""

    user: User
    session: Session


def client_ip(request: Request) -> str | None:
    """Return the client IP as a valid INET string, or None if not parseable."""
    if request.client is not None:
        host = request.client.host
        try:
            ip_address(host)
            return host
        except ValueError:
            return None
    return None


def client_user_agent(request: Request) -> str | None:
    value = request.headers.get("user-agent")
    return value[:1000] if value else None


def request_id(request: Request) -> str | None:
    value = getattr(request.state, "request_id", None)
    return value if isinstance(value, str) else None


def get_auth_context(request: Request, db: OrmSession = Depends(get_db)) -> AuthContext:
    """Resolve the cookie session into an authenticated ``AuthContext``.

    Raises 401 when the session is missing/revoked/expired, and 403 when the
    account is inactive (existing-session path, contract §5).
    """
    token = request.cookies.get(get_settings().session_cookie_name)
    if not token:
        raise ProblemError(status=401, code="unauthenticated", detail="Authentication required.")

    session = load_session_by_token(db, token)
    if session is None or is_session_expired(session):
        raise ProblemError(status=401, code="unauthenticated", detail="Invalid or expired session.")

    user = session.user
    if not user.active:
        raise ProblemError(status=403, code="forbidden", detail="Account is inactive.")

    # Admin runtime maintenance mode: allow Admin sessions, block other roles.
    if user.role_code != "admin":
        from libreschedule.models import Setting

        row = db.get(Setting, "runtime")
        runtime = row.value if row is not None and isinstance(row.value, dict) else {}
        if bool(runtime.get("maintenance_mode")):
            message = str(
                runtime.get("maintenance_message") or "Scheduled maintenance in progress."
            )
            raise ProblemError(status=503, code="maintenance_mode", detail=message)

    touch_session(session)
    return AuthContext(user=user, session=session)
