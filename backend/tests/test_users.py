# SPDX-License-Identifier: Apache-2.0
"""AC-B02-11: last-admin guard (pure decision function, no DB)."""

from __future__ import annotations

from libreschedule.services.users import last_admin_guard_violation


def test_ac_b02_11_demote_last_active_admin_is_blocked() -> None:
    assert last_admin_guard_violation(
        target_role="admin",
        target_active=True,
        new_role="analyst",
        new_active=None,
        other_active_admins=0,
    )


def test_ac_b02_11_deactivate_last_active_admin_is_blocked() -> None:
    assert last_admin_guard_violation(
        target_role="admin",
        target_active=True,
        new_role=None,
        new_active=False,
        other_active_admins=0,
    )


def test_ac_b02_11_other_active_admin_allows_demote() -> None:
    assert not last_admin_guard_violation(
        target_role="admin",
        target_active=True,
        new_role="analyst",
        new_active=None,
        other_active_admins=1,
    )


def test_ac_b02_11_non_admin_can_be_deactivated() -> None:
    assert not last_admin_guard_violation(
        target_role="analyst",
        target_active=True,
        new_role=None,
        new_active=False,
        other_active_admins=0,
    )


def test_ac_b02_11_inactive_admin_demote_is_allowed() -> None:
    # An already-inactive admin is not counted as an "active admin".
    assert not last_admin_guard_violation(
        target_role="admin",
        target_active=False,
        new_role="analyst",
        new_active=None,
        other_active_admins=0,
    )


def test_ac_b02_11_no_change_does_not_trigger_guard() -> None:
    assert not last_admin_guard_violation(
        target_role="admin",
        target_active=True,
        new_role=None,
        new_active=None,
        other_active_admins=0,
    )
