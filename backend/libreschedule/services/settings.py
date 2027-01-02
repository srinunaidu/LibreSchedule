# SPDX-License-Identifier: Apache-2.0
"""Typed settings registry/defaults/validation (B07)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from libreschedule.errors import ProblemError

# Known keys (B07+). Order used for list endpoint.
KNOWN_KEYS: tuple[str, ...] = (
    "org",
    "workweek",
    "runtime",
    "schedule.defaults",
    "demand.defaults",
    "schedule.constraints",
    "solver.defaults",
    "forecast.defaults",
    "forecast.model_selection",
    "automation.defaults",
    "reports.defaults",
    "overtime.rules",
    "update_check",
    "backup",
    "compliance",
)

KNOWN_KEY_SET = frozenset(KNOWN_KEYS)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrgSettings(StrictModel):
    name: str = Field(default="LibreSchedule", min_length=1, max_length=255)
    default_timezone: str | None = Field(default=None, min_length=1, max_length=64)
    brand_name: str | None = Field(default=None, min_length=1, max_length=255)
    setup_completed: bool = False
    setup_completed_at: str | None = Field(default=None, min_length=1, max_length=64)


class WorkweekSettings(StrictModel):
    week_start: Literal["mon"] = "mon"
    workdays: list[int] = Field(default_factory=lambda: [1, 2, 3, 4, 5])

    @field_validator("workdays")
    @classmethod
    def _workdays(cls, v: list[int]) -> list[int]:
        if not v:
            raise ValueError("workdays must not be empty")
        if any(d < 1 or d > 7 for d in v):
            raise ValueError("workdays must contain ISO weekday ints 1..7")
        if len(set(v)) != len(v):
            raise ValueError("workdays must be unique")
        return sorted(v)


class ScheduleDefaultsSettings(StrictModel):
    horizon_weeks: int = Field(default=4, ge=1, le=8)
    publish_lead_days: int = Field(default=7, ge=0, le=30)
    auto_create_open_shifts: bool = False
    solver_time_cap_seconds: int = Field(default=60, ge=5, le=300)
    swap_expiry_hours: int = Field(default=48, ge=1, le=336)


class ScheduleConstraintsSettings(StrictModel):
    max_consecutive_days: int = Field(default=6, ge=1, le=14)
    # max_hours_per_week default comes from employee; null means "use employee max".
    max_hours_per_week_default: float | None = Field(default=None, gt=0, le=168)
    min_rest_hours: float = Field(default=11, ge=0, le=24)
    fairness_weight_weekends: float = Field(default=1.0, ge=0, le=100)
    fairness_weight_evenings: float = Field(default=1.0, ge=0, le=100)
    fairness_weight_hours: float = Field(default=1.0, ge=0, le=100)
    fairness_weight_overtime: float = Field(default=1.0, ge=0, le=100)
    overtime_rule: Literal["weekly_over_contracted", "daily_over_8", "seventh_day", "none"] = (
        "weekly_over_contracted"
    )


class SolverDefaultsSettings(StrictModel):
    time_limit_s: int = Field(default=30, ge=1, le=60)
    parallelism_hint: int = Field(default=1, ge=1, le=32)
    stability_weight: float = Field(default=1.0, ge=0, le=100)


class DemandDefaultsSettings(StrictModel):
    interval_minutes: Literal[30, 60] = 60
    auto_generate_mode: Literal["even_split", "profile"] = "even_split"


class ForecastDefaultsSettings(StrictModel):
    horizon_weeks: int = Field(default=4, ge=1, le=12)
    method: Literal["dow_trend", "dow_median"] = "dow_trend"


class ForecastModelSelectionSettings(StrictModel):
    # Global default model (also used as fallback for site/team).
    global_model_id: str = Field(default="dow_median_trend", min_length=1, max_length=128)
    # Per-site overrides keyed by site id as string.
    sites: dict[str, str] = Field(default_factory=dict)
    # Per-team overrides keyed by team id as string.
    teams: dict[str, str] = Field(default_factory=dict)

    @field_validator("global_model_id")
    @classmethod
    def _global_model(cls, v: str) -> str:
        from libreschedule.services.forecasting.registry import resolve_model_id

        return resolve_model_id(v)

    @field_validator("sites", "teams")
    @classmethod
    def _scope_models(cls, v: dict[str, str]) -> dict[str, str]:
        from libreschedule.services.forecasting.registry import resolve_model_id

        out: dict[str, str] = {}
        for raw_key, raw_model in v.items():
            if not raw_key.isdigit() or int(raw_key) <= 0:
                raise ValueError("scope keys must be positive integer IDs")
            out[str(int(raw_key))] = resolve_model_id(raw_model)
        return out


class AutomationDefaultsSettings(StrictModel):
    enabled_by_default: bool = False
    misfire_policy: Literal["skip", "run_once"] = "skip"
    default_timezone: str | None = Field(default=None, min_length=1, max_length=64)


class ReportsDefaultsSettings(StrictModel):
    default_format: Literal["csv", "xlsx"] = "csv"
    include_headers: bool = True
    default_timezone: str | None = Field(default=None, min_length=1, max_length=64)


class OvertimeRulesSettings(StrictModel):
    weekly_hours_threshold: Literal["contracted", "fixed"] = "contracted"
    fixed_hours: float | None = Field(default=None, gt=0, le=168)
    daily_hours: float | None = Field(default=None, gt=0, le=24)
    seventh_day: bool = False


class UpdateCheckSettings(StrictModel):
    enabled: bool = False
    repo: str | None = Field(default=None, min_length=1, max_length=255)
    # Cached status (written by update-check job/endpoint; B11).
    latest: str | None = Field(default=None, max_length=128)
    current: str | None = Field(default=None, max_length=128)
    checked_at: str | None = Field(default=None, max_length=64)
    compare_url: str | None = Field(default=None, max_length=1024)
    status: Literal["never", "ok", "error", "disabled"] = "never"
    last_error: str | None = Field(default=None, max_length=500)


class RuntimeSettings(StrictModel):
    maintenance_mode: bool = False
    maintenance_message: str | None = Field(default=None, max_length=500)
    imports_enabled: bool = True
    portal_updates_enabled: bool = True
    swaps_enabled: bool = True
    reports_export_enabled: bool = True


class BackupSettings(StrictModel):
    retention_days: int = Field(default=30, ge=1, le=365)
    path: str | None = Field(default=None, min_length=1, max_length=1024)


class ComplianceSettings(StrictModel):
    audit_retention_days: int = Field(default=365, ge=30, le=3650)
    legal_hold: bool = False
    export_include_metadata: bool = True


SCHEMAS: dict[str, type[StrictModel]] = {
    "org": OrgSettings,
    "workweek": WorkweekSettings,
    "runtime": RuntimeSettings,
    "schedule.defaults": ScheduleDefaultsSettings,
    "demand.defaults": DemandDefaultsSettings,
    "schedule.constraints": ScheduleConstraintsSettings,
    "solver.defaults": SolverDefaultsSettings,
    "forecast.defaults": ForecastDefaultsSettings,
    "forecast.model_selection": ForecastModelSelectionSettings,
    "automation.defaults": AutomationDefaultsSettings,
    "reports.defaults": ReportsDefaultsSettings,
    "overtime.rules": OvertimeRulesSettings,
    "update_check": UpdateCheckSettings,
    "backup": BackupSettings,
    "compliance": ComplianceSettings,
}


def ensure_known_key(key: str) -> None:
    if key not in KNOWN_KEY_SET:
        raise ProblemError(status=404, code="not_found", detail="Setting key not found.")


def default_for(key: str) -> dict[str, Any]:
    ensure_known_key(key)
    model = SCHEMAS[key]
    return model().model_dump(mode="json")


def validate_value(key: str, value: Any) -> dict[str, Any]:
    ensure_known_key(key)
    if not isinstance(value, dict):
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Setting value must be a JSON object.",
            errors=[{"field": "value", "code": "type_error", "message": "must be an object"}],
        )
    model = SCHEMAS[key]
    try:
        parsed = model.model_validate(value)
    except ValidationError as exc:
        errors: list[dict[str, Any]] = []
        for e in exc.errors():
            loc = ".".join(str(p) for p in e.get("loc", [])) or "value"
            errors.append(
                {
                    "field": loc,
                    "code": str(e.get("type", "validation_error")),
                    "message": str(e.get("msg", "invalid")),
                }
            )
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid setting value.",
            errors=errors,
        ) from None
    return parsed.model_dump(mode="json")
