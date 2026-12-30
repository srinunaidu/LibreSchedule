# SPDX-License-Identifier: Apache-2.0
"""B08 RBAC matrix for availability permissions."""

from __future__ import annotations

import pytest
from libreschedule.core.permissions import ADMIN, ANALYST, ESS, permission_allowed

MATRIX = [
    # on-behalf
    ("availability.read", ADMIN, True),
    ("availability.read", ANALYST, True),
    ("availability.read", ESS, False),
    ("availability.create", ADMIN, True),
    ("availability.create", ANALYST, False),
    ("availability.create", ESS, False),
    ("availability.update", ADMIN, True),
    ("availability.update", ANALYST, True),
    ("availability.update", ESS, False),
    ("availability.delete", ADMIN, True),
    ("availability.delete", ANALYST, False),
    ("availability.delete", ESS, False),
    # self
    ("availability.read_self", ADMIN, True),
    ("availability.read_self", ANALYST, True),
    ("availability.read_self", ESS, True),
    ("availability.create_self", ADMIN, True),
    ("availability.create_self", ANALYST, False),
    ("availability.create_self", ESS, True),
    ("availability.update_self", ADMIN, True),
    ("availability.update_self", ANALYST, True),
    ("availability.update_self", ESS, True),
    ("availability.delete_self", ADMIN, True),
    ("availability.delete_self", ANALYST, False),
    ("availability.delete_self", ESS, True),
]


@pytest.mark.parametrize("cell,role,allowed", MATRIX)
def test_b08_permission_matrix(cell: str, role: str, allowed: bool) -> None:
    assert permission_allowed(role, cell) is allowed
