# SPDX-License-Identifier: Apache-2.0
"""Forecasting ORM models (B15)."""

from __future__ import annotations

import enum
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from libreschedule.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class ForecastMethod(enum.StrEnum):
    DOW_TREND = "dow_trend"
    DOW_MEDIAN = "dow_median"
    OVERRIDE = "override"


class ForecastRun(Base):
    __tablename__ = "forecast_runs"
    __table_args__ = (
        CheckConstraint("horizon_end >= horizon_start", name="ck_forecast_runs_horizon_order"),
        Index("ix_forecast_runs_site_created_at", "site_id", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    site_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("sites.id", name="fk_forecast_runs_site_id", ondelete="RESTRICT"),
        nullable=True,
    )
    horizon_start: Mapped[date] = mapped_column(Date(), nullable=False)
    horizon_end: Mapped[date] = mapped_column(Date(), nullable=False)
    method: Mapped[str] = mapped_column(
        Enum(
            ForecastMethod,
            name="forecast_method",
            native_enum=True,
            create_type=False,
            values_callable=lambda cls: [member.value for member in cls],
        ),
        nullable=False,
    )
    params: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(Text, nullable=False)
    wmape: Mapped[float | None] = mapped_column(Numeric(), nullable=True)
    mae: Mapped[float | None] = mapped_column(Numeric(), nullable=True)
    bias: Mapped[float | None] = mapped_column(Numeric(), nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_forecast_runs_created_by", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    site = relationship("Site")
    creator = relationship("User", foreign_keys=[created_by])


class Forecast(Base):
    __tablename__ = "forecasts"
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "team_id",
            "job_role_id",
            "shift_block_id",
            "date",
            name="uq_forecasts_run_grain_date",
        ),
        CheckConstraint("required_headcount >= 0", name="ck_forecasts_required_headcount_nonneg"),
        CheckConstraint("p10 <= p90", name="ck_forecasts_interval_order"),
        Index("ix_forecasts_team_date", "team_id", "date"),
        Index("ix_forecasts_run_id", "run_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("forecast_runs.id", name="fk_forecasts_run_id", ondelete="CASCADE"),
        nullable=False,
    )
    team_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("teams.id", name="fk_forecasts_team_id", ondelete="RESTRICT"),
        nullable=False,
    )
    job_role_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("job_roles.id", name="fk_forecasts_job_role_id", ondelete="RESTRICT"),
        nullable=False,
    )
    shift_block_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("shift_blocks.id", name="fk_forecasts_shift_block_id", ondelete="RESTRICT"),
        nullable=False,
    )
    date: Mapped[date] = mapped_column(Date(), nullable=False)
    required_headcount: Mapped[int] = mapped_column(Integer, nullable=False)
    p10: Mapped[float] = mapped_column(Numeric(), nullable=False)
    p90: Mapped[float] = mapped_column(Numeric(), nullable=False)
    method: Mapped[str] = mapped_column(
        Enum(
            ForecastMethod,
            name="forecast_method",
            native_enum=True,
            create_type=False,
            values_callable=lambda cls: [member.value for member in cls],
        ),
        nullable=False,
    )

    run = relationship("ForecastRun")
    team = relationship("Team")
    job_role = relationship("JobRole")
    shift_block = relationship("ShiftBlock")


class ForecastOverride(Base):
    __tablename__ = "forecast_overrides"
    __table_args__ = (
        UniqueConstraint(
            "team_id",
            "job_role_id",
            "shift_block_id",
            "date",
            name="uq_forecast_overrides_grain_date",
        ),
        CheckConstraint(
            "required_headcount >= 0", name="ck_forecast_overrides_required_headcount_nonneg"
        ),
        Index("ix_forecast_overrides_team_date", "team_id", "date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    team_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("teams.id", name="fk_forecast_overrides_team_id", ondelete="RESTRICT"),
        nullable=False,
    )
    job_role_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("job_roles.id", name="fk_forecast_overrides_job_role_id", ondelete="RESTRICT"),
        nullable=False,
    )
    shift_block_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "shift_blocks.id", name="fk_forecast_overrides_shift_block_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    date: Mapped[date] = mapped_column(Date(), nullable=False)
    required_headcount: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_forecast_overrides_created_by", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    team = relationship("Team")
    job_role = relationship("JobRole")
    shift_block = relationship("ShiftBlock")
    creator = relationship("User", foreign_keys=[created_by])


class ForecastEvaluation(Base):
    __tablename__ = "forecast_evaluations"
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "team_id",
            "job_role_id",
            "shift_block_id",
            "eval_date",
            name="uq_forecast_evaluations_run_grain_date",
        ),
        Index("ix_forecast_evaluations_run_id", "run_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("forecast_runs.id", name="fk_forecast_evaluations_run_id", ondelete="CASCADE"),
        nullable=False,
    )
    team_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("teams.id", name="fk_forecast_evaluations_team_id", ondelete="RESTRICT"),
        nullable=False,
    )
    job_role_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("job_roles.id", name="fk_forecast_evaluations_job_role_id", ondelete="RESTRICT"),
        nullable=False,
    )
    shift_block_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "shift_blocks.id", name="fk_forecast_evaluations_shift_block_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    eval_date: Mapped[date] = mapped_column(Date(), nullable=False)
    predicted: Mapped[float] = mapped_column(Numeric(), nullable=False)
    actual: Mapped[int] = mapped_column(Integer, nullable=False)
    abs_error: Mapped[float] = mapped_column(Numeric(), nullable=False)

    run = relationship("ForecastRun")
    team = relationship("Team")
    job_role = relationship("JobRole")
    shift_block = relationship("ShiftBlock")
