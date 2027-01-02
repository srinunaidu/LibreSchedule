# SPDX-License-Identifier: Apache-2.0
"""SQLAlchemy ORM models.

Importing models here keeps ``Base.metadata`` complete for Alembic and the
schema guard test. B02 adds the identity & audit tables.
"""

from __future__ import annotations

from libreschedule.models.announcement import Announcement
from libreschedule.models.auth import AuditLog, Role, Session, TokenKind, User, UserToken
from libreschedule.models.availability import AvailabilityOverride, AvailabilityRule, RuleKind
from libreschedule.models.demand import (
    DemandHistory,
    DemandHistoryInterval,
    DemandTemplate,
    DemandTemplateRow,
)
from libreschedule.models.forecast import (
    Forecast,
    ForecastEvaluation,
    ForecastMethod,
    ForecastOverride,
    ForecastRun,
)
from libreschedule.models.holiday import Holiday
from libreschedule.models.imports import ImportBatch, ImportRow, ImportStatus, ImportType
from libreschedule.models.insights import ALERT_KINDS, AlertRule
from libreschedule.models.job import Job, JobStatus
from libreschedule.models.job_schedule import JobSchedule
from libreschedule.models.manager_scope import ManagerScope
from libreschedule.models.notification import Notification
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
from libreschedule.models.report_run import ReportRun
from libreschedule.models.schedule import (
    ChangeRequestKind,
    ChangeRequestStatus,
    Schedule,
    ScheduleAssignment,
    ScheduleChangeRequest,
    ScheduleStatus,
    SolverRun,
)
from libreschedule.models.schedule_audit import ScheduleEditAudit
from libreschedule.models.setting import Setting
from libreschedule.models.signup import SignupRequest, SignupStatus
from libreschedule.models.swap import SwapKind, SwapRequest, SwapStatus
from libreschedule.models.time_off import (
    PartialDay,
    TimeOffDay,
    TimeOffRequest,
    TimeOffStatus,
    TimeOffType,
)
from libreschedule.models.workforce import (
    Employee,
    EmployeeSkill,
    EmploymentStatus,
    PatternAssignment,
)

__all__ = [
    "ALERT_KINDS",
    "AlertRule",
    "Announcement",
    "AuditLog",
    "AvailabilityOverride",
    "AvailabilityRule",
    "ChangeRequestKind",
    "ChangeRequestStatus",
    "DemandHistory",
    "DemandHistoryInterval",
    "DemandTemplate",
    "DemandTemplateRow",
    "Employee",
    "Forecast",
    "ForecastEvaluation",
    "ForecastMethod",
    "ForecastOverride",
    "ForecastRun",
    "EmployeeSkill",
    "EmploymentStatus",
    "Holiday",
    "ImportBatch",
    "ImportRow",
    "ImportStatus",
    "ImportType",
    "Job",
    "JobRole",
    "JobSchedule",
    "ManagerScope",
    "JobStatus",
    "Notification",
    "ReportRun",
    "SwapKind",
    "SwapRequest",
    "SwapStatus",
    "PartialDay",
    "PatternAssignment",
    "Role",
    "RuleKind",
    "Session",
    "Schedule",
    "ScheduleAssignment",
    "ScheduleChangeRequest",
    "ScheduleEditAudit",
    "ScheduleStatus",
    "Setting",
    "ShiftBlock",
    "ShiftPattern",
    "ShiftPatternSlot",
    "ShiftTemplate",
    "SignupRequest",
    "SignupStatus",
    "Site",
    "Skill",
    "SolverRun",
    "Team",
    "TimeOffDay",
    "TimeOffRequest",
    "TimeOffStatus",
    "TimeOffType",
    "TokenKind",
    "User",
    "UserToken",
]
