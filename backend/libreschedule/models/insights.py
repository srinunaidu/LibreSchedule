# SPDX-License-Identifier: Apache-2.0
"""Insights & alerts models (B24)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from libreschedule.db import Base
from libreschedule.models.auth import User

ALERT_KINDS: tuple[str, ...] = (
    "coverage_below",
    "forecast_wmape_above",
    "overtime_above",
    "fairness_spread_above",
    "open_shifts_above",
)


def utcnow() -> datetime:
    return datetime.now(UTC)


class AlertRule(Base):
    __tablename__ = "alert_rules"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('coverage_below','forecast_wmape_above','overtime_above',"
            "'fairness_spread_above','open_shifts_above')",
            name="ck_alert_rules_kind",
        ),
        UniqueConstraint("kind", "scope", name="uq_alert_rules_kind_scope"),
        Index("ix_alert_rules_enabled", "enabled"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    scope: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    threshold: Mapped[float] = mapped_column(Numeric(12, 4), nullable=False)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    updated_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_alert_rules_updated_by", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )

    updated_by_user: Mapped[User | None] = relationship(foreign_keys=[updated_by])
