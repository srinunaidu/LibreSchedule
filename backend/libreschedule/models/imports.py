# SPDX-License-Identifier: Apache-2.0
"""Import batches/rows ORM models (B12)."""

from __future__ import annotations

import enum
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM as PGEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from libreschedule.db import Base
from libreschedule.models.auth import User
from libreschedule.models.job import Job


def utcnow() -> datetime:
    return datetime.now(UTC)


class ImportStatus(enum.StrEnum):
    UPLOADED = "uploaded"
    PARSED = "parsed"
    VALIDATED = "validated"
    DRY_RUN_READY = "dry_run_ready"
    COMMITTING = "committing"
    COMMITTED = "committed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ImportType(enum.StrEnum):
    SITES = "sites"
    TEAMS = "teams"
    JOB_ROLES = "job_roles"
    SKILLS = "skills"
    SHIFT_BLOCKS = "shift_blocks"
    SHIFT_TEMPLATES = "shift_templates"
    SHIFT_PATTERNS = "shift_patterns"
    PATTERN_SLOTS = "pattern_slots"
    HOLIDAYS = "holidays"
    EMPLOYEES = "employees"
    EMPLOYEE_SKILLS = "employee_skills"
    PATTERN_ASSIGNMENTS = "pattern_assignments"
    AVAILABILITY = "availability"
    TIME_OFF = "time_off"
    DEMAND_HISTORY = "demand_history"
    ATTENDANCE = "attendance"
    USERS = "users"


IMPORT_TYPE_ENUM = PGEnum(
    *(e.value for e in ImportType),
    name="import_type",
    create_type=False,
)
IMPORT_STATUS_ENUM = PGEnum(
    *(e.value for e in ImportStatus),
    name="import_status",
    create_type=False,
)


class ImportBatch(Base):
    __tablename__ = "import_batches"
    __table_args__ = (
        Index("ix_import_batches_created_by_created_at", "created_by", "created_at"),
        Index("ix_import_batches_status", "status"),
        Index("ix_import_batches_type", "type"),
        Index(
            "uq_import_batches_committing_type_sha256",
            "type",
            "sha256",
            unique=True,
            postgresql_where=text("status = 'committing'"),
        ),
        CheckConstraint("size_bytes >= 0", name="ck_import_batches_size_nonneg"),
        CheckConstraint("row_count >= 0", name="ck_import_batches_row_count_nonneg"),
        CheckConstraint("valid_count >= 0", name="ck_import_batches_valid_count_nonneg"),
        CheckConstraint("error_count >= 0", name="ck_import_batches_error_count_nonneg"),
        CheckConstraint("warning_count >= 0", name="ck_import_batches_warning_count_nonneg"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    type: Mapped[str | None] = mapped_column(IMPORT_TYPE_ENUM, nullable=True)
    status: Mapped[str] = mapped_column(
        IMPORT_STATUS_ENUM,
        nullable=False,
        default=ImportStatus.UPLOADED.value,
        server_default=text("'uploaded'"),
    )
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    stored_path: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    valid_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    warning_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    mapping: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    options: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    validate_job_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("jobs.id", ondelete="SET NULL")
    )
    dry_run_job_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("jobs.id", ondelete="SET NULL")
    )
    commit_job_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("jobs.id", ondelete="SET NULL")
    )
    created_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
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
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dry_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    creator: Mapped[User | None] = relationship()
    validate_job: Mapped[Job | None] = relationship(foreign_keys=[validate_job_id])
    dry_run_job: Mapped[Job | None] = relationship(foreign_keys=[dry_run_job_id])
    commit_job: Mapped[Job | None] = relationship(foreign_keys=[commit_job_id])


class ImportRow(Base):
    __tablename__ = "import_rows"
    __table_args__ = (
        Index("ix_import_rows_batch_status", "batch_id", "status"),
        CheckConstraint("row_number >= 1", name="ck_import_rows_row_number_positive"),
        CheckConstraint(
            "status IN ('valid','warning','error','committed','skipped')",
            name="ck_import_rows_status",
        ),
        CheckConstraint(
            "action IS NULL OR action IN ('create','update','skip','error')",
            name="ck_import_rows_action",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    batch_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("import_batches.id", ondelete="CASCADE"), nullable=False
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    raw: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    normalized: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str | None] = mapped_column(Text)
    errors: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)

    batch: Mapped[ImportBatch] = relationship()
