# SPDX-License-Identifier: Apache-2.0
"""Append-only audit write helper (AD-17) with secret redaction.

``audit_log`` is append-only in app code: there is no update/delete API, and the
migration installs a DB trigger rejecting direct UPDATE/DELETE. Every mutation
calls :func:`write_audit` in the same transaction as the change it records.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session as OrmSession

from libreschedule.models import AuditLog

logger = logging.getLogger("libreschedule.audit")

REDACTED = "[REDACTED]"

# Fields never written into before/after payloads (they hold secrets or are
# session-scoped). Match is by exact key (case-sensitive) at every depth.
AUDIT_REDACTED_KEYS = frozenset(
    {
        "password_hash",
        "password",
        "token_hash",
        "csrf_token_hash",
        "session",
        "sessions",
        "failed_login_attempts",
        "locked_until",
    }
)


def redact_audit_value(value: Any) -> Any:
    """Recursively redact sensitive keys from a JSON-able value (returns a copy)."""
    if isinstance(value, dict):
        return {
            key: REDACTED if key in AUDIT_REDACTED_KEYS else redact_audit_value(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_audit_value(item) for item in value]
    if isinstance(value, tuple):
        return [redact_audit_value(item) for item in value]
    return value


def _jsonable(value: Any) -> dict[str, Any] | None:
    """Coerce a value to a JSON-safe mapping (or None if not serializable)."""
    if value is None:
        return None
    redacted = redact_audit_value(value)
    if isinstance(redacted, dict):
        return redacted
    return {"value": redacted}


def write_audit(
    db: OrmSession,
    *,
    action: str,
    resource_type: str,
    resource_id: int | None = None,
    before: Any = None,
    after: Any = None,
    actor_user_id: int | None = None,
    actor_role: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
) -> AuditLog:
    """Insert an audit row (append-only). Does not commit — caller owns the txn."""
    row = AuditLog(
        at=datetime.now(UTC),
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        before=_jsonable(before),
        after=_jsonable(after),
        ip=ip,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.add(row)
    return row
