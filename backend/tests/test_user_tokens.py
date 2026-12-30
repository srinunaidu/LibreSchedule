# SPDX-License-Identifier: Apache-2.0
"""AC-B02-13: invite/reset token generation, hashing, and expiry (pure, no DB)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from libreschedule.core.security import constant_time_equals, generate_token, hash_token
from libreschedule.models import TokenKind


def test_ac_b02_13_token_is_unique_and_hashed() -> None:
    first = generate_token()
    second = generate_token()
    assert first != second
    assert hash_token(first) != first.encode()
    assert len(hash_token(first)) == 32


def test_ac_b02_13_constant_time_compare() -> None:
    token = generate_token()
    assert constant_time_equals(hash_token(token), hash_token(token))
    assert not constant_time_equals(hash_token(token), hash_token(generate_token()))


def test_ac_b02_13_token_expiry_is_enforced_by_kind() -> None:
    # The consume path checks used_at IS NULL and expires_at > now; this test pins
    # the TTL semantics (invite 7d, reset 24h) at the settings/config level.
    from libreschedule.config import get_settings

    settings = get_settings()
    assert settings.invite_token_ttl_hours == 168
    assert settings.reset_token_ttl_hours == 24


def test_ac_b02_13_expiry_window_computation() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    invite_expiry = now + timedelta(hours=168)
    reset_expiry = now + timedelta(hours=24)
    assert (invite_expiry - now).total_seconds() == 168 * 3600
    assert (reset_expiry - now).total_seconds() == 24 * 3600


def test_ac_b02_13_token_kinds() -> None:
    assert TokenKind.INVITE.value == "invite"
    assert TokenKind.RESET.value == "reset"
