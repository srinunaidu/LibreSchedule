# SPDX-License-Identifier: Apache-2.0
"""Schema integrity guards: auto-generated IDs and interlinked foreign keys."""

from __future__ import annotations

from libreschedule import models  # noqa: F401 - ensure metadata is complete
from libreschedule.db import Base

# Non-FK identifiers: polymorphic references and correlation-id strings.
POLYMORPHIC_ID_COLUMNS = {
    ("audit_log", "resource_id"),
    ("audit_log", "request_id"),
    ("schedule_change_requests", "source_id"),
    # Append-only schedule audit snapshot references (must survive deletion).
    ("schedule_edit_audits", "request_id"),
    ("schedule_edit_audits", "schedule_id"),
    ("schedule_edit_audits", "site_id"),
    ("schedule_edit_audits", "assignment_id"),
    ("schedule_edit_audits", "actor_user_id"),
}


def test_all_surrogate_id_primary_keys_are_identity_columns() -> None:
    missing: list[str] = []
    for table in Base.metadata.tables.values():
        if "id" not in table.columns:
            continue
        col = table.columns["id"]
        if not col.primary_key or getattr(col, "identity", None) is None:
            missing.append(f"{table.name}.id")
    assert missing == []


def test_every_foreign_key_style_id_column_is_linked() -> None:
    missing: list[str] = []
    for table in Base.metadata.tables.values():
        for col in table.columns:
            if not col.name.endswith("_id") or col.name == "id":
                continue
            if col.primary_key or col.foreign_keys:
                continue
            if (table.name, col.name) in POLYMORPHIC_ID_COLUMNS:
                continue
            missing.append(f"{table.name}.{col.name}")
    assert missing == []


def test_key_interlinks_have_explicit_foreign_keys() -> None:
    users = Base.metadata.tables["users"]
    user_employee_fks = users.columns["employee_id"].foreign_keys
    assert any(fk.target_fullname == "employees.id" for fk in user_employee_fks)
    schedules = Base.metadata.tables["schedules"]
    solver_fks = schedules.columns["solver_run_id"].foreign_keys
    assert any(fk.target_fullname == "solver_runs.id" for fk in solver_fks)
