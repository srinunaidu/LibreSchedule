# SPDX-License-Identifier: Apache-2.0
"""Swap/giveaway/open-shift claim request ORM model (B22)."""

from __future__ import annotations

import enum
from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Text,
    func,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from libreschedule.db import Base
from libreschedule.models.auth import User
from libreschedule.models.schedule import Schedule, ScheduleAssignment
from libreschedule.models.workforce import Employee


def utcnow() -> datetime:
    return datetime.now(UTC)


class SwapKind(enum.StrEnum):
    SWAP = "swap"
    GIVEAWAY = "giveaway"


class SwapStatus(enum.StrEnum):
    OPEN = "open"
    ACCEPTED = "accepted"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    DECLINED = "declined"
    WITHDRAWN = "withdrawn"
    EXPIRED = "expired"


class SwapRequest(Base):
    __tablename__ = "swap_requests"
    __table_args__ = (
        CheckConstraint(
            "(kind = 'giveaway' AND target_assignment_id IS NULL) OR (kind = 'swap')",
            name="ck_swap_requests_giveaway_no_target_assignment",
        ),
        Index("ix_swap_requests_status_created_at", "status", "created_at"),
        Index("ix_swap_requests_requester_employee_id", "requester_employee_id"),
        Index("ix_swap_requests_target_employee_id", "target_employee_id"),
        Index("ix_swap_requests_schedule_id", "schedule_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    schedule_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("schedules.id", name="fk_swap_requests_schedule_id", ondelete="RESTRICT"),
        nullable=False,
    )
    requester_employee_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "employees.id", name="fk_swap_requests_requester_employee_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    requester_assignment_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "schedule_assignments.id",
            name="fk_swap_requests_requester_assignment_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    target_employee_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("employees.id", name="fk_swap_requests_target_employee_id", ondelete="RESTRICT"),
        nullable=True,
    )
    target_assignment_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "schedule_assignments.id",
            name="fk_swap_requests_target_assignment_id",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    kind: Mapped[SwapKind] = mapped_column(
        SAEnum(
            SwapKind,
            name="swap_kind",
            create_type=False,
            native_enum=True,
            values_callable=lambda cls: [m.value for m in cls],
        ),
        nullable=False,
    )
    status: Mapped[SwapStatus] = mapped_column(
        SAEnum(
            SwapStatus,
            name="swap_status",
            create_type=False,
            native_enum=True,
            values_callable=lambda cls: [m.value for m in cls],
        ),
        nullable=False,
        default=SwapStatus.OPEN,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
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
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_swap_requests_decided_by", ondelete="SET NULL"),
        nullable=True,
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    schedule: Mapped[Schedule] = relationship()
    requester_employee: Mapped[Employee] = relationship(foreign_keys=[requester_employee_id])
    target_employee: Mapped[Employee | None] = relationship(foreign_keys=[target_employee_id])
    requester_assignment: Mapped[ScheduleAssignment] = relationship(
        foreign_keys=[requester_assignment_id]
    )
    target_assignment: Mapped[ScheduleAssignment | None] = relationship(
        foreign_keys=[target_assignment_id]
    )
    decided_by_user: Mapped[User | None] = relationship(foreign_keys=[decided_by])
