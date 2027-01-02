# SPDX-License-Identifier: Apache-2.0
"""Demand templates (V06-S2).

Revision ID: 0018_demand_templates
Revises: 0017_demand_history_intervals
Create Date: 2026-01-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_demand_templates"
down_revision: str | None = "0017_demand_history_intervals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "demand_templates",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "site_id",
            sa.BigInteger(),
            sa.ForeignKey("sites.id", name="fk_demand_templates_site_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "team_id",
            sa.BigInteger(),
            sa.ForeignKey("teams.id", name="fk_demand_templates_team_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_by",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_demand_templates_created_by", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "site_id", "team_id", "name", name="uq_demand_templates_site_team_name"
        ),
    )
    op.create_index("ix_demand_templates_team", "demand_templates", ["team_id"])

    op.create_table(
        "demand_template_rows",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "template_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "demand_templates.id",
                name="fk_demand_template_rows_template_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("day_of_week", sa.Integer(), nullable=False),
        sa.Column(
            "job_role_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "job_roles.id", name="fk_demand_template_rows_job_role_id", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column(
            "shift_block_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "shift_blocks.id",
                name="fk_demand_template_rows_shift_block_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column("interval_start_minutes", sa.Integer(), nullable=True),
        sa.Column("required_headcount", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "day_of_week >= 0 AND day_of_week <= 6",
            name="ck_demand_template_rows_day_of_week",
        ),
        sa.CheckConstraint(
            "required_headcount >= 0 AND required_headcount <= 1000",
            name="ck_demand_template_rows_headcount_bounds",
        ),
        sa.CheckConstraint(
            "interval_start_minutes IS NULL OR "
            "(interval_start_minutes >= 0 AND interval_start_minutes < 1440 "
            "AND interval_start_minutes % 30 = 0)",
            name="ck_demand_template_rows_interval_bounds",
        ),
    )
    op.create_index("ix_demand_template_rows_template", "demand_template_rows", ["template_id"])
    # Enforce duplicate grain including NULL interval (daily rows).
    op.execute(
        """
        CREATE UNIQUE INDEX uq_demand_template_rows_grain
        ON demand_template_rows (
            template_id, day_of_week, job_role_id, shift_block_id,
            COALESCE(interval_start_minutes, -1)
        )
        """
    )


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
