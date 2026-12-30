# SPDX-License-Identifier: Apache-2.0
"""B06 RBAC matrix for workforce permissions."""

from __future__ import annotations

import pytest
from libreschedule.core.permissions import ADMIN, ANALYST, ESS, permission_allowed

MATRIX = [
    ("employees.read", ADMIN, True),
    ("employees.read", ANALYST, True),
    ("employees.read", ESS, False),
    ("employees.read_self", ESS, True),
    ("employees.read_self", ADMIN, True),
    ("employees.create", ADMIN, True),
    ("employees.create", ANALYST, True),
    ("employees.create", ESS, False),
    ("employees.update", ADMIN, True),
    ("employees.update", ANALYST, True),
    ("employees.update", ESS, False),
    ("employees.archive", ADMIN, True),
    ("employees.archive", ANALYST, False),
    ("employees.archive", ESS, False),
    ("employees.delete", ADMIN, True),
    ("employees.delete", ANALYST, False),
    ("employees.delete", ESS, False),
    ("employee_skills.read", ADMIN, True),
    ("employee_skills.read", ANALYST, True),
    ("employee_skills.read", ESS, False),
    ("employee_skills.read_self", ESS, True),
    ("employee_skills.create", ANALYST, True),
    ("employee_skills.create", ESS, False),
    ("employee_skills.update", ANALYST, True),
    ("employee_skills.delete", ANALYST, True),
    ("employee_skills.delete", ESS, False),
    ("pattern_assignments.read", ADMIN, True),
    ("pattern_assignments.read", ANALYST, True),
    ("pattern_assignments.read", ESS, False),
    ("pattern_assignments.create", ADMIN, True),
    ("pattern_assignments.create", ANALYST, True),
    ("pattern_assignments.create", ESS, False),
    ("pattern_assignments.update", ANALYST, True),
    ("pattern_assignments.update", ESS, False),
    ("pattern_assignments.delete", ADMIN, True),
    ("pattern_assignments.delete", ANALYST, False),
    ("pattern_assignments.delete", ESS, False),
]


@pytest.mark.parametrize("cell,role,allowed", MATRIX)
def test_b06_permission_matrix(cell: str, role: str, allowed: bool) -> None:
    assert permission_allowed(role, cell) is allowed
