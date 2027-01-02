# SPDX-License-Identifier: Apache-2.0
"""Demand history intervals (V06-S1).

Revision ID: 0017_demand_history_intervals
Revises: 0015_swap_requests
Create Date: 2026-01-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_demand_history_intervals"
down_revision: str | None = "0016_integrity_constraints"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "demand_history_intervals",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "team_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "teams.id",
                name="fk_demand_history_intervals_team_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column(
            "job_role_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "job_roles.id",
                name="fk_demand_history_intervals_job_role_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column(
            "shift_block_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "shift_blocks.id",
                name="fk_demand_history_intervals_shift_block_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("interval_start_minutes", sa.Integer(), nullable=False),
        sa.Column("required_headcount", sa.Integer(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column(
            "updated_by",
            sa.BigInteger(),
            sa.ForeignKey(
                "users.id",
                name="fk_demand_history_intervals_updated_by",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "required_headcount >= 0 AND required_headcount <= 1000",
            name="ck_demand_history_intervals_headcount_bounds",
        ),
        sa.CheckConstraint(
            "interval_start_minutes >= 0 AND interval_start_minutes < 1440 "
            "AND interval_start_minutes % 30 = 0",
            name="ck_demand_history_intervals_start_bounds",
        ),
        sa.CheckConstraint(
            "source IN ('manual', 'import', 'generated')",
            name="ck_demand_history_intervals_source",
        ),
        sa.UniqueConstraint(
            "team_id",
            "job_role_id",
            "shift_block_id",
            "date",
            "interval_start_minutes",
            name="uq_demand_history_intervals_grain",
        ),
    )
    op.create_index("ix_demand_history_intervals_date", "demand_history_intervals", ["date"])
    op.create_index(
        "ix_demand_history_intervals_team_date",
        "demand_history_intervals",
        ["team_id", "date"],
    )


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
