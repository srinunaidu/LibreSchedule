# SPDX-License-Identifier: Apache-2.0
"""AC-B02-1: migration creates the five tables and seeds the three roles."""

from __future__ import annotations

import contextlib
import io

from alembic import command
from alembic.config import Config
from libreschedule.db import find_alembic_ini

EXPECTED_TABLES = ["roles", "users", "sessions", "user_tokens", "audit_log", "jobs"]
EXPECTED_ROLES = ["admin", "analyst", "manager", "ess"]


def _generate_upgrade_sql() -> str:
    config = Config(str(find_alembic_ini()))
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        command.upgrade(config, "head", sql=True)
    return buffer.getvalue()


def test_ac_b02_1_offline_upgrade_creates_all_tables() -> None:
    sql = _generate_upgrade_sql()
    for table in EXPECTED_TABLES:
        assert f"CREATE TABLE {table}" in sql, table


def test_ac_b02_1_offline_upgrade_seeds_roles() -> None:
    sql = _generate_upgrade_sql()
    for role in EXPECTED_ROLES:
        assert f"'{role}'" in sql, role
    assert "INSERT INTO roles" in sql


def test_ac_b02_1_audit_log_is_append_only_via_trigger() -> None:
    sql = _generate_upgrade_sql()
    assert "CREATE TRIGGER audit_log_no_update_delete" in sql
    assert "BEFORE UPDATE OR DELETE ON audit_log" in sql


def test_b06_employee_id_fk_lands_in_workforce_migration() -> None:
    # B06 adds the FK from users.employee_id to employees (reserved in B02).
    sql = _generate_upgrade_sql()
    assert "employee_id BIGINT" in sql
    assert "REFERENCES employees" in sql
    assert "fk_users_employee_id" in sql


def test_ac_b04_1_jobs_migration_has_constraints_and_indexes() -> None:
    sql = _generate_upgrade_sql()
    assert "CREATE TABLE jobs" in sql
    for col in [
        "kind",
        "payload",
        "result",
        "scope_key",
        "idempotency_key",
        "priority",
        "status",
        "attempts",
        "max_attempts",
        "run_after",
        "locked_by",
        "locked_at",
        "heartbeat_at",
        "progress_pct",
        "progress_message",
        "cancel_requested",
        "error",
        "created_by",
        "created_at",
        "updated_at",
        "started_at",
        "finished_at",
    ]:
        assert col in sql, col
    assert "ck_jobs_status" in sql
    assert "ck_jobs_progress_pct" in sql
    assert "uq_jobs_idempotency_key" in sql
    assert "uq_jobs_active_scope" in sql
    assert "ix_jobs_status_priority_run_after" in sql
    assert "REFERENCES users" in sql


def test_ac_b09_1_time_off_migration_0010_has_tables_constraints_indexes() -> None:
    sql = _generate_upgrade_sql()
    # tables
    for table in ["time_off_types", "time_off_requests", "time_off_days", "notifications"]:
        assert f"CREATE TABLE {table}" in sql, table
    # enums
    assert "CREATE TYPE time_off_status" in sql
    assert "CREATE TYPE partial_day" in sql
    # key constraints/indexes
    assert "uq_time_off_types_code" in sql
    assert "ck_time_off_requests_date_range" in sql
    assert "ck_time_off_requests_partial_single_day" in sql
    assert "uq_time_off_days_employee_date_approved" in sql
    assert "ix_time_off_requests_employee_start" in sql
    assert "ix_time_off_requests_status_start" in sql
    assert "ix_time_off_days_date" in sql
    assert "ix_notifications_user_read_created" in sql
    # FKs
    assert "fk_time_off_requests_employee_id" in sql
    assert "fk_time_off_requests_type_id" in sql
    assert "fk_time_off_requests_decided_by" in sql
    assert "fk_time_off_days_request_id" in sql


def test_ac_b16_1_schedules_migration_0014_has_tables_constraints_indexes() -> None:
    sql = _generate_upgrade_sql()
    for table in ["schedules", "schedule_assignments", "solver_runs", "schedule_change_requests"]:
        assert f"CREATE TABLE {table}" in sql, table
    # enums
    assert "CREATE TYPE schedule_status" in sql
    assert "CREATE TYPE change_request_kind" in sql
    assert "CREATE TYPE change_request_status" in sql
    # key constraints/indexes
    assert "uq_schedules_site_week_version" in sql
    assert "uq_schedules_site_week_active" in sql
    assert "ck_schedules_week_start_monday" in sql
    assert "ix_schedule_assignments_schedule_date" in sql
    assert "ix_schedule_assignments_employee_date" in sql
    assert "uq_schedule_assignments_employee_day" in sql
    assert "ix_solver_runs_schedule_id" in sql
    assert "ix_schedule_change_requests_status_created" in sql
    assert "ix_schedule_change_requests_employee_status" in sql
    # FKs
    assert "fk_schedules_site_id" in sql
    assert "fk_schedule_assignments_schedule_id" in sql
    assert "fk_schedule_change_requests_employee_id" in sql


def test_integrity_migration_links_schedule_solver_run() -> None:
    sql = _generate_upgrade_sql()
    assert "fk_schedules_solver_run_id" in sql
    assert "REFERENCES solver_runs" in sql
    assert "ix_schedules_solver_run_id" in sql
    assert "ALTER TYPE import_type ADD VALUE IF NOT EXISTS 'holidays'" in sql
