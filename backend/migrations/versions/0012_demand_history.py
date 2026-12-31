# SPDX-License-Identifier: Apache-2.0
"""Demand history (B14).

Revision ID: 0012_demand_history
Revises: 0011_imports
Create Date: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_demand_history"
down_revision: str | None = "0011_imports"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "demand_history",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "team_id",
            sa.BigInteger(),
            sa.ForeignKey("teams.id", name="fk_demand_history_team_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "job_role_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "job_roles.id", name="fk_demand_history_job_role_id", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column(
            "shift_block_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "shift_blocks.id", name="fk_demand_history_shift_block_id", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("required_headcount", sa.Integer(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column(
            "updated_by",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_demand_history_updated_by", ondelete="SET NULL"),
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
            name="ck_demand_history_required_headcount_bounds",
        ),
        sa.CheckConstraint("source IN ('manual', 'import')", name="ck_demand_history_source"),
        sa.UniqueConstraint(
            "team_id",
            "job_role_id",
            "shift_block_id",
            "date",
            name="uq_demand_history_grain",
        ),
    )
    op.create_index("ix_demand_history_date", "demand_history", ["date"])
    op.create_index("ix_demand_history_team_date", "demand_history", ["team_id", "date"])


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
