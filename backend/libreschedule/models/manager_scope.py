# SPDX-License-Identifier: Apache-2.0
"""Manager site/team scoping (Phase 1)."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column

from libreschedule.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class ManagerScope(Base):
    __tablename__ = "manager_scopes"
    __table_args__ = (
        Index("ix_manager_scopes_user_id", "user_id"),
        Index(
            "uq_manager_scopes_user_site",
            "user_id",
            "site_id",
            unique=True,
            postgresql_where=text("site_id IS NOT NULL"),
        ),
        Index(
            "uq_manager_scopes_user_team",
            "user_id",
            "team_id",
            unique=True,
            postgresql_where=text("team_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", name="fk_manager_scopes_user_id", ondelete="CASCADE"),
        nullable=False,
    )
    site_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("sites.id", name="fk_manager_scopes_site_id", ondelete="CASCADE"),
        nullable=True,
    )
    team_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("teams.id", name="fk_manager_scopes_team_id", ondelete="CASCADE"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
