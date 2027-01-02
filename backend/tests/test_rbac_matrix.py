# SPDX-License-Identifier: Apache-2.0
"""AC-B02-7: permission map matrix (allowed vs denied per role for B02 resources)."""

from __future__ import annotations

import pytest
from libreschedule.core.permissions import (
    ADMIN,
    ANALYST,
    ESS,
    PERMISSIONS,
    analyst_audit_scoped,
    permission_allowed,
)

# (cell, role, expected_allowed) for the B02 permission surface.
MATRIX = [
    ("auth.me", ADMIN, True),
    ("auth.me", ANALYST, True),
    ("auth.me", ESS, True),
    ("auth.logout", ADMIN, True),
    ("auth.logout", ESS, True),
    ("auth.change_password", ADMIN, True),
    ("auth.change_password", ESS, True),
    ("users.read", ADMIN, True),
    ("users.read", ANALYST, False),
    ("users.read", ESS, False),
    ("users.create", ADMIN, True),
    ("users.create", ANALYST, False),
    ("users.update", ADMIN, True),
    ("users.update", ANALYST, False),
    ("users.update.role", ADMIN, True),
    ("users.update.role", ANALYST, False),
    ("users.reset", ADMIN, True),
    ("users.reset", ANALYST, False),
    ("users.invite", ADMIN, True),
    ("users.invite", ANALYST, False),
    ("audit.read", ADMIN, True),
    ("audit.read", ANALYST, True),
    ("audit.read", ESS, False),
    ("audit.export", ADMIN, True),
    ("audit.export", ANALYST, False),
    ("audit.export", ESS, False),
    ("jobs.read", ADMIN, True),
    ("jobs.read", ANALYST, True),
    ("jobs.read", ESS, False),
    ("jobs.cancel", ADMIN, True),
    ("jobs.cancel", ANALYST, True),
    ("jobs.cancel", ESS, False),
]


@pytest.mark.parametrize("cell,role,allowed", MATRIX)
def test_ac_b02_7_permission_matrix(cell: str, role: str, allowed: bool) -> None:
    assert permission_allowed(role, cell) is allowed, f"{role} on {cell}"


def test_ac_b02_7_unknown_cell_is_denied() -> None:
    assert not permission_allowed(ADMIN, "payroll.report")


def test_ac_b02_7_all_cells_declared() -> None:
    assert set(PERMISSIONS) >= {
        "auth.me",
        "auth.logout",
        "auth.change_password",
        "users.read",
        "users.create",
        "users.update",
        "users.update.role",
        "users.reset",
        "users.invite",
        "audit.read",
        "audit.export",
        "jobs.read",
        "jobs.cancel",
    }


def test_ac_b02_7_analyst_audit_scope() -> None:
    assert not analyst_audit_scoped("schedule.publish")
    assert not analyst_audit_scoped("open_shift.assign")
    assert analyst_audit_scoped("import.commit")
    assert analyst_audit_scoped("forecast.run")
    assert analyst_audit_scoped("org.employees.create")
    assert not analyst_audit_scoped("auth.login.success")
    assert not analyst_audit_scoped("user.create")


def test_imports_are_admin_only() -> None:
    for cell in (
        "imports.read",
        "imports.upload",
        "imports.manage",
        "imports.commit",
        "imports.download",
        "imports.templates.read",
    ):
        assert permission_allowed(ADMIN, cell)
        assert not permission_allowed(ANALYST, cell)
        assert not permission_allowed(ESS, cell)
