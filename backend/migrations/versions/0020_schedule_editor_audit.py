# SPDX-License-Identifier: Apache-2.0
"""Manager role and complete Admin-only schedule edit audit.

Revision ID: 0020_schedule_editor_audit
Revises: 0019_job_schedules
Create Date: 2027-01-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import INET, JSONB

revision: str = "0020_schedule_editor_audit"
down_revision: str | None = "0019_job_schedules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO roles (code, name, description)
        VALUES ('manager', 'Manager', 'Advanced schedule editing and operational planning')
        ON CONFLICT (code) DO NOTHING
        """
    )
    op.create_table(
        "schedule_edit_audits",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("schedule_id", sa.BigInteger(), nullable=True),
        sa.Column("site_id", sa.BigInteger(), nullable=True),
        sa.Column("week_start", sa.Date(), nullable=True),
        sa.Column("assignment_id", sa.BigInteger(), nullable=True),
        sa.Column("edit_date", sa.Date(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("reason", sa.String(length=1000), nullable=True),
        sa.Column("before", JSONB(), nullable=True),
        sa.Column("after", JSONB(), nullable=True),
        sa.Column("actor_user_id", sa.BigInteger(), nullable=True),
        sa.Column("actor_role", sa.String(length=32), nullable=True),
        sa.Column("ip", INET(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_schedule_edit_audits_schedule_at",
        "schedule_edit_audits",
        ["schedule_id", "created_at"],
    )
    op.create_index(
        "ix_schedule_edit_audits_action_at",
        "schedule_edit_audits",
        ["action", "created_at"],
    )
    op.create_index(
        "ix_schedule_edit_audits_site_week",
        "schedule_edit_audits",
        ["site_id", "week_start"],
    )
    op.create_index(
        "ix_schedule_edit_audits_actor_at",
        "schedule_edit_audits",
        ["actor_user_id", "created_at"],
    )
    op.create_index(
        "ix_schedule_edit_audits_edit_date",
        "schedule_edit_audits",
        ["edit_date"],
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION schedule_edit_audits_append_only()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'schedule_edit_audits is append-only; UPDATE/DELETE are not allowed';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER schedule_edit_audits_no_update_delete
        BEFORE UPDATE OR DELETE ON schedule_edit_audits
        FOR EACH ROW EXECUTE FUNCTION schedule_edit_audits_append_only();
        """
    )


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
