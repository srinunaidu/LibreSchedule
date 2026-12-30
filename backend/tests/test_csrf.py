# SPDX-License-Identifier: Apache-2.0
"""AC-B02-6: CSRF double-submit validation (pure, no DB)."""

from __future__ import annotations

import pytest
from libreschedule.api.v1.deps_rbac import _origin_allowed, _request_own_origin
from libreschedule.config import get_settings
from libreschedule.core.csrf import (
    csrf_token_hash,
    generate_csrf_token,
    same_origin,
    validate_csrf_token,
)
from starlette.requests import Request


def _make_request(headers: dict[str, str], scheme: str = "http") -> Request:
    raw_headers = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/",
        "headers": raw_headers,
        "scheme": scheme,
        "server": ("testserver", 80),
        "client": ("testclient", 123),
        "query_string": b"",
    }
    return Request(scope)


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


def test_ac_b02_6_request_own_origin_prefers_forwarded_headers() -> None:
    req = _make_request(
        {
            "x-forwarded-host": "app.libreschedule.dpdns.org",
            "x-forwarded-proto": "https",
            "host": "internal:8080",
        }
    )
    assert _request_own_origin(req) == "https://app.libreschedule.dpdns.org"


def test_ac_b02_6_request_own_origin_falls_back_to_host_and_scheme() -> None:
    req = _make_request({"host": "localhost:8080"}, scheme="http")
    assert _request_own_origin(req) == "http://localhost:8080"


def test_ac_b02_6_origin_allowed_accepts_configured_base_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BASE_URL", "http://localhost:8080")
    get_settings.cache_clear()
    req = _make_request({"origin": "http://localhost:8080", "host": "localhost:8080"})
    assert _origin_allowed(req) is True
    get_settings.cache_clear()


def test_ac_b02_6_origin_allowed_accepts_request_own_origin_tunnel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Simulates Cloudflare tunnel: public origin differs from configured base_url.
    monkeypatch.setenv("BASE_URL", "http://localhost:8080")
    get_settings.cache_clear()
    req = _make_request(
        {
            "origin": "https://app.libreschedule.dpdns.org",
            "x-forwarded-host": "app.libreschedule.dpdns.org",
            "x-forwarded-proto": "https",
            "host": "backend:8000",
        },
        scheme="http",
    )
    assert _origin_allowed(req) is True
    get_settings.cache_clear()


def test_ac_b02_6_origin_allowed_accepts_referer_tunnel_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BASE_URL", "http://localhost:8080")
    get_settings.cache_clear()
    req = _make_request(
        {
            "referer": "https://qa.libreschedule.dpdns.org/signup",
            "x-forwarded-host": "qa.libreschedule.dpdns.org",
            "x-forwarded-proto": "https",
        }
    )
    assert _origin_allowed(req) is True
    get_settings.cache_clear()


def test_ac_b02_6_origin_allowed_rejects_mismatched_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BASE_URL", "http://localhost:8080")
    get_settings.cache_clear()
    req = _make_request(
        {
            "origin": "https://evil.example.com",
            "x-forwarded-host": "app.libreschedule.dpdns.org",
            "x-forwarded-proto": "https",
        }
    )
    assert _origin_allowed(req) is False
    get_settings.cache_clear()


def test_ac_b02_6_origin_allowed_accepts_absent_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BASE_URL", "http://localhost:8080")
    get_settings.cache_clear()
    req = _make_request({"host": "app.libreschedule.dpdns.org"})
    assert _origin_allowed(req) is True
    get_settings.cache_clear()
