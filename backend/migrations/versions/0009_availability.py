# SPDX-License-Identifier: Apache-2.0
"""Availability rules and overrides (B08).

Creates availability_rules and availability_overrides. Forward-only.

Revision ID: 0009_availability
Revises: 0008_holidays_settings
Create Date: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_availability"
down_revision: str | None = "0008_holidays_settings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RULE_KIND = postgresql.ENUM(
    "available",
    "unavailable",
    name="rule_kind",
    create_type=False,
)


def upgrade() -> None:
    op.execute("CREATE TYPE rule_kind AS ENUM ('available', 'unavailable')")

    op.create_table(
        "availability_rules",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "employee_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "employees.id", name="fk_availability_rules_employee_id", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column("weekday", sa.SmallInteger(), nullable=False),
        sa.Column("kind", RULE_KIND, nullable=False),
        sa.Column("start_time", sa.Time(), nullable=True),
        sa.Column("end_time", sa.Time(), nullable=True),
        sa.CheckConstraint("weekday >= 1 AND weekday <= 7", name="ck_availability_rules_weekday"),
        sa.CheckConstraint(
            "(start_time IS NULL) = (end_time IS NULL)",
            name="ck_availability_rules_time_pair",
        ),
        sa.CheckConstraint(
            "start_time IS NULL OR start_time < end_time",
            name="ck_availability_rules_time_order",
        ),
        sa.UniqueConstraint(
            "employee_id",
            "weekday",
            "kind",
            "start_time",
            "end_time",
            name="uq_availability_rules_window",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(
        "ix_availability_rules_employee_weekday",
        "availability_rules",
        ["employee_id", "weekday"],
    )

    op.create_table(
        "availability_overrides",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "employee_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "employees.id", name="fk_availability_overrides_employee_id", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("kind", RULE_KIND, nullable=False),
        sa.Column("start_time", sa.Time(), nullable=True),
        sa.Column("end_time", sa.Time(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_by",
            sa.BigInteger(),
            sa.ForeignKey(
                "users.id", name="fk_availability_overrides_created_by", ondelete="SET NULL"
            ),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "(start_time IS NULL) = (end_time IS NULL)",
            name="ck_availability_overrides_time_pair",
        ),
        sa.CheckConstraint(
            "start_time IS NULL OR start_time < end_time",
            name="ck_availability_overrides_time_order",
        ),
        sa.UniqueConstraint(
            "employee_id",
            "date",
            "kind",
            name="uq_availability_overrides_employee_date_kind",
        ),
    )
    op.create_index(
        "ix_availability_overrides_employee_date",
        "availability_overrides",
        ["employee_id", "date"],
    )


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
