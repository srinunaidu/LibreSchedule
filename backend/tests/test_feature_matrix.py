# SPDX-License-Identifier: Apache-2.0
"""Static feature-matrix guards for the prioritized P0/P1 build list."""

from __future__ import annotations

from libreschedule.core.jobs import register_builtin_handlers, registered_kinds
from libreschedule.models import ALERT_KINDS
from libreschedule.services.imports import ADAPTERS, TEMPLATES
from libreschedule.services.job_schedules import SCHEDULE_KINDS

CORE_IMPORT_TYPES = {
    "sites",
    "teams",
    "job_roles",
    "skills",
    "shift_blocks",
    "shift_templates",
    "shift_patterns",
    "pattern_slots",
    "holidays",
    "employees",
    "employee_skills",
    "pattern_assignments",
    "availability",
    "time_off",
    "demand_history",
    "users",
}


def test_all_sixteen_core_import_types_have_adapters_and_templates() -> None:
    missing_adapters = CORE_IMPORT_TYPES - set(ADAPTERS)
    missing_templates = CORE_IMPORT_TYPES - set(TEMPLATES)
    assert missing_adapters == set()
    assert missing_templates == set()
    for name in CORE_IMPORT_TYPES:
        assert ADAPTERS[name].__class__.__name__ != "_UnsupportedAdapter", name
        assert ADAPTERS[name].import_type == name


def test_attendance_import_remains_flag_gated_unsupported() -> None:
    assert ADAPTERS["attendance"].__class__.__name__ == "_UnsupportedAdapter"


def test_alert_evaluate_job_is_registered_and_schedulable() -> None:
    register_builtin_handlers()
    assert "alerts.evaluate" in registered_kinds()
    assert "alerts.evaluate" in SCHEDULE_KINDS
    assert "schedule.auto_publish" in SCHEDULE_KINDS
    assert "schedule.stale_draft_cleanup" in SCHEDULE_KINDS
    assert "schedule.shift_reminders" in SCHEDULE_KINDS


def test_foundation_alert_kinds_are_complete() -> None:
    assert set(ALERT_KINDS) == {
        "coverage_below",
        "forecast_wmape_above",
        "overtime_above",
        "fairness_spread_above",
        "open_shifts_above",
    }
