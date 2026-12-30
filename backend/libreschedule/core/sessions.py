# SPDX-License-Identifier: Apache-2.0
"""Session lifecycle: create, validate, rotate, revoke (AD-6)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.config import get_settings
from libreschedule.core.security import generate_token, hash_token
from libreschedule.models import Session, User


def _now() -> datetime:
    return datetime.now(UTC)


def session_expiry(*, now: datetime | None = None) -> datetime:
    """Absolute expiry (created + ``session_absolute_hours``)."""
    settings = get_settings()
    return (now if now is not None else _now()) + timedelta(
        hours=settings.session_absolute_hours
    )


def is_session_expired(
    session: Session, *, now: datetime | None = None, idle_hours: int | None = None
) -> bool:
    """Return True when a session's absolute or idle window has elapsed."""
    settings = get_settings()
    current = now if now is not None else _now()
    if session.revoked_at is not None:
        return True
    if session.expires_at <= current:
        return True
    idle = settings.session_idle_hours if idle_hours is None else idle_hours
    last_seen = session.last_seen_at
    if last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=UTC)
    return current - last_seen > timedelta(hours=idle)


def create_session(
    db: OrmSession,
    user: User,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
    now: datetime | None = None,
) -> tuple[Session, str]:
    """Create a session row and return ``(session, raw_token)``.

    Only the SHA-256 ``token_hash`` is persisted; the raw token is returned once
    so the caller can set the ``ls_session`` cookie.
    """
    token = generate_token()
    session = Session(
        user_id=user.id,
        token_hash=hash_token(token),
        created_at=now if now is not None else _now(),
        last_seen_at=now if now is not None else _now(),
        expires_at=session_expiry(now=now),
        ip=ip,
        user_agent=user_agent,
    )
    db.add(session)
    db.flush()
    return session, token


def load_session_by_token(db: OrmSession, token: str) -> Session | None:
    """Resolve a session from a raw cookie token, or None if unknown."""
    token_hash = hash_token(token)
    stmt = select(Session).where(Session.token_hash == token_hash)
    return db.scalars(stmt).first()


def touch_session(session: Session, *, now: datetime | None = None) -> None:
    """Update ``last_seen_at`` (idle-window bookkeeping; sliding refresh deferred)."""
    session.last_seen_at = now if now is not None else _now()


def revoke_session(session: Session, *, now: datetime | None = None) -> None:
    """Mark a session revoked (logout, deactivation, password change)."""
    if session.revoked_at is None:
        session.revoked_at = now if now is not None else _now()


def revoke_user_sessions(
    db: OrmSession,
    user_id: int,
    *,
    except_session_id: int | None = None,
    now: datetime | None = None,
) -> int:
    """Revoke all active sessions for a user; return the number revoked."""
    stmt = select(Session).where(
        Session.user_id == user_id, Session.revoked_at.is_(None)
    )
    sessions = list(db.scalars(stmt).all())
    count = 0
    for session in sessions:
        if except_session_id is not None and session.id == except_session_id:
            continue
        revoke_session(session, now=now)
        count += 1
    return count
