# SPDX-License-Identifier: Apache-2.0
"""Schedule store ORM models (B16)."""

from __future__ import annotations

import enum
from datetime import UTC, datetime
from datetime import date as dt_date
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from libreschedule.db import Base
from libreschedule.models.auth import User
from libreschedule.models.org import ShiftTemplate, Site
from libreschedule.models.workforce import Employee


def utcnow() -> datetime:
    return datetime.now(UTC)


class ScheduleStatus(enum.StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    PUBLISHED = "published"
    ARCHIVED = "archived"
    SUPERSEDED = "superseded"


class ChangeRequestKind(enum.StrEnum):
    AVAILABILITY_CHANGE = "availability_change"
    TIME_OFF_TOUCH = "time_off_touch"


class ChangeRequestStatus(enum.StrEnum):
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class Schedule(Base):
    __tablename__ = "schedules"
    __table_args__ = (
        UniqueConstraint("site_id", "week_start", "version", name="uq_schedules_site_week_version"),
        Index(
            "uq_schedules_site_week_active",
            "site_id",
            "week_start",
            unique=True,
            postgresql_where=text("status IN ('draft','published')"),
        ),
        CheckConstraint(
            "EXTRACT(ISODOW FROM week_start) = 1", name="ck_schedules_week_start_monday"
        ),
        Index("ix_schedules_site_week", "site_id", "week_start"),
        Index("ix_schedules_status", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    site_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("sites.id", name="fk_schedules_site_id", ondelete="RESTRICT"),
        nullable=False,
    )
    week_start: Mapped[dt_date] = mapped_column(Date(), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[ScheduleStatus] = mapped_column(
        SAEnum(
            ScheduleStatus,
            name="schedule_status",
            create_type=False,
            native_enum=True,
            values_callable=lambda cls: [m.value for m in cls],
        ),
        nullable=False,
        default=ScheduleStatus.DRAFT,
    )
    supersedes_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("schedules.id", name="fk_schedules_supersedes_id", ondelete="SET NULL"),
        nullable=True,
    )
    solver_run_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "solver_runs.id",
            name="fk_schedules_solver_run_id",
            ondelete="SET NULL",
            use_alter=True,
        ),
        nullable=True,
    )
    created_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_schedules_created_by", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    published_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_schedules_published_by", ondelete="SET NULL"),
        nullable=True,
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_schedules_submitted_by", ondelete="SET NULL"),
        nullable=True,
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    site: Mapped[Site] = relationship()
    created_by_user: Mapped[User | None] = relationship(foreign_keys=[created_by])
    published_by_user: Mapped[User | None] = relationship(foreign_keys=[published_by])
    submitted_by_user: Mapped[User | None] = relationship(foreign_keys=[submitted_by])
    supersedes: Mapped[Schedule | None] = relationship(remote_side="Schedule.id")
    assignments: Mapped[list[ScheduleAssignment]] = relationship(
        back_populates="schedule", cascade="all, delete-orphan"
    )


class ScheduleAssignment(Base):
    __tablename__ = "schedule_assignments"
    __table_args__ = (
        Index(
            "uq_schedule_assignments_employee_day",
            "schedule_id",
            "employee_id",
            "date",
            unique=True,
            postgresql_where=text("employee_id IS NOT NULL"),
        ),
        Index("ix_schedule_assignments_schedule_date", "schedule_id", "date"),
        Index("ix_schedule_assignments_employee_date", "employee_id", "date"),
        CheckConstraint(
            "employee_id IS NULL OR employee_id > 0",
            name="ck_schedule_assignments_employee_id_pos",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    schedule_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("schedules.id", name="fk_schedule_assignments_schedule_id", ondelete="CASCADE"),
        nullable=False,
    )
    employee_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("employees.id", name="fk_schedule_assignments_employee_id", ondelete="RESTRICT"),
        nullable=True,
    )
    shift_template_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "shift_templates.id",
            name="fk_schedule_assignments_shift_template_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    date: Mapped[dt_date] = mapped_column(Date(), nullable=False)
    locked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    source: Mapped[str] = mapped_column(
        Text, nullable=False, default="manual", server_default="manual"
    )
    created_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_schedule_assignments_created_by", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )

    schedule: Mapped[Schedule] = relationship(back_populates="assignments")
    employee: Mapped[Employee | None] = relationship()
    shift_template: Mapped[ShiftTemplate] = relationship()


class SolverRun(Base):
    __tablename__ = "solver_runs"
    __table_args__ = (
        Index("ix_solver_runs_schedule_id", "schedule_id"),
        Index("ix_solver_runs_site_week", "site_id", "week_start"),
        Index("ix_solver_runs_status", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    schedule_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("schedules.id", name="fk_solver_runs_schedule_id", ondelete="SET NULL"),
        nullable=True,
    )
    site_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("sites.id", name="fk_solver_runs_site_id", ondelete="RESTRICT"),
        nullable=True,
    )
    week_start: Mapped[dt_date | None] = mapped_column(Date(), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="queued")
    params: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    solver_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    objective_value: Mapped[float | None] = mapped_column(nullable=True)
    stats: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    schedule: Mapped[Schedule | None] = relationship(foreign_keys=[schedule_id])
    site: Mapped[Site | None] = relationship()


class ScheduleChangeRequest(Base):
    __tablename__ = "schedule_change_requests"
    __table_args__ = (
        Index("ix_schedule_change_requests_status_created", "status", "created_at"),
        Index("ix_schedule_change_requests_employee_status", "employee_id", "status"),
        Index("ix_schedule_change_requests_schedule_id", "schedule_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    site_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("sites.id", name="fk_schedule_change_requests_site_id", ondelete="RESTRICT"),
        nullable=True,
    )
    schedule_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "schedules.id", name="fk_schedule_change_requests_schedule_id", ondelete="SET NULL"
        ),
        nullable=True,
    )
    week_start: Mapped[dt_date | None] = mapped_column(Date(), nullable=True)
    employee_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "employees.id", name="fk_schedule_change_requests_employee_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    kind: Mapped[ChangeRequestKind] = mapped_column(
        SAEnum(
            ChangeRequestKind,
            name="change_request_kind",
            create_type=False,
            native_enum=True,
            values_callable=lambda cls: [m.value for m in cls],
        ),
        nullable=False,
    )
    status: Mapped[ChangeRequestStatus] = mapped_column(
        SAEnum(
            ChangeRequestStatus,
            name="change_request_status",
            create_type=False,
            native_enum=True,
            values_callable=lambda cls: [m.value for m in cls],
        ),
        nullable=False,
        default=ChangeRequestStatus.PENDING_REVIEW,
    )
    source_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    requested_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.id", name="fk_schedule_change_requests_requested_by", ondelete="SET NULL"
        ),
        nullable=True,
    )
    decided_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_schedule_change_requests_decided_by", ondelete="SET NULL"),
        nullable=True,
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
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

    employee: Mapped[Employee] = relationship()
    schedule: Mapped[Schedule | None] = relationship()
    site: Mapped[Site | None] = relationship()
    requested_by: Mapped[User | None] = relationship(foreign_keys=[requested_by_user_id])
    decided_by: Mapped[User | None] = relationship(foreign_keys=[decided_by_user_id])
