# SPDX-License-Identifier: Apache-2.0
from libreschedule.services.imports import ADAPTERS


def test_b13_registry_contains_14_in_scope_types() -> None:
    expected = {
        "sites",
        "teams",
        "job_roles",
        "skills",
        "shift_blocks",
        "shift_templates",
        "shift_patterns",
        "pattern_slots",
        "employees",
        "employee_skills",
        "pattern_assignments",
        "availability",
        "time_off",
        "users",
    }
    for t in expected:
        assert t in ADAPTERS, t
    # out of scope still present but unsupported
    assert "demand_history" in ADAPTERS
    assert "attendance" in ADAPTERS
    assert "holidays" in ADAPTERS
