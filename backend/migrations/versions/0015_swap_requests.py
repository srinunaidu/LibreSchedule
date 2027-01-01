# SPDX-License-Identifier: Apache-2.0
"""Swap requests, giveaways, and open-shift claims (B22).

Revision ID: 0015_swap_requests
Revises: 0014_schedules
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015_swap_requests"
down_revision: str | None = "0014_schedules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SWAP_KIND = postgresql.ENUM("swap", "giveaway", name="swap_kind", create_type=False)
SWAP_STATUS = postgresql.ENUM(
    "open",
    "accepted",
    "pending_approval",
    "approved",
    "declined",
    "withdrawn",
    "expired",
    name="swap_status",
    create_type=False,
)


def upgrade() -> None:
    op.execute("CREATE TYPE swap_kind AS ENUM ('swap','giveaway')")
    op.execute(
        "CREATE TYPE swap_status AS ENUM "
        "('open','accepted','pending_approval','approved','declined','withdrawn','expired')"
    )

    op.create_table(
        "swap_requests",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "schedule_id",
            sa.BigInteger(),
            sa.ForeignKey("schedules.id", name="fk_swap_requests_schedule_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "requester_employee_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "employees.id",
                name="fk_swap_requests_requester_employee_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column(
            "requester_assignment_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "schedule_assignments.id",
                name="fk_swap_requests_requester_assignment_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column(
            "target_employee_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "employees.id", name="fk_swap_requests_target_employee_id", ondelete="RESTRICT"
            ),
            nullable=True,
        ),
        sa.Column(
            "target_assignment_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "schedule_assignments.id",
                name="fk_swap_requests_target_assignment_id",
                ondelete="RESTRICT",
            ),
            nullable=True,
        ),
        sa.Column("kind", SWAP_KIND, nullable=False),
        sa.Column("status", SWAP_STATUS, nullable=False, server_default="open"),
        sa.Column("reason", sa.Text(), nullable=True),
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
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "decided_by",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_swap_requests_decided_by", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(kind = 'giveaway' AND target_assignment_id IS NULL) OR (kind = 'swap')",
            name="ck_swap_requests_giveaway_no_target_assignment",
        ),
    )
    op.create_index("ix_swap_requests_status_created_at", "swap_requests", ["status", "created_at"])
    op.create_index(
        "ix_swap_requests_requester_employee_id", "swap_requests", ["requester_employee_id"]
    )
    op.create_index("ix_swap_requests_target_employee_id", "swap_requests", ["target_employee_id"])
    op.create_index("ix_swap_requests_schedule_id", "swap_requests", ["schedule_id"])
    op.create_index(
        "ix_swap_requests_status_expires_at",
        "swap_requests",
        ["status", "expires_at"],
        postgresql_where=sa.text("status IN ('open','accepted')"),
    )


def downgrade() -> None:
    op.drop_index("ix_swap_requests_status_expires_at", table_name="swap_requests")
    op.drop_index("ix_swap_requests_schedule_id", table_name="swap_requests")
    op.drop_index("ix_swap_requests_target_employee_id", table_name="swap_requests")
    op.drop_index("ix_swap_requests_requester_employee_id", table_name="swap_requests")
    op.drop_index("ix_swap_requests_status_created_at", table_name="swap_requests")
    op.drop_table("swap_requests")
    op.execute("DROP TYPE swap_status")
    op.execute("DROP TYPE swap_kind")
