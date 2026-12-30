# SPDX-License-Identifier: Apache-2.0
"""AC-B05-6: RBAC matrix for org config resources."""

from __future__ import annotations

import pytest
from libreschedule.core.permissions import ADMIN, ANALYST, ESS, PERMISSIONS, permission_allowed

RESOURCES = [
    "sites",
    "teams",
    "job_roles",
    "skills",
    "shift_blocks",
    "shift_templates",
    "shift_patterns",
]


def _cases() -> list[tuple[str, str, bool]]:
    cases: list[tuple[str, str, bool]] = []
    for r in RESOURCES:
        for action, admin_ok, analyst_ok, ess_ok in [
            ("read", True, True, False),
            ("create", True, True, False),
            ("update", True, True, False),
            ("archive", True, False, False),
        ]:
            cases.extend(
                [
                    (f"{r}.{action}", ADMIN, admin_ok),
                    (f"{r}.{action}", ANALYST, analyst_ok),
                    (f"{r}.{action}", ESS, ess_ok),
                ]
            )
    return cases


@pytest.mark.parametrize("cell,role,allowed", _cases())
def test_ac_b05_6_matrix(cell: str, role: str, allowed: bool) -> None:
    assert permission_allowed(role, cell) is allowed, f"{role} on {cell}"


def test_b05_cells_declared() -> None:
    for r in RESOURCES:
        for action in ("read", "create", "update", "archive"):
            assert f"{r}.{action}" in PERMISSIONS
