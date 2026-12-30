# SPDX-License-Identifier: Apache-2.0
"""Org configuration (B05).

Creates sites, teams, job_roles, skills, shift_blocks, shift_templates,
shift_patterns, shift_pattern_slots. Forward-only.

Revision ID: 0005_org_config
Revises: 0004_jobs
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_org_config"
down_revision: str | None = "0004_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts_cols() -> list[sa.Column[object]]:
    return [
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
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "sites",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("timezone", sa.Text(), nullable=False),
        sa.Column("address", sa.Text(), nullable=True),
        *_ts_cols(),
        sa.UniqueConstraint("code", name="uq_sites_code"),
    )

    op.create_table(
        "teams",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "site_id",
            sa.BigInteger(),
            sa.ForeignKey("sites.id", name="fk_teams_site_id"),
            nullable=False,
        ),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        *_ts_cols(),
        sa.UniqueConstraint("site_id", "code", name="uq_teams_site_code"),
    )
    op.create_index("ix_teams_site_id", "teams", ["site_id"])

    op.create_table(
        "job_roles",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        *_ts_cols(),
        sa.UniqueConstraint("code", name="uq_job_roles_code"),
    )

    op.create_table(
        "skills",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        *_ts_cols(),
        sa.UniqueConstraint("code", name="uq_skills_code"),
    )

    op.create_table(
        "shift_blocks",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "site_id",
            sa.BigInteger(),
            sa.ForeignKey("sites.id", name="fk_shift_blocks_site_id"),
            nullable=False,
        ),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("window_start", sa.Time(), nullable=False),
        sa.Column("window_end", sa.Time(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        *_ts_cols(),
        sa.UniqueConstraint("site_id", "code", name="uq_shift_blocks_site_code"),
    )
    op.create_index("ix_shift_blocks_site_id", "shift_blocks", ["site_id"])

    op.create_table(
        "shift_templates",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "site_id",
            sa.BigInteger(),
            sa.ForeignKey("sites.id", name="fk_shift_templates_site_id"),
            nullable=False,
        ),
        sa.Column(
            "shift_block_id",
            sa.BigInteger(),
            sa.ForeignKey("shift_blocks.id", name="fk_shift_templates_block_id"),
            nullable=False,
        ),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("break_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("crosses_midnight", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "required_skill_id",
            sa.BigInteger(),
            sa.ForeignKey("skills.id", name="fk_shift_templates_required_skill_id"),
            nullable=True,
        ),
        *_ts_cols(),
        sa.UniqueConstraint("site_id", "code", name="uq_shift_templates_site_code"),
        sa.CheckConstraint(
            "duration_minutes > 0 AND duration_minutes <= 1440", name="ck_shift_templates_duration"
        ),
        sa.CheckConstraint(
            "break_minutes >= 0 AND break_minutes < duration_minutes",
            name="ck_shift_templates_break",
        ),
    )
    op.create_index("ix_shift_templates_site_id", "shift_templates", ["site_id"])
    op.create_index("ix_shift_templates_block_id", "shift_templates", ["shift_block_id"])

    op.create_table(
        "shift_patterns",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "site_id",
            sa.BigInteger(),
            sa.ForeignKey("sites.id", name="fk_shift_patterns_site_id"),
            nullable=False,
        ),
        sa.Column(
            "team_id",
            sa.BigInteger(),
            sa.ForeignKey("teams.id", name="fk_shift_patterns_team_id"),
            nullable=True,
        ),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("cycle_weeks", sa.Integer(), nullable=False),
        sa.Column("anchor_date", sa.Date(), nullable=False),
        *_ts_cols(),
        sa.UniqueConstraint("site_id", "code", name="uq_shift_patterns_site_code"),
        sa.CheckConstraint(
            "cycle_weeks >= 1 AND cycle_weeks <= 8", name="ck_shift_patterns_cycle_weeks"
        ),
    )
    op.create_index("ix_shift_patterns_site_id", "shift_patterns", ["site_id"])

    op.create_table(
        "shift_pattern_slots",
        sa.Column(
            "pattern_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "shift_patterns.id", name="fk_shift_pattern_slots_pattern_id", ondelete="CASCADE"
            ),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("week_index", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("weekday", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "shift_template_id",
            sa.BigInteger(),
            sa.ForeignKey("shift_templates.id", name="fk_shift_pattern_slots_template_id"),
            nullable=True,
        ),
        sa.CheckConstraint("week_index >= 0", name="ck_shift_pattern_slots_week_index"),
        sa.CheckConstraint("weekday >= 1 AND weekday <= 7", name="ck_shift_pattern_slots_weekday"),
    )


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
