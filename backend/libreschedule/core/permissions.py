# SPDX-License-Identifier: Apache-2.0
"""Code-defined permission map: a cell string -> set of role codes (AD-7).

Every authenticated route declares exactly one cell (``x-permission``). The map
is the single source of truth for both enforcement and OpenAPI annotation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

ADMIN = "admin"
MANAGER = "manager"
ANALYST = "analyst"
ESS = "ess"

ALL_ROLES: frozenset[str] = frozenset({ADMIN, MANAGER, ANALYST, ESS})
# Operational roles share planning/workforce access; Manager additionally gets
# the advanced schedule editor. Admin-only audit/ops cells are excluded below.
OPS_ROLES: frozenset[str] = frozenset({ADMIN, MANAGER, ANALYST})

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
    "users.scopes": frozenset({ADMIN}),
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
    # job schedules (V06-S5)
    "job_schedules.read": frozenset({ADMIN, ANALYST}),
    "job_schedules.create": frozenset({ADMIN}),
    "job_schedules.update": frozenset({ADMIN}),
    "job_schedules.delete": frozenset({ADMIN}),
    "job_schedules.run": frozenset({ADMIN}),
    # org config (B05)
    "sites.read": OPS_ROLES,
    "sites.create": OPS_ROLES,
    "sites.update": OPS_ROLES,
    "sites.archive": frozenset({ADMIN}),
    "teams.read": OPS_ROLES,
    "teams.create": OPS_ROLES,
    "teams.update": OPS_ROLES,
    "teams.archive": frozenset({ADMIN}),
    "job_roles.read": OPS_ROLES,
    "job_roles.create": OPS_ROLES,
    "job_roles.update": OPS_ROLES,
    "job_roles.archive": frozenset({ADMIN}),
    "skills.read": OPS_ROLES,
    "skills.create": OPS_ROLES,
    "skills.update": OPS_ROLES,
    "skills.archive": frozenset({ADMIN}),
    "shift_blocks.read": OPS_ROLES,
    "shift_blocks.create": OPS_ROLES,
    "shift_blocks.update": OPS_ROLES,
    "shift_blocks.archive": frozenset({ADMIN}),
    "shift_templates.read": OPS_ROLES,
    "shift_templates.create": OPS_ROLES,
    "shift_templates.update": OPS_ROLES,
    "shift_templates.archive": frozenset({ADMIN}),
    "shift_patterns.read": OPS_ROLES,
    "shift_patterns.create": OPS_ROLES,
    "shift_patterns.update": OPS_ROLES,
    "shift_patterns.archive": frozenset({ADMIN}),
    # workforce (B06)
    "employees.read": OPS_ROLES,
    "employees.read_self": ALL_ROLES,
    "employees.create": OPS_ROLES,
    "employees.update": OPS_ROLES,
    "employees.archive": frozenset({ADMIN}),
    "employees.delete": frozenset({ADMIN}),
    "employee_skills.read": OPS_ROLES,
    "employee_skills.read_self": ALL_ROLES,
    "employee_skills.create": OPS_ROLES,
    "employee_skills.update": OPS_ROLES,
    "employee_skills.delete": OPS_ROLES,
    "pattern_assignments.read": OPS_ROLES,
    "pattern_assignments.create": OPS_ROLES,
    "pattern_assignments.update": OPS_ROLES,
    # holidays (B07)
    "holidays.read": OPS_ROLES,
    "holidays.create": frozenset({ADMIN}),
    "holidays.update": frozenset({ADMIN}),
    "holidays.delete": frozenset({ADMIN}),
    # settings (B07)
    "settings.read": OPS_ROLES,
    "settings.update": frozenset({ADMIN}),
    # availability (B08)
    "availability.read": OPS_ROLES,
    "availability.read_self": ALL_ROLES,
    "availability.create": frozenset({ADMIN}),
    "availability.update": OPS_ROLES,
    "availability.delete": frozenset({ADMIN}),
    "availability.create_self": frozenset({ADMIN, ESS}),
    "availability.update_self": ALL_ROLES,
    "availability.delete_self": frozenset({ADMIN, ESS}),
    # time-off types (B09)
    "time_off_types.read": ALL_ROLES,
    "time_off_types.create": frozenset({ADMIN}),
    "time_off_types.update": frozenset({ADMIN}),
    "time_off_types.delete": frozenset({ADMIN}),
    # time-off requests (B09)
    "time_off.read": OPS_ROLES,
    "time_off.approve": OPS_ROLES,
    "time_off.decline": OPS_ROLES,
    "time_off.cancel": frozenset({ADMIN}),
    "time_off.read_self": ALL_ROLES,
    "time_off.create_self": ALL_ROLES,
    "time_off.cancel_self": ALL_ROLES,
    # demand history (B14)
    "demand_history.read": OPS_ROLES,
    "demand_history.create": OPS_ROLES,
    "demand_history.update": OPS_ROLES,
    "demand_history.delete": OPS_ROLES,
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
    # advanced schedule editor (Manager + Admin) and Admin-only complete audit
    "schedule_editor.read": frozenset({ADMIN, MANAGER}),
    "schedule_editor.write": frozenset({ADMIN, MANAGER}),
    "schedule_editor.bulk": frozenset({ADMIN, MANAGER}),
    "schedule_audit.read": frozenset({ADMIN}),
    "schedule_audit.export": frozenset({ADMIN}),
    "schedule_audit.rollback": frozenset({ADMIN}),
    "compliance.export": frozenset({ADMIN}),
    "roles.read": frozenset({ADMIN}),
    # imports (B12) - Admin only (owner decision: all imports restricted to Admin)
    "imports.read": frozenset({ADMIN}),
    "imports.upload": frozenset({ADMIN}),
    "imports.manage": frozenset({ADMIN}),
    "imports.commit": frozenset({ADMIN}),
    "imports.download": frozenset({ADMIN}),
    "imports.templates.read": frozenset({ADMIN}),
    # forecasting (B15)
    "forecast_runs.read": OPS_ROLES,
    "forecast_runs.create": OPS_ROLES,
    "forecast_runs.cancel": OPS_ROLES,
    "forecasts.read": OPS_ROLES,
    "forecast_evaluations.read": OPS_ROLES,
    "forecast_overrides.read": OPS_ROLES,
    "forecast_overrides.create": OPS_ROLES,
    "forecast_overrides.update": OPS_ROLES,
    "forecast_overrides.delete": OPS_ROLES,
    # schedules (B16)
    "schedules.read": OPS_ROLES,
    "schedules.read_self": ALL_ROLES,
    "schedules.create": OPS_ROLES,
    "schedules.update": OPS_ROLES,
    "schedules.publish": frozenset({ADMIN}),
    "schedules.submit_approval": frozenset({ADMIN, MANAGER}),
    "schedules.approve": frozenset({ADMIN}),
    "schedules.reject_approval": frozenset({ADMIN}),
    "schedules.delete": OPS_ROLES,
    "schedules.bulk_publish": frozenset({ADMIN}),
    "schedule_change_requests.read": OPS_ROLES,
    "schedule_change_requests.decide": OPS_ROLES,
    "schedule_change_requests.read_self": ALL_ROLES,
    "solver_runs.read": OPS_ROLES,
    "solver_runs.start": OPS_ROLES,
    "solver_runs.cancel": OPS_ROLES,
    "schedule_presets.apply": frozenset({ADMIN}),
    # reports (B20)
    "reports.read": OPS_ROLES,
    "reports.export": OPS_ROLES,
    # insights & alerts (B24)
    "insights.read": OPS_ROLES,
    "insights.configure": frozenset({ADMIN, ANALYST}),
    "insights.read_self": ALL_ROLES,
    # role dashboards (B25)
    "dashboard.read": ALL_ROLES,
    # notifications (B21) - owner-scoped
    "notifications.read_self": ALL_ROLES,
    "notifications.update_self": ALL_ROLES,
    # profile self-service (B21)
    "profile.read_self": ALL_ROLES,
    "profile.update_self": ALL_ROLES,
    # swap requests (B22)
    "swap_requests.read": OPS_ROLES,
    "swap_requests.decide": OPS_ROLES,
    "swap_requests.read_self": ALL_ROLES,
    "swap_requests.create_self": ALL_ROLES,
    "swap_requests.accept_self": ALL_ROLES,
    "swap_requests.withdraw_self": ALL_ROLES,
    # approvals inbox / open shifts (B23)
    "approvals.read": OPS_ROLES,
    "approvals.decide": OPS_ROLES,
    "open_shifts.read": OPS_ROLES,
    "open_shifts.update": OPS_ROLES,
}

# Audit actions an Analyst may read (workforce/schedule/import/forecast scope,
# foundation §5). Refined further in B11 (audit viewer).
ANALYST_AUDIT_ACTION_PREFIXES: Final[frozenset[str]] = frozenset(
    {
        "org.",  # org/entity (workforce + config) actions
        "time_off.",
        "swap.",
        "import.",
        "forecast.",
        "approval.",
        "solver.",
        "availability.",
        "attendance.",
        "report.",
        "alert_rule.",
        "alerts.",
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
