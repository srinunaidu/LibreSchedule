# SPDX-License-Identifier: Apache-2.0
"""Time-off types, requests, and day claims ORM models (B09)."""

from __future__ import annotations

import enum
from datetime import UTC, datetime
from datetime import date as dt_date

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Text,
    func,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from libreschedule.db import Base
from libreschedule.models.auth import User
from libreschedule.models.workforce import Employee


def utcnow() -> datetime:
    return datetime.now(UTC)


class TimeOffStatus(enum.StrEnum):
    SUBMITTED = "submitted"
    APPROVED = "approved"
    DECLINED = "declined"
    CANCELLED = "cancelled"


class PartialDay(enum.StrEnum):
    FULL = "full"
    AM = "am"
    PM = "pm"


class TimeOffType(Base):
    __tablename__ = "time_off_types"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    counts_as_absence: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TimeOffRequest(Base):
    __tablename__ = "time_off_requests"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_time_off_requests_date_range"),
        CheckConstraint(
            "partial_day = 'full' OR start_date = end_date",
            name="ck_time_off_requests_partial_single_day",
        ),
        Index("ix_time_off_requests_employee_start", "employee_id", "start_date"),
        Index("ix_time_off_requests_status_start", "status", "start_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("employees.id", name="fk_time_off_requests_employee_id", ondelete="RESTRICT"),
        nullable=False,
    )
    type_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("time_off_types.id", name="fk_time_off_requests_type_id", ondelete="RESTRICT"),
        nullable=False,
    )
    start_date: Mapped[dt_date] = mapped_column(Date(), nullable=False)
    end_date: Mapped[dt_date] = mapped_column(Date(), nullable=False)
    partial_day: Mapped[PartialDay] = mapped_column(
        SAEnum(
            PartialDay,
            name="partial_day",
            create_type=False,
            native_enum=True,
            values_callable=lambda cls: [m.value for m in cls],
        ),
        nullable=False,
        server_default="full",
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[TimeOffStatus] = mapped_column(
        SAEnum(
            TimeOffStatus,
            name="time_off_status",
            create_type=False,
            native_enum=True,
            values_callable=lambda cls: [m.value for m in cls],
        ),
        nullable=False,
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    decided_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_time_off_requests_decided_by", ondelete="SET NULL"),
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
    type: Mapped[TimeOffType] = relationship()
    decider: Mapped[User | None] = relationship(foreign_keys=[decided_by])
    days: Mapped[list[TimeOffDay]] = relationship(
        back_populates="request", cascade="all, delete-orphan"
    )


class TimeOffDay(Base):
    __tablename__ = "time_off_days"
    __table_args__ = (
        Index(
            "uq_time_off_days_employee_date_approved",
            "employee_id",
            "date",
            unique=True,
            postgresql_where=text("status = 'approved'"),
        ),
        Index("ix_time_off_days_date", "date"),
    )

    request_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("time_off_requests.id", name="fk_time_off_days_request_id", ondelete="CASCADE"),
        primary_key=True,
    )
    employee_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("employees.id", name="fk_time_off_days_employee_id", ondelete="RESTRICT"),
        primary_key=True,
    )
    date: Mapped[dt_date] = mapped_column(Date(), primary_key=True)
    status: Mapped[TimeOffStatus] = mapped_column(
        SAEnum(
            TimeOffStatus,
            name="time_off_status",
            create_type=False,
            native_enum=True,
            values_callable=lambda cls: [m.value for m in cls],
        ),
        nullable=False,
    )

    request: Mapped[TimeOffRequest] = relationship(back_populates="days")
    employee: Mapped[Employee] = relationship()
