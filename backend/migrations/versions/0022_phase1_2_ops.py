# SPDX-License-Identifier: Apache-2.0
"""Phase 1/2: manager scopes, publish approval, audit hash chain.

Revision ID: 0022_phase1_2_ops
Revises: 0021_report_runs
Create Date: 2027-01-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022_phase1_2_ops"
down_revision: str | None = "0021_report_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "manager_scopes",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("site_id", sa.BigInteger(), nullable=True),
        sa.Column("team_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_manager_scopes_user_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["site_id"], ["sites.id"], name="fk_manager_scopes_site_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["team_id"], ["teams.id"], name="fk_manager_scopes_team_id", ondelete="CASCADE"
        ),
        sa.CheckConstraint(
            "(site_id IS NOT NULL) <> (team_id IS NOT NULL)",
            name="ck_manager_scopes_one_target",
        ),
    )
    op.create_index("ix_manager_scopes_user_id", "manager_scopes", ["user_id"])
    op.create_index(
        "uq_manager_scopes_user_site",
        "manager_scopes",
        ["user_id", "site_id"],
        unique=True,
        postgresql_where=sa.text("site_id IS NOT NULL"),
    )
    op.create_index(
        "uq_manager_scopes_user_team",
        "manager_scopes",
        ["user_id", "team_id"],
        unique=True,
        postgresql_where=sa.text("team_id IS NOT NULL"),
    )

    op.execute("ALTER TYPE schedule_status ADD VALUE IF NOT EXISTS 'pending_approval'")
    op.add_column(
        "schedules",
        sa.Column("submitted_by", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "schedules",
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("schedules", sa.Column("approval_note", sa.Text(), nullable=True))
    op.create_foreign_key(
        "fk_schedules_submitted_by",
        "schedules",
        "users",
        ["submitted_by"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column("schedule_edit_audits", sa.Column("prev_hash", sa.Text(), nullable=True))
    op.add_column("schedule_edit_audits", sa.Column("entry_hash", sa.Text(), nullable=True))
    op.create_index("ix_schedule_edit_audits_entry_hash", "schedule_edit_audits", ["entry_hash"])


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
