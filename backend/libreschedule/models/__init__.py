# SPDX-License-Identifier: Apache-2.0
"""SQLAlchemy ORM models.

Importing models here keeps ``Base.metadata`` complete for Alembic and the
schema guard test. B02 adds the identity & audit tables.
"""

from __future__ import annotations

from libreschedule.models.auth import AuditLog, Role, Session, TokenKind, User, UserToken

__all__ = [
    "AuditLog",
    "Role",
    "Session",
    "TokenKind",
    "User",
    "UserToken",
]
