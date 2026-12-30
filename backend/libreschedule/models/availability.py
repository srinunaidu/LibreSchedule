# SPDX-License-Identifier: Apache-2.0
"""Availability rules and overrides ORM models (B08)."""

from __future__ import annotations

import enum
from datetime import UTC, datetime, time
from datetime import date as dt_date

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    SmallInteger,
    Text,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from libreschedule.db import Base
from libreschedule.models.workforce import Employee


def utcnow() -> datetime:
    return datetime.now(UTC)


class RuleKind(enum.StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


class AvailabilityRule(Base):
    __tablename__ = "availability_rules"
    __table_args__ = (
        CheckConstraint("weekday >= 1 AND weekday <= 7", name="ck_availability_rules_weekday"),
        CheckConstraint(
            "(start_time IS NULL) = (end_time IS NULL)",
            name="ck_availability_rules_time_pair",
        ),
        CheckConstraint(
            "start_time IS NULL OR start_time < end_time",
            name="ck_availability_rules_time_order",
        ),
        UniqueConstraint(
            "employee_id",
            "weekday",
            "kind",
            "start_time",
            "end_time",
            name="uq_availability_rules_window",
            postgresql_nulls_not_distinct=True,
        ),
        Index("ix_availability_rules_employee_weekday", "employee_id", "weekday"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("employees.id", name="fk_availability_rules_employee_id", ondelete="RESTRICT"),
        nullable=False,
    )
    weekday: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    kind: Mapped[RuleKind] = mapped_column(
        SAEnum(
            RuleKind,
            name="rule_kind",
            create_type=False,
            native_enum=True,
            values_callable=lambda cls: [m.value for m in cls],
        ),
        nullable=False,
    )
    start_time: Mapped[time | None] = mapped_column(Time(), nullable=True)
    end_time: Mapped[time | None] = mapped_column(Time(), nullable=True)

    employee: Mapped[Employee] = relationship()


class AvailabilityOverride(Base):
    __tablename__ = "availability_overrides"
    __table_args__ = (
        CheckConstraint(
            "(start_time IS NULL) = (end_time IS NULL)",
            name="ck_availability_overrides_time_pair",
        ),
        CheckConstraint(
            "start_time IS NULL OR start_time < end_time",
            name="ck_availability_overrides_time_order",
        ),
        UniqueConstraint(
            "employee_id",
            "date",
            "kind",
            name="uq_availability_overrides_employee_date_kind",
        ),
        Index("ix_availability_overrides_employee_date", "employee_id", "date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "employees.id", name="fk_availability_overrides_employee_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    date: Mapped[dt_date] = mapped_column(Date(), nullable=False)
    kind: Mapped[RuleKind] = mapped_column(
        SAEnum(
            RuleKind,
            name="rule_kind",
            create_type=False,
            native_enum=True,
            values_callable=lambda cls: [m.value for m in cls],
        ),
        nullable=False,
    )
    start_time: Mapped[time | None] = mapped_column(Time(), nullable=True)
    end_time: Mapped[time | None] = mapped_column(Time(), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_availability_overrides_created_by", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    employee: Mapped[Employee] = relationship()
