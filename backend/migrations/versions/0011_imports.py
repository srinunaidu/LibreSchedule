# SPDX-License-Identifier: Apache-2.0
"""Import batches and rows (B12).

Revision ID: 0011_imports
Revises: 0010_time_off
Create Date: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_imports"
down_revision: str | None = "0010_time_off"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

IMPORT_STATUS = postgresql.ENUM(
    "uploaded",
    "parsed",
    "validated",
    "dry_run_ready",
    "committing",
    "committed",
    "failed",
    "cancelled",
    name="import_status",
    create_type=False,
)
IMPORT_TYPE = postgresql.ENUM(
    "sites",
    "teams",
    "job_roles",
    "skills",
    "shift_blocks",
    "shift_templates",
    "shift_patterns",
    "pattern_slots",
    "employees",
    "employee_skills",
    "pattern_assignments",
    "availability",
    "time_off",
    "demand_history",
    "attendance",
    "users",
    name="import_type",
    create_type=False,
)


def upgrade() -> None:
    op.execute(
        "CREATE TYPE import_status AS ENUM ("
        "'uploaded','parsed','validated','dry_run_ready','committing','committed','failed','cancelled')"
    )
    op.execute(
        "CREATE TYPE import_type AS ENUM ("
        "'sites','teams','job_roles','skills','shift_blocks','shift_templates','shift_patterns',"
        "'pattern_slots','employees','employee_skills','pattern_assignments','availability',"
        "'time_off','demand_history','attendance','users')"
    )

    op.create_table(
        "import_batches",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("type", IMPORT_TYPE, nullable=True),
        sa.Column("status", IMPORT_STATUS, nullable=False, server_default=sa.text("'uploaded'")),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("stored_path", sa.Text(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("valid_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("error_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("warning_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("mapping", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "validate_job_id",
            sa.BigInteger(),
            sa.ForeignKey("jobs.id", name="fk_import_batches_validate_job_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "dry_run_job_id",
            sa.BigInteger(),
            sa.ForeignKey("jobs.id", name="fk_import_batches_dry_run_job_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "commit_job_id",
            sa.BigInteger(),
            sa.ForeignKey("jobs.id", name="fk_import_batches_commit_job_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_by",
            sa.BigInteger(),
            sa.ForeignKey("users.id", name="fk_import_batches_created_by", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dry_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("committed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.CheckConstraint("size_bytes >= 0", name="ck_import_batches_size_nonneg"),
        sa.CheckConstraint("row_count >= 0", name="ck_import_batches_row_count_nonneg"),
        sa.CheckConstraint("valid_count >= 0", name="ck_import_batches_valid_count_nonneg"),
        sa.CheckConstraint("error_count >= 0", name="ck_import_batches_error_count_nonneg"),
        sa.CheckConstraint("warning_count >= 0", name="ck_import_batches_warning_count_nonneg"),
    )
    op.create_index(
        "ix_import_batches_created_by_created_at",
        "import_batches",
        ["created_by", "created_at"],
    )
    op.create_index("ix_import_batches_status", "import_batches", ["status"])
    op.create_index("ix_import_batches_type", "import_batches", ["type"])
    op.create_index(
        "uq_import_batches_committing_type_sha256",
        "import_batches",
        ["type", "sha256"],
        unique=True,
        postgresql_where=sa.text("status = 'committing'"),
    )

    op.create_table(
        "import_rows",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "batch_id",
            sa.BigInteger(),
            sa.ForeignKey("import_batches.id", name="fk_import_rows_batch_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("raw", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("normalized", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=True),
        sa.Column("errors", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.CheckConstraint("row_number >= 1", name="ck_import_rows_row_number_positive"),
        sa.CheckConstraint(
            "status IN ('valid','warning','error','committed','skipped')",
            name="ck_import_rows_status",
        ),
        sa.CheckConstraint(
            "action IS NULL OR action IN ('create','update','skip','error')",
            name="ck_import_rows_action",
        ),
        sa.UniqueConstraint("batch_id", "row_number", name="uq_import_rows_batch_row"),
    )
    op.create_index("ix_import_rows_batch_status", "import_rows", ["batch_id", "status"])


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
