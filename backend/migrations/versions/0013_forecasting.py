# SPDX-License-Identifier: Apache-2.0
"""Forecasting tables (B15).

Revision ID: 0013_forecasting
Revises: 0012_demand_history
Create Date: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013_forecasting"
down_revision: str | None = "0012_demand_history"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FORECAST_METHOD = postgresql.ENUM(
    "dow_trend",
    "dow_median",
    "override",
    name="forecast_method",
    create_type=False,
)


def upgrade() -> None:
    op.execute("CREATE TYPE forecast_method AS ENUM ('dow_trend','dow_median','override')")

    op.create_table(
        "forecast_runs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "site_id",
            sa.BigInteger(),
            sa.ForeignKey("sites.id", name="fk_forecast_runs_site_id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("horizon_start", sa.Date(), nullable=False),
        sa.Column("horizon_end", sa.Date(), nullable=False),
        sa.Column("method", FORECAST_METHOD, nullable=False),
        sa.Column(
            "params",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("wmape", sa.Numeric(), nullable=True),
        sa.Column("mae", sa.Numeric(), nullable=True),
        sa.Column("bias", sa.Numeric(), nullable=True),
        sa.Column(
            "created_by",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_forecast_runs_created_by", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("horizon_end >= horizon_start", name="ck_forecast_runs_horizon_order"),
    )
    op.create_index(
        "ix_forecast_runs_site_created_at",
        "forecast_runs",
        ["site_id", sa.text("created_at DESC")],
    )

    op.create_table(
        "forecasts",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "run_id",
            sa.BigInteger(),
            sa.ForeignKey("forecast_runs.id", name="fk_forecasts_run_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "team_id",
            sa.BigInteger(),
            sa.ForeignKey("teams.id", name="fk_forecasts_team_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "job_role_id",
            sa.BigInteger(),
            sa.ForeignKey("job_roles.id", name="fk_forecasts_job_role_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "shift_block_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "shift_blocks.id", name="fk_forecasts_shift_block_id", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("required_headcount", sa.Integer(), nullable=False),
        sa.Column("p10", sa.Numeric(), nullable=False),
        sa.Column("p90", sa.Numeric(), nullable=False),
        sa.Column("method", FORECAST_METHOD, nullable=False),
        sa.CheckConstraint(
            "required_headcount >= 0", name="ck_forecasts_required_headcount_nonneg"
        ),
        sa.CheckConstraint("p10 <= p90", name="ck_forecasts_interval_order"),
        sa.UniqueConstraint(
            "run_id",
            "team_id",
            "job_role_id",
            "shift_block_id",
            "date",
            name="uq_forecasts_run_grain_date",
        ),
    )
    op.create_index("ix_forecasts_team_date", "forecasts", ["team_id", "date"])
    op.create_index("ix_forecasts_run_id", "forecasts", ["run_id"])

    op.create_table(
        "forecast_overrides",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "team_id",
            sa.BigInteger(),
            sa.ForeignKey("teams.id", name="fk_forecast_overrides_team_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "job_role_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "job_roles.id", name="fk_forecast_overrides_job_role_id", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column(
            "shift_block_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "shift_blocks.id",
                name="fk_forecast_overrides_shift_block_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("required_headcount", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_by",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_forecast_overrides_created_by", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "required_headcount >= 0",
            name="ck_forecast_overrides_required_headcount_nonneg",
        ),
        sa.UniqueConstraint(
            "team_id",
            "job_role_id",
            "shift_block_id",
            "date",
            name="uq_forecast_overrides_grain_date",
        ),
    )
    op.create_index("ix_forecast_overrides_team_date", "forecast_overrides", ["team_id", "date"])

    op.create_table(
        "forecast_evaluations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "run_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "forecast_runs.id", name="fk_forecast_evaluations_run_id", ondelete="CASCADE"
            ),
            nullable=False,
        ),
        sa.Column(
            "team_id",
            sa.BigInteger(),
            sa.ForeignKey("teams.id", name="fk_forecast_evaluations_team_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "job_role_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "job_roles.id", name="fk_forecast_evaluations_job_role_id", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column(
            "shift_block_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "shift_blocks.id",
                name="fk_forecast_evaluations_shift_block_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column("eval_date", sa.Date(), nullable=False),
        sa.Column("predicted", sa.Numeric(), nullable=False),
        sa.Column("actual", sa.Integer(), nullable=False),
        sa.Column("abs_error", sa.Numeric(), nullable=False),
        sa.UniqueConstraint(
            "run_id",
            "team_id",
            "job_role_id",
            "shift_block_id",
            "eval_date",
            name="uq_forecast_evaluations_run_grain_date",
        ),
    )
    op.create_index("ix_forecast_evaluations_run_id", "forecast_evaluations", ["run_id"])


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
