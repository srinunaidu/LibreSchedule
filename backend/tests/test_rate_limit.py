# SPDX-License-Identifier: Apache-2.0
"""AC-B02-4: login rate limiting and lockout math (pure, no DB)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from libreschedule.core.rate_limit import (
    FixedWindowRateLimiter,
    compute_lockout,
    is_locked,
)


def test_ac_b02_4_fixed_window_allows_up_to_limit() -> None:
    limiter = FixedWindowRateLimiter(limit=5, window_seconds=60)
    for _ in range(5):
        assert limiter.is_allowed("key", now=100.0)
    assert not limiter.is_allowed("key", now=101.0)


def test_ac_b02_4_window_resets_after_expiry() -> None:
    limiter = FixedWindowRateLimiter(limit=1, window_seconds=60)
    assert limiter.is_allowed("key", now=0.0)
    assert not limiter.is_allowed("key", now=1.0)
    assert limiter.is_allowed("key", now=61.0)


def test_ac_b02_4_retry_after_is_positive() -> None:
    limiter = FixedWindowRateLimiter(limit=1, window_seconds=60)
    limiter.is_allowed("key", now=0.0)
    assert limiter.retry_after_seconds("key", now=10.0) >= 1


def test_ac_b02_4_lockout_at_threshold() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    locked = compute_lockout(15, max_failures=15, lockout_minutes=15, now=now)
    assert locked == now + timedelta(minutes=15)


def test_ac_b02_4_no_lockout_below_threshold() -> None:
    assert compute_lockout(14, max_failures=15, lockout_minutes=15) is None


def test_ac_b02_4_is_locked_until_expiry() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    assert is_locked(now + timedelta(minutes=1), now=now)
    assert not is_locked(now - timedelta(minutes=1), now=now)
    assert not is_locked(None, now=now)
