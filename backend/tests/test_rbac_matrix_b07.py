# SPDX-License-Identifier: Apache-2.0
"""B07 RBAC matrix for holidays/settings permissions."""

from __future__ import annotations

import pytest
from libreschedule.core.permissions import ADMIN, ANALYST, ESS, permission_allowed

MATRIX = [
    ("holidays.read", ADMIN, True),
    ("holidays.read", ANALYST, True),
    ("holidays.read", ESS, False),
    ("holidays.create", ADMIN, True),
    ("holidays.create", ANALYST, False),
    ("holidays.create", ESS, False),
    ("holidays.update", ADMIN, True),
    ("holidays.update", ANALYST, False),
    ("holidays.update", ESS, False),
    ("holidays.delete", ADMIN, True),
    ("holidays.delete", ANALYST, False),
    ("holidays.delete", ESS, False),
    ("settings.read", ADMIN, True),
    ("settings.read", ANALYST, True),
    ("settings.read", ESS, False),
    ("settings.update", ADMIN, True),
    ("settings.update", ANALYST, False),
    ("settings.update", ESS, False),
]


@pytest.mark.parametrize("cell,role,allowed", MATRIX)
def test_b07_permission_matrix(cell: str, role: str, allowed: bool) -> None:
    assert permission_allowed(role, cell) is allowed
