# SPDX-License-Identifier: Apache-2.0
"""Workforce registry (B06).

Creates employees, employee_skills, pattern_assignments. Adds FK users.employee_id -> employees.
Forward-only.

Revision ID: 0006_workforce
Revises: 0005_org_config
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_workforce"
down_revision: str | None = "0005_org_config"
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
    ]


def upgrade() -> None:
    op.execute("CREATE TYPE employee_status AS ENUM ('active', 'leave', 'inactive', 'terminated')")

    op.create_table(
        "employees",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("employee_number", sa.Text(), nullable=False),
        sa.Column("first_name", sa.Text(), nullable=False),
        sa.Column("last_name", sa.Text(), nullable=False),
        sa.Column("email", sa.dialects.postgresql.CITEXT(), nullable=True),
        sa.Column(
            "site_id",
            sa.BigInteger(),
            sa.ForeignKey("sites.id", name="fk_employees_site_id"),
            nullable=False,
        ),
        sa.Column(
            "team_id",
            sa.BigInteger(),
            sa.ForeignKey("teams.id", name="fk_employees_team_id"),
            nullable=True,
        ),
        sa.Column(
            "job_role_id",
            sa.BigInteger(),
            sa.ForeignKey("job_roles.id", name="fk_employees_job_role_id"),
            nullable=False,
        ),
        sa.Column(
            "employment_status",
            sa.dialects.postgresql.ENUM(
                "active",
                "leave",
                "inactive",
                "terminated",
                name="employee_status",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("contracted_hours_per_week", sa.Numeric(5, 2), nullable=False),
        sa.Column("max_hours_per_week", sa.Numeric(5, 2), nullable=False),
        sa.Column("seniority_date", sa.Date(), nullable=True),
        *_ts_cols(),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("employee_number", name="uq_employees_employee_number"),
        sa.CheckConstraint(
            "contracted_hours_per_week > 0 "
            "AND contracted_hours_per_week <= max_hours_per_week "
            "AND max_hours_per_week <= 168",
            name="ck_employees_hours_bounds",
        ),
    )
    op.create_index("ix_employees_team_id", "employees", ["team_id"])
    op.create_index("ix_employees_site_id", "employees", ["site_id"])
    op.create_index("ix_employees_job_role_id", "employees", ["job_role_id"])
    op.create_index("ix_employees_name", "employees", ["last_name", "first_name"])
    op.execute(
        "CREATE UNIQUE INDEX uq_employees_email_lower "
        "ON employees (lower(email::text)) WHERE email IS NOT NULL"
    )

    op.create_table(
        "employee_skills",
        sa.Column(
            "employee_id",
            sa.BigInteger(),
            sa.ForeignKey("employees.id", name="fk_employee_skills_employee_id"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "skill_id",
            sa.BigInteger(),
            sa.ForeignKey("skills.id", name="fk_employee_skills_skill_id"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("level", sa.SmallInteger(), nullable=True),
    )
    op.create_index("ix_employee_skills_skill_id", "employee_skills", ["skill_id"])

    op.create_table(
        "pattern_assignments",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "employee_id",
            sa.BigInteger(),
            sa.ForeignKey("employees.id", name="fk_pattern_assignments_employee_id"),
            nullable=False,
        ),
        sa.Column(
            "pattern_id",
            sa.BigInteger(),
            sa.ForeignKey("shift_patterns.id", name="fk_pattern_assignments_pattern_id"),
            nullable=False,
        ),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column(
            "created_by",
            sa.BigInteger(),
            sa.ForeignKey(
                "users.id", name="fk_pattern_assignments_created_by", ondelete="SET NULL"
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
            "effective_to IS NULL OR effective_from <= effective_to",
            name="ck_pattern_assignments_effective_range",
        ),
    )
    op.create_index(
        "ix_pattern_assignments_employee_effective",
        "pattern_assignments",
        ["employee_id", sa.text("effective_from DESC")],
    )

    # B06: bind reserved users.employee_id to employees.
    op.create_foreign_key(
        "fk_users_employee_id",
        "users",
        "employees",
        ["employee_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
