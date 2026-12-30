# SPDX-License-Identifier: Apache-2.0
"""Signup requests for public self-signup with admin approval (B03a).

Creates ``signup_requests`` (separate from ``users``). No changes to existing
tables. Forward-only.

Revision ID: 0003_signup_requests
Revises: 0002_auth_rbac
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_signup_requests"
down_revision: str | None = "0002_auth_rbac"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "signup_requests",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.String(16),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "reviewed_by",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_signup_requests_reviewed_by"),
            nullable=True,
        ),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.Column(
            "resolved_user_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_signup_requests_resolved_user_id"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_signup_requests_status",
        ),
    )
    op.create_index(
        "ix_signup_requests_status_requested_at",
        "signup_requests",
        ["status", sa.text("requested_at DESC")],
    )
    op.create_index(
        "ix_signup_requests_email_lower",
        "signup_requests",
        [sa.text("lower(email)")],
    )
    # Prevent duplicate pending requests for the same email while allowing a new
    # request after rejection/approval (and not conflicting with users table).
    op.execute(
        """
        CREATE UNIQUE INDEX uq_signup_requests_pending_email
        ON signup_requests (lower(email))
        WHERE status = 'pending'
        """
    )


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
