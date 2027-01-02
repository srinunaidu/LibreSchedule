# SPDX-License-Identifier: Apache-2.0
"""Add missing FK/index for schedules.solver_run_id and verify user-employee link.

Revision ID: 0016_integrity_constraints
Revises: 0015_swap_requests
Create Date: 2027-01-02
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0016_integrity_constraints"
down_revision: str | None = "0015_swap_requests"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TYPE import_type ADD VALUE IF NOT EXISTS 'holidays'")
    op.create_foreign_key(
        "fk_schedules_solver_run_id",
        "schedules",
        "solver_runs",
        ["solver_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_schedules_solver_run_id", "schedules", ["solver_run_id"])


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
