# SPDX-License-Identifier: Apache-2.0
"""Job schedules (V06-S5).

Revision ID: 0019_job_schedules
Revises: 0018_demand_templates
Create Date: 2026-01-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0019_job_schedules"
down_revision: str | None = "0018_demand_templates"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job_schedules",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(length=128), nullable=False),
        sa.Column("schedule_type", sa.String(length=16), nullable=False),
        sa.Column("cron_expr", sa.Text(), nullable=True),
        sa.Column("interval_minutes", sa.Integer(), nullable=True),
        sa.Column("timezone", sa.Text(), nullable=False, server_default=sa.text("'UTC'")),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "misfire_policy",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'skip'"),
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_dispatched_slot", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "last_job_id",
            sa.BigInteger(),
            sa.ForeignKey("jobs.id", name="fk_job_schedules_last_job_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("last_status", sa.Text(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("locked_by", sa.String(length=255), nullable=True),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_job_schedules_created_by", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("name", name="uq_job_schedules_name"),
        sa.CheckConstraint(
            "schedule_type IN ('cron', 'interval')",
            name="ck_job_schedules_schedule_type",
        ),
        sa.CheckConstraint(
            "misfire_policy IN ('skip', 'run_once')",
            name="ck_job_schedules_misfire_policy",
        ),
        sa.CheckConstraint(
            "(schedule_type = 'interval' AND interval_minutes IS NOT NULL "
            "AND interval_minutes > 0) "
            "OR (schedule_type = 'cron' AND cron_expr IS NOT NULL)",
            name="ck_job_schedules_spec",
        ),
    )
    op.create_index(
        "ix_job_schedules_enabled_next_run_at",
        "job_schedules",
        ["enabled", "next_run_at"],
    )
    op.create_index("ix_job_schedules_kind", "job_schedules", ["kind"])


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
