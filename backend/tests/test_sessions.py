# SPDX-License-Identifier: Apache-2.0
"""AC-B02-5/10: session expiry (idle + absolute), revocation, and rotation (no DB)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from libreschedule.core.sessions import is_session_expired, session_expiry
from libreschedule.models import Session


def _make_session(
    *,
    created: datetime,
    last_seen: datetime,
    expires: datetime,
    revoked: datetime | None = None,
) -> Session:
    return Session(
        id=1,
        user_id=1,
        token_hash=b"x" * 32,
        created_at=created,
        last_seen_at=last_seen,
        expires_at=expires,
        revoked_at=revoked,
    )


def test_ac_b02_5_absolute_expiry() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    session = _make_session(
        created=now - timedelta(days=8),
        last_seen=now,
        expires=now - timedelta(minutes=1),
    )
    assert is_session_expired(session, now=now)


def test_ac_b02_5_idle_expiry_after_12h() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    session = _make_session(
        created=now - timedelta(hours=1),
        last_seen=now - timedelta(hours=13),
        expires=now + timedelta(days=1),
    )
    assert is_session_expired(session, now=now)


def test_ac_b02_5_revoked_session_is_expired() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    session = _make_session(
        created=now,
        last_seen=now,
        expires=now + timedelta(days=1),
        revoked=now,
    )
    assert is_session_expired(session, now=now)


def test_ac_b02_5_active_session_is_valid() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    session = _make_session(
        created=now,
        last_seen=now,
        expires=now + timedelta(days=1),
    )
    assert not is_session_expired(session, now=now)


def test_ac_b02_5_session_expiry_is_absolute_window() -> None:
    assert session_expiry(now=datetime(2026, 1, 1, tzinfo=UTC)) == datetime(
        2026, 1, 1, tzinfo=UTC
    ) + timedelta(hours=168)


def test_ac_b02_5_idle_window_respects_custom_hours() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    session = _make_session(
        created=now,
        last_seen=now - timedelta(hours=2),
        expires=now + timedelta(days=1),
    )
    assert is_session_expired(session, now=now, idle_hours=1)
    assert not is_session_expired(session, now=now, idle_hours=3)
