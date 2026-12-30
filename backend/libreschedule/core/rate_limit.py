# SPDX-License-Identifier: Apache-2.0
"""In-process login rate limiting (fixed window) and lockout decision math."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from libreschedule.config import get_settings


class FixedWindowRateLimiter:
    """A minimal per-key fixed-window counter (single-process, thread-safe).

    The deployment shape is a single ``api`` replica (foundation AD-23), so an
    in-process bucket is sufficient for the 10/min/IP and 5/min/account limits.
    """

    def __init__(self, limit: int, window_seconds: int) -> None:
        self._limit = limit
        self._window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        window = self._hits[key]
        cutoff = now - self._window_seconds
        while window and window[0] <= cutoff:
            window.popleft()
        return window

    def is_allowed(self, key: str, *, now: float | None = None) -> bool:
        """Return True if a request may proceed; record it when allowed."""
        timestamp = time.monotonic() if now is None else now
        with self._lock:
            window = self._prune(key, timestamp)
            if len(window) >= self._limit:
                return False
            window.append(timestamp)
            return True

    def retry_after_seconds(self, key: str, *, now: float | None = None) -> int:
        """Seconds until the oldest hit in the current window expires."""
        timestamp = time.monotonic() if now is None else now
        with self._lock:
            window = self._prune(key, timestamp)
            if not window:
                return 1
            oldest = window[0]
            remaining = oldest + self._window_seconds - timestamp
            return max(1, int(remaining) + 1)


def compute_lockout(
    failures: int,
    *,
    max_failures: int | None = None,
    lockout_minutes: int | None = None,
    now: datetime | None = None,
) -> datetime | None:
    """Return the ``locked_until`` timestamp after a failure, or None.

    When ``failures`` reaches ``max_failures`` the account is locked for
    ``lockout_minutes``. A successful login resets the counter externally.
    """
    settings = get_settings()
    threshold = settings.lockout_max_failures if max_failures is None else max_failures
    minutes = settings.lockout_minutes if lockout_minutes is None else lockout_minutes
    if failures < threshold:
        return None
    current = now if now is not None else datetime.now(UTC)
    return current + timedelta(minutes=minutes)


def is_locked(locked_until: datetime | None, *, now: datetime | None = None) -> bool:
    """Return True when the account is currently locked out."""
    if locked_until is None:
        return False
    current = now if now is not None else datetime.now(UTC)
    return locked_until > current
