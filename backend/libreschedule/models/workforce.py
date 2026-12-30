# SPDX-License-Identifier: Apache-2.0
"""Workforce registry ORM models (B06)."""

from __future__ import annotations

import enum
from datetime import UTC, date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    SmallInteger,
    Text,
    func,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from libreschedule.db import Base
from libreschedule.models.org import JobRole, ShiftPattern, Site, Skill, Team


def utcnow() -> datetime:
    return datetime.now(UTC)


class EmploymentStatus(enum.StrEnum):
    ACTIVE = "active"
    LEAVE = "leave"
    INACTIVE = "inactive"
    TERMINATED = "terminated"


class Employee(Base):
    __tablename__ = "employees"
    __table_args__ = (
        CheckConstraint(
            "contracted_hours_per_week > 0 "
            "AND contracted_hours_per_week <= max_hours_per_week "
            "AND max_hours_per_week <= 168",
            name="ck_employees_hours_bounds",
        ),
        Index("ix_employees_team_id", "team_id"),
        Index("ix_employees_site_id", "site_id"),
        Index("ix_employees_job_role_id", "job_role_id"),
        Index("ix_employees_name", "last_name", "first_name"),
        Index(
            "uq_employees_email_lower",
            text("lower(email::text)"),
            unique=True,
            postgresql_where=text("email IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    employee_number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    first_name: Mapped[str] = mapped_column(Text, nullable=False)
    last_name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str | None] = mapped_column(CITEXT, nullable=True)
    site_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sites.id", name="fk_employees_site_id"), nullable=False
    )
    team_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("teams.id", name="fk_employees_team_id"), nullable=True
    )
    job_role_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("job_roles.id", name="fk_employees_job_role_id"), nullable=False
    )
    employment_status: Mapped[EmploymentStatus] = mapped_column(
        SAEnum(
            EmploymentStatus,
            name="employee_status",
            create_type=False,
            native_enum=True,
            values_callable=lambda cls: [m.value for m in cls],
        ),
        nullable=False,
    )
    contracted_hours_per_week: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    max_hours_per_week: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    seniority_date: Mapped[date | None] = mapped_column(Date(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    site: Mapped[Site] = relationship()
    team: Mapped[Team | None] = relationship()
    job_role: Mapped[JobRole] = relationship()
    skills: Mapped[list[EmployeeSkill]] = relationship(back_populates="employee")
    pattern_assignments: Mapped[list[PatternAssignment]] = relationship(back_populates="employee")


class EmployeeSkill(Base):
    __tablename__ = "employee_skills"
    __table_args__ = (Index("ix_employee_skills_skill_id", "skill_id"),)

    employee_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("employees.id", name="fk_employee_skills_employee_id", ondelete="CASCADE"),
        primary_key=True,
    )
    skill_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("skills.id", name="fk_employee_skills_skill_id"),
        primary_key=True,
    )
    level: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)

    employee: Mapped[Employee] = relationship(back_populates="skills")
    skill: Mapped[Skill] = relationship()


class PatternAssignment(Base):
    __tablename__ = "pattern_assignments"
    __table_args__ = (
        CheckConstraint(
            "effective_to IS NULL OR effective_from <= effective_to",
            name="ck_pattern_assignments_effective_range",
        ),
        Index(
            "ix_pattern_assignments_employee_effective", "employee_id", text("effective_from DESC")
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("employees.id", name="fk_pattern_assignments_employee_id", ondelete="CASCADE"),
        nullable=False,
    )
    pattern_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("shift_patterns.id", name="fk_pattern_assignments_pattern_id"),
        nullable=False,
    )
    effective_from: Mapped[date] = mapped_column(Date(), nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date(), nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_pattern_assignments_created_by", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    employee: Mapped[Employee] = relationship(back_populates="pattern_assignments")
    pattern: Mapped[ShiftPattern] = relationship()
