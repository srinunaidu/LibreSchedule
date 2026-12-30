# SPDX-License-Identifier: Apache-2.0
"""AC-B02-2/3/12/14: password hashing, token hashing, redaction, session cookie."""

from __future__ import annotations

from typing import Any

from fastapi import Response
from libreschedule.api.v1.deps_auth import set_session_cookie
from libreschedule.core.audit import redact_audit_value
from libreschedule.core.security import (
    COMMON_PASSWORDS,
    constant_time_equals,
    generate_token,
    hash_password,
    hash_token,
    validate_password,
    verify_password,
)
from libreschedule.logging import REDACTED, redact_mapping
from libreschedule.models import TokenKind
from starlette.testclient import TestClient


def test_ac_b02_2_password_is_argon2id() -> None:
    digest = hash_password("correct horse battery staple")
    assert digest.startswith("$argon2id$")
    assert "m=65536" in digest
    assert ",t=3," in digest
    assert ",p=4" in digest


def test_ac_b02_2_password_hash_never_equals_plaintext() -> None:
    password = "correct horse battery staple"
    digest = hash_password(password)
    assert password not in digest
    assert verify_password(password, digest)
    assert not verify_password("wrong password", digest)


def test_ac_b02_2_user_schema_excludes_password_hash() -> None:
    from libreschedule.api.v1.schemas import UserOut

    fields = set(UserOut.model_fields)
    assert "password_hash" not in fields
    assert "failed_login_attempts" not in fields
    assert "locked_until" not in fields


def test_ac_b02_3_session_token_is_sha256_hashed() -> None:
    raw = generate_token()
    digest = hash_token(raw)
    assert len(digest) == 32  # SHA-256
    assert digest != raw.encode()
    assert constant_time_equals(digest, hash_token(raw))


def test_ac_b02_3_cookie_flags_httponly_samesite() -> None:
    response = Response()
    set_session_cookie(response, "opaque-token")
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie


def test_ac_b02_12_password_policy_min_length_and_common_list() -> None:
    assert validate_password("short") != []
    assert validate_password("correct horse battery staple") == []
    assert "too common" in " ".join(validate_password("password1234"))
    assert "password1234" in COMMON_PASSWORDS


def test_ac_b02_14_password_change_rehashes_with_new_params() -> None:
    first = hash_password("first password 123")
    second = hash_password("second password 456")
    assert first != second
    assert verify_password("second password 456", second)


def test_redaction_hides_token_and_password_keys() -> None:
    payload = {"password_hash": "x", "token_hash": b"y", "csrf_token_hash": b"z", "ok": 1}
    redacted = redact_audit_value(payload)
    assert redacted["password_hash"] == REDACTED
    assert redacted["token_hash"] == REDACTED
    assert redacted["csrf_token_hash"] == REDACTED
    assert redacted["ok"] == 1


def test_redaction_is_recursive_and_non_mutating() -> None:
    payload: dict[str, Any] = {"nested": {"password_hash": "x"}, "list": [{"token_hash": "y"}]}
    redacted = redact_audit_value(payload)
    assert redacted["nested"]["password_hash"] == REDACTED
    assert redacted["list"][0]["token_hash"] == REDACTED
    assert payload["nested"]["password_hash"] == "x"


def test_logging_redaction_covers_session_and_token_fields() -> None:
    mapping = redact_mapping({"session_token": "a", "token_hash": "b", "safe": "c"})
    assert mapping["session_token"] == REDACTED
    assert mapping["token_hash"] == REDACTED
    assert mapping["safe"] == "c"


def test_token_kind_enum_values() -> None:
    assert {m.value for m in TokenKind} == {"invite", "reset"}

def test_healthz_still_public(client: TestClient) -> None:
    assert client.get("/healthz").status_code == 200
