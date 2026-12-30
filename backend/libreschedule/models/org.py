# SPDX-License-Identifier: Apache-2.0
"""Org configuration ORM models (B05)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time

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
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from libreschedule.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Site(Base):
    __tablename__ = "sites"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    address: Mapped[str | None] = mapped_column(Text)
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

    teams: Mapped[list[Team]] = relationship(back_populates="site")


class Team(Base):
    __tablename__ = "teams"
    __table_args__ = (
        UniqueConstraint("site_id", "code", name="uq_teams_site_code"),
        Index("ix_teams_site_id", "site_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    site_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sites.id", name="fk_teams_site_id"), nullable=False
    )
    code: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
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

    site: Mapped[Site] = relationship(back_populates="teams")


class JobRole(Base):
    __tablename__ = "job_roles"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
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


class Skill(Base):
    __tablename__ = "skills"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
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


class ShiftBlock(Base):
    __tablename__ = "shift_blocks"
    __table_args__ = (
        UniqueConstraint("site_id", "code", name="uq_shift_blocks_site_code"),
        Index("ix_shift_blocks_site_id", "site_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    site_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sites.id", name="fk_shift_blocks_site_id"), nullable=False
    )
    code: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    window_start: Mapped[time] = mapped_column(Time(), nullable=False)
    window_end: Mapped[time] = mapped_column(Time(), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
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


class ShiftTemplate(Base):
    __tablename__ = "shift_templates"
    __table_args__ = (
        UniqueConstraint("site_id", "code", name="uq_shift_templates_site_code"),
        CheckConstraint(
            "duration_minutes > 0 AND duration_minutes <= 1440", name="ck_shift_templates_duration"
        ),
        CheckConstraint(
            "break_minutes >= 0 AND break_minutes < duration_minutes",
            name="ck_shift_templates_break",
        ),
        Index("ix_shift_templates_site_id", "site_id"),
        Index("ix_shift_templates_block_id", "shift_block_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    site_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sites.id", name="fk_shift_templates_site_id"), nullable=False
    )
    shift_block_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("shift_blocks.id", name="fk_shift_templates_block_id"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    start_time: Mapped[time] = mapped_column(Time(), nullable=False)
    end_time: Mapped[time] = mapped_column(Time(), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    break_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    crosses_midnight: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    required_skill_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("skills.id", name="fk_shift_templates_required_skill_id")
    )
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
    shift_block: Mapped[ShiftBlock] = relationship()
    required_skill: Mapped[Skill | None] = relationship()


class ShiftPattern(Base):
    __tablename__ = "shift_patterns"
    __table_args__ = (
        UniqueConstraint("site_id", "code", name="uq_shift_patterns_site_code"),
        CheckConstraint(
            "cycle_weeks >= 1 AND cycle_weeks <= 8", name="ck_shift_patterns_cycle_weeks"
        ),
        Index("ix_shift_patterns_site_id", "site_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    site_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sites.id", name="fk_shift_patterns_site_id"), nullable=False
    )
    team_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("teams.id", name="fk_shift_patterns_team_id")
    )
    code: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    cycle_weeks: Mapped[int] = mapped_column(Integer, nullable=False)
    anchor_date: Mapped[date] = mapped_column(Date(), nullable=False)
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
    slots: Mapped[list[ShiftPatternSlot]] = relationship(
        back_populates="pattern", cascade="all, delete-orphan"
    )


class ShiftPatternSlot(Base):
    __tablename__ = "shift_pattern_slots"
    __table_args__ = (
        CheckConstraint("week_index >= 0", name="ck_shift_pattern_slots_week_index"),
        CheckConstraint("weekday >= 1 AND weekday <= 7", name="ck_shift_pattern_slots_weekday"),
    )

    pattern_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "shift_patterns.id", name="fk_shift_pattern_slots_pattern_id", ondelete="CASCADE"
        ),
        primary_key=True,
    )
    week_index: Mapped[int] = mapped_column(Integer, primary_key=True)
    weekday: Mapped[int] = mapped_column(Integer, primary_key=True)
    shift_template_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("shift_templates.id", name="fk_shift_pattern_slots_template_id")
    )

    pattern: Mapped[ShiftPattern] = relationship(back_populates="slots")
    shift_template: Mapped[ShiftTemplate | None] = relationship()
