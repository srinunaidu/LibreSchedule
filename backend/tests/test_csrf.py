# SPDX-License-Identifier: Apache-2.0
"""AC-B02-6: CSRF double-submit validation (pure, no DB)."""

from __future__ import annotations

from libreschedule.core.csrf import (
    csrf_token_hash,
    generate_csrf_token,
    same_origin,
    validate_csrf_token,
)


def test_ac_b02_6_valid_token_matches_stored_hash() -> None:
    token = generate_csrf_token()
    assert validate_csrf_token(token, csrf_token_hash(token))


def test_ac_b02_6_wrong_token_rejected() -> None:
    token = generate_csrf_token()
    other = generate_csrf_token()
    assert not validate_csrf_token(other, csrf_token_hash(token))


def test_ac_b02_6_missing_token_or_hash_rejected() -> None:
    token = generate_csrf_token()
    assert not validate_csrf_token(None, csrf_token_hash(token))
    assert not validate_csrf_token(token, None)
    assert not validate_csrf_token("", csrf_token_hash(token))


def test_ac_b02_6_same_origin_allows_match_and_absent() -> None:
    assert same_origin(None, "https://app.example.com")
    assert same_origin("https://app.example.com/x", "https://app.example.com")
    assert not same_origin("https://evil.example.com", "https://app.example.com")


def test_ac_b02_6_csrf_tokens_are_unique() -> None:
    assert generate_csrf_token() != generate_csrf_token()
