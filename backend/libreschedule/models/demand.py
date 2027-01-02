# SPDX-License-Identifier: Apache-2.0
"""Demand history ORM model (B14) and interval demand (V06-S1)."""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import (
    BigInteger,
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
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from libreschedule.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class DemandHistory(Base):
    __tablename__ = "demand_history"
    __table_args__ = (
        UniqueConstraint(
            "team_id",
            "job_role_id",
            "shift_block_id",
            "date",
            name="uq_demand_history_grain",
        ),
        CheckConstraint(
            "required_headcount >= 0 AND required_headcount <= 1000",
            name="ck_demand_history_required_headcount_bounds",
        ),
        CheckConstraint("source IN ('manual', 'import')", name="ck_demand_history_source"),
        Index("ix_demand_history_date", "date"),
        Index("ix_demand_history_team_date", "team_id", "date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    team_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("teams.id", name="fk_demand_history_team_id", ondelete="RESTRICT"),
        nullable=False,
    )
    job_role_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("job_roles.id", name="fk_demand_history_job_role_id", ondelete="RESTRICT"),
        nullable=False,
    )
    shift_block_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "shift_blocks.id", name="fk_demand_history_shift_block_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    date: Mapped[date] = mapped_column(Date(), nullable=False)
    required_headcount: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    updated_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_demand_history_updated_by", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    team = relationship("Team")
    job_role = relationship("JobRole")
    shift_block = relationship("ShiftBlock")
    updated_by_user = relationship("User", foreign_keys=[updated_by])


class DemandTemplate(Base):
    __tablename__ = "demand_templates"
    __table_args__ = (
        UniqueConstraint("site_id", "team_id", "name", name="uq_demand_templates_site_team_name"),
        Index("ix_demand_templates_team", "team_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    site_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("sites.id", name="fk_demand_templates_site_id", ondelete="RESTRICT"),
        nullable=False,
    )
    team_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("teams.id", name="fk_demand_templates_team_id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(
        nullable=False, default=True, server_default=sql_text("true")
    )
    created_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_demand_templates_created_by", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    site = relationship("Site")
    team = relationship("Team")
    created_by_user = relationship("User", foreign_keys=[created_by])
    rows = relationship(
        "DemandTemplateRow",
        back_populates="template",
        cascade="all, delete-orphan",
        order_by="DemandTemplateRow.id",
    )


class DemandTemplateRow(Base):
    __tablename__ = "demand_template_rows"
    __table_args__ = (
        CheckConstraint(
            "day_of_week >= 0 AND day_of_week <= 6",
            name="ck_demand_template_rows_day_of_week",
        ),
        CheckConstraint(
            "required_headcount >= 0 AND required_headcount <= 1000",
            name="ck_demand_template_rows_headcount_bounds",
        ),
        CheckConstraint(
            "interval_start_minutes IS NULL OR "
            "(interval_start_minutes >= 0 AND interval_start_minutes < 1440 "
            "AND interval_start_minutes % 30 = 0)",
            name="ck_demand_template_rows_interval_bounds",
        ),
        Index("ix_demand_template_rows_template", "template_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    template_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "demand_templates.id",
            name="fk_demand_template_rows_template_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)  # 0=Mon .. 6=Sun
    job_role_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("job_roles.id", name="fk_demand_template_rows_job_role_id", ondelete="RESTRICT"),
        nullable=False,
    )
    shift_block_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "shift_blocks.id",
            name="fk_demand_template_rows_shift_block_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    interval_start_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    required_headcount: Mapped[int] = mapped_column(Integer, nullable=False)

    template = relationship("DemandTemplate", back_populates="rows")
    job_role = relationship("JobRole")
    shift_block = relationship("ShiftBlock")


class DemandHistoryInterval(Base):
    __tablename__ = "demand_history_intervals"
    __table_args__ = (
        UniqueConstraint(
            "team_id",
            "job_role_id",
            "shift_block_id",
            "date",
            "interval_start_minutes",
            name="uq_demand_history_intervals_grain",
        ),
        CheckConstraint(
            "required_headcount >= 0 AND required_headcount <= 1000",
            name="ck_demand_history_intervals_headcount_bounds",
        ),
        CheckConstraint(
            "interval_start_minutes >= 0 AND interval_start_minutes < 1440 "
            "AND interval_start_minutes % 30 = 0",
            name="ck_demand_history_intervals_start_bounds",
        ),
        CheckConstraint(
            "source IN ('manual', 'import', 'generated')",
            name="ck_demand_history_intervals_source",
        ),
        Index("ix_demand_history_intervals_date", "date"),
        Index("ix_demand_history_intervals_team_date", "team_id", "date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    team_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("teams.id", name="fk_demand_history_intervals_team_id", ondelete="RESTRICT"),
        nullable=False,
    )
    job_role_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "job_roles.id",
            name="fk_demand_history_intervals_job_role_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    shift_block_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "shift_blocks.id",
            name="fk_demand_history_intervals_shift_block_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    date: Mapped[date] = mapped_column(Date(), nullable=False)
    interval_start_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    required_headcount: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    updated_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_demand_history_intervals_updated_by", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    team = relationship("Team")
    job_role = relationship("JobRole")
    shift_block = relationship("ShiftBlock")
    updated_by_user = relationship("User", foreign_keys=[updated_by])


