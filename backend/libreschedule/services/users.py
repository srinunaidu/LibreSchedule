# SPDX-License-Identifier: Apache-2.0
"""User domain rules (B02): last-admin guard and audit snapshots."""

from __future__ import annotations

from typing import Any

from libreschedule.models import User


def public_snapshot(user: User) -> dict[str, Any]:
    """Fields recorded in audit before/after. Never includes secrets/lockout state."""
    return {
        "email": user.email,
        "display_name": user.display_name,
        "role_code": user.role_code,
        "employee_id": user.employee_id,
        "active": user.active,
        "must_change_password": user.must_change_password,
    }


def last_admin_guard_violation(
    *,
    target_role: str,
    target_active: bool,
    new_role: str | None,
    new_active: bool | None,
    other_active_admins: int,
) -> bool:
    """Return True when a change would remove the final active Admin (contract §5).

    Pure function so it is unit-testable without a database.
    """
    if target_role != "admin" or not target_active:
        return False
    demotes = new_role is not None and new_role != "admin"
    deactivates = new_active is False
    if not (demotes or deactivates):
        return False
    return other_active_admins == 0
