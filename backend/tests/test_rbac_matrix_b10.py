# SPDX-License-Identifier: Apache-2.0
"""B10 RBAC matrix for setup/config permissions."""

from __future__ import annotations

import pytest
from libreschedule.core.permissions import ADMIN, ANALYST, ESS, permission_allowed

MATRIX = [
    ("setup.read", ADMIN, True),
    ("setup.read", ANALYST, False),
    ("setup.read", ESS, False),
    ("setup.write", ADMIN, True),
    ("setup.write", ANALYST, False),
    ("setup.write", ESS, False),
    ("config.export", ADMIN, True),
    ("config.export", ANALYST, False),
    ("config.export", ESS, False),
    ("config.apply", ADMIN, True),
    ("config.apply", ANALYST, False),
    ("config.apply", ESS, False),
]


@pytest.mark.parametrize("cell,role,allowed", MATRIX)
def test_b10_permission_matrix(cell: str, role: str, allowed: bool) -> None:
    assert permission_allowed(role, cell) is allowed
