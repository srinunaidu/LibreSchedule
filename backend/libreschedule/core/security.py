# SPDX-License-Identifier: Apache-2.0
"""Password hashing (Argon2id), opaque token generation, and constant-time compare."""

from __future__ import annotations

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from libreschedule.config import get_settings

# Common passwords rejected even when they meet the length rule (§9: small
# in-code list, no composition rules).
COMMON_PASSWORDS = frozenset(
    {
        "password1234",
        "Password1234",
        "password12345",
        "Password12345",
        "changeme1234",
        "admin12345678",
        "Admin12345678",
        "letmein123456",
        "welcome123456",
        "1234567890123",
        "qwertyuiopasdf",
    }
)


class _Hasher:
    """Lazily-build a PasswordHasher from settings so tests can tweak params."""

    def __init__(self) -> None:
        self._hasher: PasswordHasher | None = None

    def _build(self) -> PasswordHasher:
        settings = get_settings()
        return PasswordHasher(
            time_cost=settings.argon2_iterations,
            memory_cost=settings.argon2_memory_kib,
            parallelism=settings.argon2_parallelism,
            hash_len=settings.argon2_hash_len,
            salt_len=settings.argon2_salt_len,
        )

    def hasher(self) -> PasswordHasher:
        if self._hasher is None:
            self._hasher = self._build()
        return self._hasher


_hasher = _Hasher()


def _dummy_hash() -> str:
    """A real Argon2id hash used to keep login timing uniform for unknown users."""
    return hash_password("libreschedule-dummy-password-timing-equalizer")


def hash_password(password: str) -> str:
    """Hash ``password`` with Argon2id using the configured parameters."""
    return str(_hasher.hasher().hash(password))


def verify_password(password: str, password_hash: str) -> bool:
    """Verify ``password`` against an Argon2id hash (constant-time)."""
    try:
        return bool(_hasher.hasher().verify(password_hash, password))
    except (VerificationError, InvalidHashError):
        return False


def verify_password_or_dummy(password: str, password_hash: str | None) -> bool:
    """Verify, falling back to a dummy hash when ``password_hash`` is None.

    Used at login so unknown/inactive accounts burn the same work as real ones.
    """
    target = password_hash if password_hash is not None else _dummy_hash()
    return verify_password(password, target)


def generate_token() -> str:
    """Return a URL-safe 256-bit random token (32 bytes)."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> bytes:
    """Return the SHA-256 digest of ``token`` (never store the raw value)."""
    return hashlib.sha256(token.encode("utf-8")).digest()


def constant_time_equals(left: bytes, right: bytes) -> bool:
    """Constant-time comparison of two byte strings."""
    return hmac.compare_digest(left, right)


def validate_password(password: str) -> list[str]:
    """Return a list of policy violations (empty means acceptable).

    §9: minimum length only, no composition rules, checked against a small
    in-code common-password list.
    """
    errors: list[str] = []
    if len(password) < get_settings().password_min_length:
        errors.append(f"Password must be at least {get_settings().password_min_length} characters.")
    if password in COMMON_PASSWORDS:
        errors.append("Password is too common.")
    return errors
