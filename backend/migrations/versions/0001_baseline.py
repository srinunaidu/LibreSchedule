# SPDX-License-Identifier: Apache-2.0
"""Baseline revision: migration framework only, no domain tables.

B01 ships the Alembic baseline and the empty metadata. Domain tables arrive
with their own slices (B02 auth, B04 jobs, B05 org config, ...).

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "0001_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Intentionally empty: establishes alembic_version at the baseline revision.
    pass


def downgrade() -> None:
    # Migrations are forward-only in production; baseline downgrade is a no-op.
    pass
