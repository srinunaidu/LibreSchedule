# SPDX-License-Identifier: Apache-2.0
"""Auth domain rules shared by the auth and users routers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session as OrmSession

from libreschedule.core.security import generate_token, hash_password, hash_token, validate_password
from libreschedule.errors import ProblemError
from libreschedule.models import TokenKind, User, UserToken


def validate_and_hash_password(password: str) -> str:
    """Validate a new password against policy and return its Argon2id hash.

    Raises 422 ``validation_error`` when the password violates the policy.
    """
    errors = validate_password(password)
    if errors:
        raise ProblemError(status=422, code="validation_error", detail="; ".join(errors))
    return hash_password(password)


def set_user_password(user: User, password: str) -> None:
    """Set a validated, hashed password and clear the forced-change flag."""
    user.password_hash = validate_and_hash_password(password)
    user.must_change_password = False


def issue_user_token(db: OrmSession, user: User, kind: TokenKind, ttl_hours: int) -> str:
    """Create a single-use token and return the raw value (hash stored only)."""
    token = generate_token()
    db.add(
        UserToken(
            user_id=user.id,
            kind=kind,
            token_hash=hash_token(token),
            expires_at=datetime.now(UTC) + timedelta(hours=ttl_hours),
        )
    )
    db.flush()
    return token
