# SPDX-License-Identifier: Apache-2.0
"""Time-off types/requests/days and notifications (B09).

Revision ID: 0010_time_off
Revises: 0009_availability
Create Date: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_time_off"
down_revision: str | None = "0009_availability"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIME_OFF_STATUS = postgresql.ENUM(
    "submitted",
    "approved",
    "declined",
    "cancelled",
    name="time_off_status",
    create_type=False,
)
PARTIAL_DAY = postgresql.ENUM(
    "full",
    "am",
    "pm",
    name="partial_day",
    create_type=False,
)


def upgrade() -> None:
    op.execute(
        "CREATE TYPE time_off_status AS ENUM ('submitted', 'approved', 'declined', 'cancelled')"
    )
    op.execute("CREATE TYPE partial_day AS ENUM ('full', 'am', 'pm')")

    op.create_table(
        "time_off_types",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "counts_as_absence", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("code", name="uq_time_off_types_code"),
    )

    op.create_table(
        "time_off_requests",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "employee_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "employees.id", name="fk_time_off_requests_employee_id", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column(
            "type_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "time_off_types.id", name="fk_time_off_requests_type_id", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("partial_day", PARTIAL_DAY, nullable=False, server_default=sa.text("'full'")),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", TIME_OFF_STATUS, nullable=False),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "decided_by",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_time_off_requests_decided_by", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("end_date >= start_date", name="ck_time_off_requests_date_range"),
        sa.CheckConstraint(
            "partial_day = 'full' OR start_date = end_date",
            name="ck_time_off_requests_partial_single_day",
        ),
    )
    op.create_index(
        "ix_time_off_requests_employee_start", "time_off_requests", ["employee_id", "start_date"]
    )
    op.create_index(
        "ix_time_off_requests_status_start", "time_off_requests", ["status", "start_date"]
    )

    op.create_table(
        "time_off_days",
        sa.Column(
            "request_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "time_off_requests.id", name="fk_time_off_days_request_id", ondelete="CASCADE"
            ),
            primary_key=True,
        ),
        sa.Column(
            "employee_id",
            sa.BigInteger(),
            sa.ForeignKey("employees.id", name="fk_time_off_days_employee_id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("status", TIME_OFF_STATUS, nullable=False),
    )
    op.create_index(
        "uq_time_off_days_employee_date_approved",
        "time_off_days",
        ["employee_id", "date"],
        unique=True,
        postgresql_where=sa.text("status = 'approved'"),
    )
    op.create_index("ix_time_off_days_date", "time_off_days", ["date"])

    # Notifications (foundation §4) - created here as first consumer (B09 decisions).
    op.create_table(
        "notifications",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "user_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_notifications_user_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "ix_notifications_user_read_created",
        "notifications",
        ["user_id", "read_at", "created_at"],
    )


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
