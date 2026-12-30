# SPDX-License-Identifier: Apache-2.0
"""CSRF double-submit helpers (foundation AD-6 / §9)."""

from __future__ import annotations

from urllib.parse import urlsplit

from libreschedule.config import get_settings
from libreschedule.core.security import constant_time_equals, generate_token, hash_token

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
CSRF_COOKIE_NAME = "ls_csrf"


def generate_csrf_token() -> str:
    """Return a random CSRF token (opaque, bound to a session)."""
    return generate_token()


def csrf_token_hash(token: str) -> bytes:
    """SHA-256 digest of a CSRF token (stored on the session row)."""
    return hash_token(token)


def validate_csrf_token(supplied: str | None, expected_hash: bytes | None) -> bool:
    """Constant-time double-submit check of ``supplied`` against ``expected_hash``."""
    if not supplied or expected_hash is None:
        return False
    return constant_time_equals(csrf_token_hash(supplied), expected_hash)


def same_origin(request_origin: str | None, expected_origin: str) -> bool:
    """Return True when ``request_origin`` is absent or matches ``expected_origin``.

    The ``Origin``/``Referer`` check is applied only when the header is present;
    absent headers (same-origin clients that omit them) are allowed through, and
    the double-submit token is the primary defense.
    """
    if not request_origin:
        return True
    try:
        supplied = urlsplit(request_origin).netloc.lower()
    except ValueError:
        return False
    try:
        expected = urlsplit(expected_origin).netloc.lower()
    except ValueError:
        return False
    return supplied == expected


def configured_origin() -> str:
    """The configured base origin (from ``base_url``), lowercased for compare."""
    return get_settings().base_url
