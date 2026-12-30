# SPDX-License-Identifier: Apache-2.0
"""SQLAlchemy ORM models.

Importing models here keeps ``Base.metadata`` complete for Alembic and the
schema guard test. B02 adds the identity & audit tables.
"""

from __future__ import annotations

from libreschedule.models.auth import AuditLog, Role, Session, TokenKind, User, UserToken
from libreschedule.models.availability import AvailabilityOverride, AvailabilityRule, RuleKind
from libreschedule.models.holiday import Holiday
from libreschedule.models.job import Job, JobStatus
from libreschedule.models.org import (
    JobRole,
    ShiftBlock,
    ShiftPattern,
    ShiftPatternSlot,
    ShiftTemplate,
    Site,
    Skill,
    Team,
)
from libreschedule.models.setting import Setting
from libreschedule.models.signup import SignupRequest, SignupStatus
from libreschedule.models.workforce import (
    Employee,
    EmployeeSkill,
    EmploymentStatus,
    PatternAssignment,
)

__all__ = [
    "AuditLog",
    "AvailabilityOverride",
    "AvailabilityRule",
    "Employee",
    "EmployeeSkill",
    "EmploymentStatus",
    "Holiday",
    "Job",
    "JobRole",
    "JobStatus",
    "PatternAssignment",
    "Role",
    "RuleKind",
    "Session",
    "Setting",
    "ShiftBlock",
    "ShiftPattern",
    "ShiftPatternSlot",
    "ShiftTemplate",
    "SignupRequest",
    "SignupStatus",
    "Site",
    "Skill",
    "Team",
    "TokenKind",
    "User",
    "UserToken",
]
