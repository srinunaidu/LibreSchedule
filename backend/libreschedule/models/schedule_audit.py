# SPDX-License-Identifier: Apache-2.0
"""Immutable, Admin-only schedule edit audit records.

The table is append-only (DB trigger blocks UPDATE/DELETE). Reference columns
carry real foreign keys with ON DELETE SET NULL; the trigger permits only that
FK-driven nullification, and the hash payload excludes the mutable references
so the chain stays verifiable after related rows are removed. ``request_id`` is
a correlation id (not a FK).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from libreschedule.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class ScheduleEditAudit(Base):
    __tablename__ = "schedule_edit_audits"
    __table_args__ = (
        Index("ix_schedule_edit_audits_schedule_at", "schedule_id", "created_at"),
        Index("ix_schedule_edit_audits_action_at", "action", "created_at"),
        Index("ix_schedule_edit_audits_site_week", "site_id", "week_start"),
        Index("ix_schedule_edit_audits_actor_at", "actor_user_id", "created_at"),
        Index("ix_schedule_edit_audits_edit_date", "edit_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    schedule_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("schedules.id", name="fk_schedule_edit_audits_schedule_id", ondelete="SET NULL"),
        nullable=True,
    )
    site_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("sites.id", name="fk_schedule_edit_audits_site_id", ondelete="SET NULL"),
        nullable=True,
    )
    week_start: Mapped[date | None] = mapped_column(Date(), nullable=True)
    assignment_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "schedule_assignments.id",
            name="fk_schedule_edit_audits_assignment_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    edit_date: Mapped[date | None] = mapped_column(Date(), nullable=True)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    actor_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_schedule_edit_audits_actor_user_id", ondelete="SET NULL"),
        nullable=True,
    )
    actor_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ip: Mapped[str | None] = mapped_column(INET, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prev_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    entry_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
