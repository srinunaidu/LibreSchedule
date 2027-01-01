# SPDX-License-Identifier: Apache-2.0
"""Schedule store, assignments, solver runs, and change requests (B16).

Revision ID: 0014_schedules
Revises: 0013_forecasting
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014_schedules"
down_revision: str | None = "0013_forecasting"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEDULE_STATUS = postgresql.ENUM(
    "draft", "published", "archived", "superseded", name="schedule_status", create_type=False
)
CHANGE_REQUEST_KIND = postgresql.ENUM(
    "availability_change", "time_off_touch", name="change_request_kind", create_type=False
)
CHANGE_REQUEST_STATUS = postgresql.ENUM(
    "pending_review",
    "approved",
    "rejected",
    "cancelled",
    name="change_request_status",
    create_type=False,
)


def upgrade() -> None:
    op.execute("CREATE TYPE schedule_status AS ENUM ('draft','published','archived','superseded')")
    op.execute("CREATE TYPE change_request_kind AS ENUM ('availability_change','time_off_touch')")
    op.execute(
        "CREATE TYPE change_request_status AS ENUM "
        "('pending_review','approved','rejected','cancelled')"
    )

    op.create_table(
        "schedules",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "site_id",
            sa.BigInteger(),
            sa.ForeignKey("sites.id", name="fk_schedules_site_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", SCHEDULE_STATUS, nullable=False, server_default="draft"),
        sa.Column(
            "supersedes_id",
            sa.BigInteger(),
            sa.ForeignKey("schedules.id", name="fk_schedules_supersedes_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("solver_run_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_by",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_schedules_created_by", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "published_by",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_schedules_published_by", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "EXTRACT(ISODOW FROM week_start) = 1", name="ck_schedules_week_start_monday"
        ),
        sa.UniqueConstraint(
            "site_id", "week_start", "version", name="uq_schedules_site_week_version"
        ),
    )
    op.create_index("ix_schedules_site_week", "schedules", ["site_id", "week_start"])
    op.create_index("ix_schedules_status", "schedules", ["status"])
    op.create_index(
        "uq_schedules_site_week_active",
        "schedules",
        ["site_id", "week_start"],
        unique=True,
        postgresql_where=sa.text("status IN ('draft','published')"),
    )

    op.create_table(
        "schedule_assignments",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "schedule_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "schedules.id", name="fk_schedule_assignments_schedule_id", ondelete="CASCADE"
            ),
            nullable=False,
        ),
        sa.Column(
            "employee_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "employees.id", name="fk_schedule_assignments_employee_id", ondelete="RESTRICT"
            ),
            nullable=True,
        ),
        sa.Column(
            "shift_template_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "shift_templates.id",
                name="fk_schedule_assignments_shift_template_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("locked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("source", sa.Text(), nullable=False, server_default="manual"),
        sa.Column(
            "created_by",
            sa.BigInteger(),
            sa.ForeignKey(
                "users.id", name="fk_schedule_assignments_created_by", ondelete="SET NULL"
            ),
            nullable=True,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "ix_schedule_assignments_schedule_date", "schedule_assignments", ["schedule_id", "date"]
    )
    op.create_index(
        "ix_schedule_assignments_employee_date", "schedule_assignments", ["employee_id", "date"]
    )
    op.create_index(
        "uq_schedule_assignments_employee_day",
        "schedule_assignments",
        ["schedule_id", "employee_id", "date"],
        unique=True,
        postgresql_where=sa.text("employee_id IS NOT NULL"),
    )
    # Prevent duplicate open-shift rows for same schedule/date/template when employee is null.
    op.create_index(
        "uq_schedule_assignments_open_shift",
        "schedule_assignments",
        ["schedule_id", "date", "shift_template_id"],
        unique=True,
        postgresql_where=sa.text("employee_id IS NULL"),
    )

    # DB-level enforcement: assignment date must fall within the schedule week.
    # A CHECK cannot reference another table, so use a trigger.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION check_schedule_assignment_date_in_week()
        RETURNS trigger AS $$
        DECLARE
            ws date;
        BEGIN
            SELECT week_start INTO ws FROM schedules WHERE id = NEW.schedule_id;
            IF ws IS NULL THEN
                RAISE EXCEPTION 'schedule % not found for assignment', NEW.schedule_id;
            END IF;
            IF NEW.date < ws OR NEW.date > (ws + 6) THEN
                RAISE EXCEPTION 'assignment date % is outside schedule week %..%',
                    NEW.date, ws, (ws + 6)
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_schedule_assignment_date_in_week
        BEFORE INSERT OR UPDATE OF schedule_id, date
        ON schedule_assignments
        FOR EACH ROW
        EXECUTE FUNCTION check_schedule_assignment_date_in_week();
        """
    )

    op.create_table(
        "solver_runs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "schedule_id",
            sa.BigInteger(),
            sa.ForeignKey("schedules.id", name="fk_solver_runs_schedule_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "site_id",
            sa.BigInteger(),
            sa.ForeignKey("sites.id", name="fk_solver_runs_site_id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("week_start", sa.Date(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="queued"),
        sa.Column(
            "params",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("solver_version", sa.Text(), nullable=True),
        sa.Column("objective_value", sa.Numeric(), nullable=True),
        sa.Column("stats", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_solver_runs_schedule_id", "solver_runs", ["schedule_id"])
    op.create_index("ix_solver_runs_site_week", "solver_runs", ["site_id", "week_start"])
    op.create_index("ix_solver_runs_status", "solver_runs", ["status"])

    op.create_table(
        "schedule_change_requests",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "site_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "sites.id", name="fk_schedule_change_requests_site_id", ondelete="RESTRICT"
            ),
            nullable=True,
        ),
        sa.Column(
            "schedule_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "schedules.id", name="fk_schedule_change_requests_schedule_id", ondelete="SET NULL"
            ),
            nullable=True,
        ),
        sa.Column("week_start", sa.Date(), nullable=True),
        sa.Column(
            "employee_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "employees.id", name="fk_schedule_change_requests_employee_id", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column("kind", CHANGE_REQUEST_KIND, nullable=False),
        sa.Column("status", CHANGE_REQUEST_STATUS, nullable=False, server_default="pending_review"),
        sa.Column("source_type", sa.Text(), nullable=True),
        sa.Column("source_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "requested_by_user_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "users.id", name="fk_schedule_change_requests_requested_by", ondelete="SET NULL"
            ),
            nullable=True,
        ),
        sa.Column(
            "decided_by_user_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "users.id", name="fk_schedule_change_requests_decided_by", ondelete="SET NULL"
            ),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "ix_schedule_change_requests_status_created",
        "schedule_change_requests",
        ["status", "created_at"],
    )
    op.create_index(
        "ix_schedule_change_requests_employee_status",
        "schedule_change_requests",
        ["employee_id", "status"],
    )
    op.create_index(
        "ix_schedule_change_requests_schedule_id", "schedule_change_requests", ["schedule_id"]
    )


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
