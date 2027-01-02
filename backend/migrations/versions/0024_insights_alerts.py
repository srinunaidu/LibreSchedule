# SPDX-License-Identifier: Apache-2.0
"""Insights & alerts: alert_rules (B24).

Revision ID: 0024_insights_alerts
Revises: 0023_fk_hardening
Create Date: 2027-01-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0024_insights_alerts"
down_revision: str | None = "0023_fk_hardening"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "alert_rules",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column(
            "scope",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("threshold", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "updated_by",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_alert_rules_updated_by", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "kind IN ('coverage_below','forecast_wmape_above','overtime_above',"
            "'fairness_spread_above','open_shifts_above')",
            name="ck_alert_rules_kind",
        ),
        sa.UniqueConstraint("kind", "scope", name="uq_alert_rules_kind_scope"),
    )
    op.create_index("ix_alert_rules_enabled", "alert_rules", ["enabled"])


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
