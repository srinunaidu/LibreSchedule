# SPDX-License-Identifier: Apache-2.0
"""Code-defined permission map: a cell string -> set of role codes (AD-7).

Every authenticated route declares exactly one cell (``x-permission``). The map
is the single source of truth for both enforcement and OpenAPI annotation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

ADMIN = "admin"
ANALYST = "analyst"
ESS = "ess"

ALL_ROLES: frozenset[str] = frozenset({ADMIN, ANALYST, ESS})

# B02 permission cells. Values are the role codes allowed to perform the action.
PERMISSIONS: Final[dict[str, frozenset[str]]] = {
    # auth self-service (any authenticated account)
    "auth.me": ALL_ROLES,
    "auth.logout": ALL_ROLES,
    "auth.change_password": ALL_ROLES,
    # user administration (Admin only)
    "users.read": frozenset({ADMIN}),
    "users.create": frozenset({ADMIN}),
    "users.update": frozenset({ADMIN}),
    "users.update.role": frozenset({ADMIN}),
    "users.reset": frozenset({ADMIN}),
    "users.invite": frozenset({ADMIN}),
    # audit (Admin full + export; Analyst scoped read)
    "audit.read": frozenset({ADMIN, ANALYST}),
    "audit.export": frozenset({ADMIN}),
    # signup requests (B03a)
    "signup_requests.read": frozenset({ADMIN, ANALYST}),
    "signup_requests.approve": frozenset({ADMIN}),
    "signup_requests.reject": frozenset({ADMIN}),
    # SMTP admin test (B03a)
    "smtp.test": frozenset({ADMIN}),
    # jobs (B04) - scope (Analyst kind/ownership) enforced in service
    "jobs.read": frozenset({ADMIN, ANALYST}),
    "jobs.cancel": frozenset({ADMIN, ANALYST}),
    # org config (B05)
    "sites.read": frozenset({ADMIN, ANALYST}),
    "sites.create": frozenset({ADMIN, ANALYST}),
    "sites.update": frozenset({ADMIN, ANALYST}),
    "sites.archive": frozenset({ADMIN}),
    "teams.read": frozenset({ADMIN, ANALYST}),
    "teams.create": frozenset({ADMIN, ANALYST}),
    "teams.update": frozenset({ADMIN, ANALYST}),
    "teams.archive": frozenset({ADMIN}),
    "job_roles.read": frozenset({ADMIN, ANALYST}),
    "job_roles.create": frozenset({ADMIN, ANALYST}),
    "job_roles.update": frozenset({ADMIN, ANALYST}),
    "job_roles.archive": frozenset({ADMIN}),
    "skills.read": frozenset({ADMIN, ANALYST}),
    "skills.create": frozenset({ADMIN, ANALYST}),
    "skills.update": frozenset({ADMIN, ANALYST}),
    "skills.archive": frozenset({ADMIN}),
    "shift_blocks.read": frozenset({ADMIN, ANALYST}),
    "shift_blocks.create": frozenset({ADMIN, ANALYST}),
    "shift_blocks.update": frozenset({ADMIN, ANALYST}),
    "shift_blocks.archive": frozenset({ADMIN}),
    "shift_templates.read": frozenset({ADMIN, ANALYST}),
    "shift_templates.create": frozenset({ADMIN, ANALYST}),
    "shift_templates.update": frozenset({ADMIN, ANALYST}),
    "shift_templates.archive": frozenset({ADMIN}),
    "shift_patterns.read": frozenset({ADMIN, ANALYST}),
    "shift_patterns.create": frozenset({ADMIN, ANALYST}),
    "shift_patterns.update": frozenset({ADMIN, ANALYST}),
    "shift_patterns.archive": frozenset({ADMIN}),
    # workforce (B06)
    "employees.read": frozenset({ADMIN, ANALYST}),
    "employees.read_self": frozenset({ADMIN, ANALYST, ESS}),
    "employees.create": frozenset({ADMIN, ANALYST}),
    "employees.update": frozenset({ADMIN, ANALYST}),
    "employees.archive": frozenset({ADMIN}),
    "employees.delete": frozenset({ADMIN}),
    "employee_skills.read": frozenset({ADMIN, ANALYST}),
    "employee_skills.read_self": frozenset({ADMIN, ANALYST, ESS}),
    "employee_skills.create": frozenset({ADMIN, ANALYST}),
    "employee_skills.update": frozenset({ADMIN, ANALYST}),
    "employee_skills.delete": frozenset({ADMIN, ANALYST}),
    "pattern_assignments.read": frozenset({ADMIN, ANALYST}),
    "pattern_assignments.create": frozenset({ADMIN, ANALYST}),
    "pattern_assignments.update": frozenset({ADMIN, ANALYST}),
    # holidays (B07)
    "holidays.read": frozenset({ADMIN, ANALYST}),
    "holidays.create": frozenset({ADMIN}),
    "holidays.update": frozenset({ADMIN}),
    "holidays.delete": frozenset({ADMIN}),
    # settings (B07)
    "settings.read": frozenset({ADMIN, ANALYST}),
    "settings.update": frozenset({ADMIN}),
    # availability (B08)
    "availability.read": frozenset({ADMIN, ANALYST}),
    "availability.read_self": frozenset({ADMIN, ANALYST, ESS}),
    "availability.create": frozenset({ADMIN}),
    "availability.update": frozenset({ADMIN, ANALYST}),
    "availability.delete": frozenset({ADMIN}),
    "availability.create_self": frozenset({ADMIN, ESS}),
    "availability.update_self": frozenset({ADMIN, ANALYST, ESS}),
    "availability.delete_self": frozenset({ADMIN, ESS}),
    # time-off types (B09)
    "time_off_types.read": frozenset({ADMIN, ANALYST, ESS}),
    "time_off_types.create": frozenset({ADMIN}),
    "time_off_types.update": frozenset({ADMIN}),
    "time_off_types.delete": frozenset({ADMIN}),
    # time-off requests (B09)
    "time_off.read": frozenset({ADMIN, ANALYST}),
    "time_off.approve": frozenset({ADMIN, ANALYST}),
    "time_off.decline": frozenset({ADMIN, ANALYST}),
    "time_off.cancel": frozenset({ADMIN}),
    "time_off.read_self": frozenset({ADMIN, ANALYST, ESS}),
    "time_off.create_self": frozenset({ADMIN, ANALYST, ESS}),
    "time_off.cancel_self": frozenset({ADMIN, ANALYST, ESS}),
    # demand history (B14)
    "demand_history.read": frozenset({ADMIN, ANALYST}),
    "demand_history.create": frozenset({ADMIN, ANALYST}),
    "demand_history.update": frozenset({ADMIN, ANALYST}),
    "demand_history.delete": frozenset({ADMIN, ANALYST}),
    # setup / config (B10) - Admin only
    "setup.read": frozenset({ADMIN}),
    "setup.write": frozenset({ADMIN}),
    "config.export": frozenset({ADMIN}),
    "config.apply": frozenset({ADMIN}),
    # backups (B11) - Admin only
    "backups.read": frozenset({ADMIN}),
    "backups.create": frozenset({ADMIN}),
    "backups.download": frozenset({ADMIN}),
    "backups.restore": frozenset({ADMIN}),
    # update check (B11) - read Admin+Analyst (summary), run Admin only
    "update_check.read": frozenset({ADMIN, ANALYST}),
    "update_check.run": frozenset({ADMIN}),
    # Portal-triggered update (OPS-1, Tier 1) - Admin only
    "update_apply.read": frozenset({ADMIN}),
    "update_apply.run": frozenset({ADMIN}),
    # system status (B11) - Admin+Analyst read-only
    "system.read": frozenset({ADMIN, ANALYST}),
    # admin center (OPS-2) - Admin only
    "admin_jobs.read": frozenset({ADMIN}),
    "admin_jobs.retry": frozenset({ADMIN}),
    "admin_jobs.cancel": frozenset({ADMIN}),
    "admin_exports.read": frozenset({ADMIN}),
    "announcements.read": frozenset({ADMIN}),
    "announcements.write": frozenset({ADMIN}),
    "announcements.read_self": ALL_ROLES,
    "runtime.read": frozenset({ADMIN}),
    "runtime.update": frozenset({ADMIN}),
    "sessions.read": frozenset({ADMIN}),
    "sessions.manage": frozenset({ADMIN}),
    "admin_overview.read": frozenset({ADMIN}),
    "admin_data_quality.read": frozenset({ADMIN}),
    # imports (B12) - Admin only (owner decision: all imports restricted to Admin)
    "imports.read": frozenset({ADMIN}),
    "imports.upload": frozenset({ADMIN}),
    "imports.manage": frozenset({ADMIN}),
    "imports.commit": frozenset({ADMIN}),
    "imports.download": frozenset({ADMIN}),
    "imports.templates.read": frozenset({ADMIN}),
    # forecasting (B15)
    "forecast_runs.read": frozenset({ADMIN, ANALYST}),
    "forecast_runs.create": frozenset({ADMIN, ANALYST}),
    "forecast_runs.cancel": frozenset({ADMIN, ANALYST}),
    "forecasts.read": frozenset({ADMIN, ANALYST}),
    "forecast_evaluations.read": frozenset({ADMIN, ANALYST}),
    "forecast_overrides.read": frozenset({ADMIN, ANALYST}),
    "forecast_overrides.create": frozenset({ADMIN, ANALYST}),
    "forecast_overrides.update": frozenset({ADMIN, ANALYST}),
    "forecast_overrides.delete": frozenset({ADMIN, ANALYST}),
    # schedules (B16)
    "schedules.read": frozenset({ADMIN, ANALYST}),
    "schedules.read_self": frozenset({ADMIN, ANALYST, ESS}),
    "schedules.create": frozenset({ADMIN, ANALYST}),
    "schedules.update": frozenset({ADMIN, ANALYST}),
    "schedules.publish": frozenset({ADMIN, ANALYST}),
    "schedules.delete": frozenset({ADMIN, ANALYST}),
    "schedule_change_requests.read": frozenset({ADMIN, ANALYST}),
    "schedule_change_requests.decide": frozenset({ADMIN, ANALYST}),
    "schedule_change_requests.read_self": frozenset({ADMIN, ANALYST, ESS}),
    "solver_runs.read": frozenset({ADMIN, ANALYST}),
    "solver_runs.start": frozenset({ADMIN, ANALYST}),
    "solver_runs.cancel": frozenset({ADMIN, ANALYST}),
    "schedule_presets.apply": frozenset({ADMIN}),
    # reports (B20)
    "reports.read": frozenset({ADMIN, ANALYST}),
    "reports.export": frozenset({ADMIN, ANALYST}),
    # notifications (B21) - owner-scoped
    "notifications.read_self": frozenset({ADMIN, ANALYST, ESS}),
    "notifications.update_self": frozenset({ADMIN, ANALYST, ESS}),
    # profile self-service (B21)
    "profile.read_self": frozenset({ADMIN, ANALYST, ESS}),
    "profile.update_self": frozenset({ADMIN, ANALYST, ESS}),
    # swap requests (B22)
    "swap_requests.read": frozenset({ADMIN, ANALYST}),
    "swap_requests.decide": frozenset({ADMIN, ANALYST}),
    "swap_requests.read_self": frozenset({ADMIN, ANALYST, ESS}),
    "swap_requests.create_self": frozenset({ADMIN, ANALYST, ESS}),
    "swap_requests.accept_self": frozenset({ADMIN, ANALYST, ESS}),
    "swap_requests.withdraw_self": frozenset({ADMIN, ANALYST, ESS}),
    # approvals inbox / open shifts (B23)
    "approvals.read": frozenset({ADMIN, ANALYST}),
    "approvals.decide": frozenset({ADMIN, ANALYST}),
    "open_shifts.read": frozenset({ADMIN, ANALYST}),
    "open_shifts.update": frozenset({ADMIN, ANALYST}),
}

# Audit actions an Analyst may read (workforce/schedule/import/forecast scope,
# foundation §5). Refined further in B11 (audit viewer).
ANALYST_AUDIT_ACTION_PREFIXES: Final[frozenset[str]] = frozenset(
    {
        "org.",  # org/entity (workforce + config) actions
        "time_off.",
        "swap.",
        "schedule.",
        "import.",
        "forecast.",
        "approval.",
        "open_shift.",
        "solver.",
        "availability.",
        "attendance.",
        "report.",
    }
)


@dataclass(frozen=True)
class Permission:
    """A permission cell (resource + action), e.g. ``users.read``."""

    resource: str
    action: str

    @property
    def cell(self) -> str:
        return f"{self.resource}.{self.action}"


def permission_allowed(role_code: str, cell: str) -> bool:
    """Return True when ``role_code`` may perform ``cell``."""
    allowed = PERMISSIONS.get(cell)
    if allowed is None:
        return False
    return role_code in allowed


def analyst_audit_scoped(action: str) -> bool:
    """Return True when ``action`` falls within the Analyst audit scope."""
    return any(action.startswith(prefix) for prefix in ANALYST_AUDIT_ACTION_PREFIXES)
