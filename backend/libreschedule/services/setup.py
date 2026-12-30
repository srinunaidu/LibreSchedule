# SPDX-License-Identifier: Apache-2.0
"""Setup wizard, declarative config export/apply, and presets (B10)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.errors import ProblemError
from libreschedule.models.holiday import Holiday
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
from libreschedule.services.org import (
    validate_shift_block_window,
    validate_shift_template,
    validate_timezone,
)
from libreschedule.services.settings import (
    KNOWN_KEYS,
    default_for,
    validate_value,
)

CONFIG_VERSION = "libreschedule-config.v1"
# Settings keys allowed in config export/apply (B10 contract).
CONFIG_SETTING_KEYS: tuple[str, ...] = (
    "org",
    "workweek",
    "schedule.defaults",
    "forecast.defaults",
    "overtime.rules",
)
CONFIG_SETTING_KEY_SET = frozenset(CONFIG_SETTING_KEYS)

PRESETS_DIR = Path(__file__).resolve().parents[1] / "presets"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CfgOrg(Strict):
    name: str = Field(min_length=1, max_length=255)
    default_timezone: str | None = Field(default=None, min_length=1, max_length=64)
    brand_name: str | None = Field(default=None, min_length=1, max_length=255)


class CfgSite(Strict):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    timezone: str = Field(min_length=1, max_length=64)
    address: str | None = Field(default=None, max_length=1000)


class CfgTeam(Strict):
    site_code: str = Field(min_length=1, max_length=64)
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)


class CfgNamed(Strict):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)


class CfgShiftBlock(Strict):
    site_code: str = Field(min_length=1, max_length=64)
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    window_start: time
    window_end: time
    sort_order: int = 0


class CfgShiftTemplate(Strict):
    site_code: str = Field(min_length=1, max_length=64)
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    shift_block_code: str = Field(min_length=1, max_length=64)
    start_time: time
    end_time: time
    duration_minutes: int = Field(gt=0, le=1440)
    break_minutes: int = Field(ge=0)
    crosses_midnight: bool = False
    required_skill_code: str | None = Field(default=None, min_length=1, max_length=64)


class CfgPatternSlot(Strict):
    week_index: int = Field(ge=0)
    weekday: int = Field(ge=1, le=7)
    shift_template_code: str | None = Field(default=None, min_length=1, max_length=64)


class CfgShiftPattern(Strict):
    site_code: str = Field(min_length=1, max_length=64)
    team_code: str | None = Field(default=None, min_length=1, max_length=64)
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    cycle_weeks: int = Field(ge=1, le=8)
    anchor_date: date
    slots: list[CfgPatternSlot] = Field(default_factory=list)

    @field_validator("slots")
    @classmethod
    def _dedupe_slots(cls, v: list[CfgPatternSlot]) -> list[CfgPatternSlot]:
        seen: set[tuple[int, int]] = set()
        for s in v:
            k = (s.week_index, s.weekday)
            if k in seen:
                raise ValueError(f"duplicate slot week_index={s.week_index} weekday={s.weekday}")
            seen.add(k)
        return v


class CfgHoliday(Strict):
    site_code: str = Field(min_length=1, max_length=64)
    date: date
    name: str = Field(min_length=1, max_length=255)


class ConfigV1(Strict):
    version: Literal["libreschedule-config.v1"]
    exported_at: str | None = None
    org: CfgOrg | None = None
    settings: dict[str, dict[str, Any]] = Field(default_factory=dict)
    sites: list[CfgSite] = Field(default_factory=list)
    teams: list[CfgTeam] = Field(default_factory=list)
    job_roles: list[CfgNamed] = Field(default_factory=list)
    skills: list[CfgNamed] = Field(default_factory=list)
    shift_blocks: list[CfgShiftBlock] = Field(default_factory=list)
    shift_templates: list[CfgShiftTemplate] = Field(default_factory=list)
    shift_patterns: list[CfgShiftPattern] = Field(default_factory=list)
    holidays: list[CfgHoliday] = Field(default_factory=list)


@dataclass
class ApplySummary:
    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    sha256: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "created": self.created,
            "updated": self.updated,
            "skipped": self.skipped,
            "errors": self.errors,
            "warnings": self.warnings,
            "sha256": self.sha256,
        }


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _parse_time(v: Any, field_name: str, path: str) -> time:
    if isinstance(v, time):
        return v
    if isinstance(v, str):
        try:
            parts = v.split(":")
            if len(parts) < 2:
                raise ValueError
            h, m = int(parts[0]), int(parts[1])
            s = int(parts[2]) if len(parts) > 2 else 0
            return time(hour=h, minute=m, second=s)
        except Exception:
            pass
    raise ProblemError(
        status=422,
        code="validation_error",
        detail=f"Invalid time for {field_name}",
        errors=[{"field": path, "code": "invalid_time", "message": "expected HH:MM or HH:MM:SS"}],
    )


def parse_config_document(raw: Any) -> ConfigV1:
    if not isinstance(raw, dict):
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Config document must be a JSON object.",
            errors=[{"field": "body", "code": "type_error", "message": "must be an object"}],
        )
    version = raw.get("version")
    if version != CONFIG_VERSION:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"Unsupported config version: {version!r}",
            errors=[
                {
                    "field": "version",
                    "code": "unsupported_version",
                    "message": f"Expected {CONFIG_VERSION}",
                }
            ],
        )
    try:
        return ConfigV1.model_validate(raw)
    except ValidationError as exc:
        errors: list[dict[str, Any]] = []
        for e in exc.errors() or []:
            loc = ".".join(str(p) for p in e.get("loc", [])) or "body"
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
            detail="Invalid config document.",
            errors=errors,
        ) from None


def _org_settings_payload(db: OrmSession) -> dict[str, Any]:
    row = db.get(Setting, "org")
    if row is None:
        return default_for("org")
    # Merge with defaults so new fields (setup_completed*) appear.
    base = default_for("org")
    base.update(row.value)
    return base


def export_config(db: OrmSession) -> dict[str, Any]:
    """Export current org config as a libreschedule-config.v1 document (no secrets/PII)."""
    sites = list(db.scalars(select(Site).order_by(Site.code)).all())
    site_code_by_id = {s.id: s.code for s in sites}

    teams = list(db.scalars(select(Team).order_by(Team.site_id, Team.code)).all())
    job_roles = list(db.scalars(select(JobRole).order_by(JobRole.code)).all())
    skills = list(db.scalars(select(Skill).order_by(Skill.code)).all())
    blocks = list(
        db.scalars(select(ShiftBlock).order_by(ShiftBlock.site_id, ShiftBlock.code)).all()
    )
    block_code_by_id = {b.id: b.code for b in blocks}
    templates = list(
        db.scalars(select(ShiftTemplate).order_by(ShiftTemplate.site_id, ShiftTemplate.code)).all()
    )
    template_code_by_id = {t.id: t.code for t in templates}
    patterns = list(
        db.scalars(select(ShiftPattern).order_by(ShiftPattern.site_id, ShiftPattern.code)).all()
    )
    slots = list(
        db.scalars(
            select(ShiftPatternSlot).order_by(
                ShiftPatternSlot.pattern_id, ShiftPatternSlot.week_index, ShiftPatternSlot.weekday
            )
        ).all()
    )
    slots_by_pattern: dict[int, list[ShiftPatternSlot]] = {}
    for sl in slots:
        slots_by_pattern.setdefault(sl.pattern_id, []).append(sl)
    holidays = list(db.scalars(select(Holiday).order_by(Holiday.site_id, Holiday.date)).all())
    team_code_by_id = {t.id: t.code for t in teams}
    skill_code_by_id = {s.id: s.code for s in skills}

    org_payload = _org_settings_payload(db)
    # Export org identity fields only (no setup_completed* internal state).
    org = {
        "name": org_payload.get("name", "LibreSchedule"),
        "default_timezone": org_payload.get("default_timezone"),
        "brand_name": org_payload.get("brand_name"),
    }

    settings_out: dict[str, dict[str, Any]] = {}
    for key in CONFIG_SETTING_KEYS:
        if key == "org":
            # org handled separately
            continue
        row = db.get(Setting, key)
        settings_out[key] = row.value if row is not None else default_for(key)
    # include org in settings as well for round-trip completeness (allowed key)
    settings_out["org"] = {
        k: v
        for k, v in org_payload.items()
        if k in ("name", "default_timezone", "brand_name", "setup_completed", "setup_completed_at")
    }

    doc: dict[str, Any] = {
        "version": CONFIG_VERSION,
        "exported_at": datetime.now(UTC).isoformat(),
        "org": org,
        "settings": settings_out,
        "sites": [
            {
                "code": s.code,
                "name": s.name,
                "timezone": s.timezone,
                "address": s.address,
            }
            for s in sites
        ],
        "teams": [
            {
                "site_code": site_code_by_id.get(t.site_id, ""),
                "code": t.code,
                "name": t.name,
            }
            for t in teams
            if t.site_id in site_code_by_id
        ],
        "job_roles": [{"code": r.code, "name": r.name} for r in job_roles],
        "skills": [{"code": s.code, "name": s.name} for s in skills],
        "shift_blocks": [
            {
                "site_code": site_code_by_id.get(b.site_id, ""),
                "code": b.code,
                "name": b.name,
                "window_start": b.window_start.strftime("%H:%M:%S"),
                "window_end": b.window_end.strftime("%H:%M:%S"),
                "sort_order": b.sort_order,
            }
            for b in blocks
            if b.site_id in site_code_by_id
        ],
        "shift_templates": [
            {
                "site_code": site_code_by_id.get(t.site_id, ""),
                "code": t.code,
                "name": t.name,
                "shift_block_code": block_code_by_id.get(t.shift_block_id, ""),
                "start_time": t.start_time.strftime("%H:%M:%S"),
                "end_time": t.end_time.strftime("%H:%M:%S"),
                "duration_minutes": t.duration_minutes,
                "break_minutes": t.break_minutes,
                "crosses_midnight": t.crosses_midnight,
                "required_skill_code": (
                    skill_code_by_id.get(t.required_skill_id) if t.required_skill_id else None
                ),
            }
            for t in templates
            if t.site_id in site_code_by_id and t.shift_block_id in block_code_by_id
        ],
        "shift_patterns": [
            {
                "site_code": site_code_by_id.get(p.site_id, ""),
                "team_code": team_code_by_id.get(p.team_id) if p.team_id else None,
                "code": p.code,
                "name": p.name,
                "cycle_weeks": p.cycle_weeks,
                "anchor_date": p.anchor_date.isoformat(),
                "slots": [
                    {
                        "week_index": sl.week_index,
                        "weekday": sl.weekday,
                        "shift_template_code": (
                            template_code_by_id.get(sl.shift_template_id)
                            if sl.shift_template_id
                            else None
                        ),
                    }
                    for sl in slots_by_pattern.get(p.id, [])
                ],
            }
            for p in patterns
            if p.site_id in site_code_by_id
        ],
        "holidays": [
            {
                "site_code": site_code_by_id.get(h.site_id, ""),
                "date": h.date.isoformat(),
                "name": h.name,
            }
            for h in holidays
            if h.site_id in site_code_by_id
        ],
    }
    return doc


def _same(a: Any, b: Any) -> bool:
    return bool(a == b)


def _site_by_code(db: OrmSession) -> dict[str, Site]:
    return {s.code: s for s in db.scalars(select(Site)).all()}


def _team_by_key(db: OrmSession) -> dict[tuple[int, str], Team]:
    return {(t.site_id, t.code): t for t in db.scalars(select(Team)).all()}


def _role_by_code(db: OrmSession) -> dict[str, JobRole]:
    return {r.code: r for r in db.scalars(select(JobRole)).all()}


def _skill_by_code(db: OrmSession) -> dict[str, Skill]:
    return {s.code: s for s in db.scalars(select(Skill)).all()}


def _block_by_key(db: OrmSession) -> dict[tuple[int, str], ShiftBlock]:
    return {(b.site_id, b.code): b for b in db.scalars(select(ShiftBlock)).all()}


def _template_by_key(db: OrmSession) -> dict[tuple[int, str], ShiftTemplate]:
    return {(t.site_id, t.code): t for t in db.scalars(select(ShiftTemplate)).all()}


def _pattern_by_key(db: OrmSession) -> dict[tuple[int, str], ShiftPattern]:
    return {(p.site_id, p.code): p for p in db.scalars(select(ShiftPattern)).all()}


def _holiday_by_key(db: OrmSession) -> dict[tuple[int, date], Holiday]:
    return {(h.site_id, h.date): h for h in db.scalars(select(Holiday)).all()}


def _err(summary: ApplySummary, field: str, code: str, message: str) -> None:
    summary.errors.append({"field": field, "code": code, "message": message})


def _ensure_no_errors(summary: ApplySummary) -> None:
    if summary.errors:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Config validation failed.",
            errors=summary.errors,
        )


def validate_config(db: OrmSession, cfg: ConfigV1) -> ApplySummary:
    """Validate references/semantics without mutating. Returns summary with errors/warnings."""
    summary = ApplySummary()
    # unknown top-level keys are rejected by schema (extra=forbid) -> stable error.
    # settings: only allow known allowlisted keys
    for key, value in (cfg.settings or {}).items():
        if key not in CONFIG_SETTING_KEY_SET:
            summary.warnings.append(
                {
                    "field": f"settings.{key}",
                    "code": "unknown_key",
                    "message": "Unknown setting key ignored",
                }
            )
            continue
        if key not in {"org"} and key not in set(KNOWN_KEYS):
            _err(summary, f"settings.{key}", "unknown_key", "Unknown setting key")
            continue
        if key == "org":
            # validate as org settings but allow setup_completed fields
            try:
                validate_value("org", value)
            except ProblemError as e:
                for err_item in e.errors or []:
                    ei = dict(err_item)
                    ei["field"] = f"settings.org.{ei.get('field', 'value')}"
                    summary.errors.append(ei)
        else:
            try:
                validate_value(key, value)
            except ProblemError as e:
                for err_item in e.errors or []:
                    ei = dict(err_item)
                    ei["field"] = f"settings.{key}.{ei.get('field', 'value')}"
                    summary.errors.append(ei)

    # org
    if cfg.org and cfg.org.default_timezone:
        try:
            validate_timezone(cfg.org.default_timezone)
        except ProblemError:
            _err(summary, "org.default_timezone", "invalid_timezone", "Unknown IANA timezone")

    # sites
    seen_sites: set[str] = set()
    for i, s in enumerate(cfg.sites):
        if s.code in seen_sites:
            _err(summary, f"sites[{i}].code", "duplicate", "Duplicate site code in config")
        seen_sites.add(s.code)
        try:
            validate_timezone(s.timezone)
        except ProblemError:
            _err(summary, f"sites[{i}].timezone", "invalid_timezone", "Unknown IANA timezone")

    # Build reference maps (existing + config)
    existing_sites = _site_by_code(db)
    site_codes = set(existing_sites.keys()) | seen_sites
    # teams
    seen_teams: set[tuple[str, str]] = set()
    for i, tm in enumerate(cfg.teams):
        if tm.site_code not in site_codes:
            _err(summary, f"teams[{i}].site_code", "unknown_reference", "Unknown site_code")
        k = (tm.site_code, tm.code)
        if k in seen_teams:
            _err(summary, f"teams[{i}].code", "duplicate", "Duplicate team code for site in config")
        seen_teams.add(k)
    # roles/skills dupes
    for label, items in (("job_roles", cfg.job_roles), ("skills", cfg.skills)):
        seen: set[str] = set()
        for i, it in enumerate(items):
            if it.code in seen:
                _err(
                    summary, f"{label}[{i}].code", "duplicate", f"Duplicate {label} code in config"
                )
            seen.add(it.code)

    # blocks
    seen_blocks: set[tuple[str, str]] = set()
    for i, b in enumerate(cfg.shift_blocks):
        if b.site_code not in site_codes:
            _err(summary, f"shift_blocks[{i}].site_code", "unknown_reference", "Unknown site_code")
        k = (b.site_code, b.code)
        if k in seen_blocks:
            _err(
                summary,
                f"shift_blocks[{i}].code",
                "duplicate",
                "Duplicate shift block code for site in config",
            )
        seen_blocks.add(k)
        try:
            validate_shift_block_window(window_start=b.window_start, window_end=b.window_end)
        except ProblemError as e:
            for err_item in e.errors or []:
                ei = dict(err_item)
                ei["field"] = f"shift_blocks[{i}].{ei.get('field', 'window')}"
                summary.errors.append(ei)

    block_codes = {(site_code, code) for (site_code, code) in seen_blocks} | {
        (site.code, blk.code)
        for (sid, _bcode), blk in {
            (blk2.site_id, blk2.code): blk2 for blk2 in db.scalars(select(ShiftBlock)).all()
        }.items()
        for site in [
            existing_sites.get(
                next((es.code for es in existing_sites.values() if es.id == sid), "")
            )
        ]
        if site
    }
    # easier: build by joining existing
    existing_blocks = _block_by_key(db)
    for (sid, code), _blk in existing_blocks.items():
        sc = next((es.code for es in existing_sites.values() if es.id == sid), None)
        if sc:
            block_codes.add((sc, code))

    skill_codes = {sk.code for sk in db.scalars(select(Skill)).all()} | {
        sk.code for sk in cfg.skills
    }

    # templates
    seen_templates: set[tuple[str, str]] = set()
    for i, tpl in enumerate(cfg.shift_templates):
        if tpl.site_code not in site_codes:
            _err(
                summary, f"shift_templates[{i}].site_code", "unknown_reference", "Unknown site_code"
            )
        k = (tpl.site_code, tpl.code)
        if k in seen_templates:
            _err(
                summary,
                f"shift_templates[{i}].code",
                "duplicate",
                "Duplicate shift template code for site in config",
            )
        seen_templates.add(k)
        if (tpl.site_code, tpl.shift_block_code) not in block_codes:
            _err(
                summary,
                f"shift_templates[{i}].shift_block_code",
                "unknown_reference",
                "Unknown shift_block_code for site",
            )
        if tpl.required_skill_code and tpl.required_skill_code not in skill_codes:
            _err(
                summary,
                f"shift_templates[{i}].required_skill_code",
                "unknown_reference",
                "Unknown required_skill_code",
            )
        try:
            validate_shift_template(
                start_time=tpl.start_time,
                end_time=tpl.end_time,
                duration_minutes=tpl.duration_minutes,
                break_minutes=tpl.break_minutes,
                crosses_midnight=tpl.crosses_midnight,
            )
        except ProblemError as e:
            for err_item in e.errors or []:
                ei = dict(err_item)
                ei["field"] = f"shift_templates[{i}].{ei.get('field', 'value')}"
                summary.errors.append(ei)

    existing_templates = _template_by_key(db)
    template_codes: set[tuple[str, str]] = set(seen_templates)
    for (sid, code), _tpl in existing_templates.items():
        sc = next((es.code for es in existing_sites.values() if es.id == sid), None)
        if sc:
            template_codes.add((sc, code))

    existing_teams = _team_by_key(db)
    team_codes: set[tuple[str, str]] = set(seen_teams)
    for (sid, code), _team in existing_teams.items():
        sc = next((es.code for es in existing_sites.values() if es.id == sid), None)
        if sc:
            team_codes.add((sc, code))

    # patterns
    seen_patterns: set[tuple[str, str]] = set()
    for i, p in enumerate(cfg.shift_patterns):
        if p.site_code not in site_codes:
            _err(
                summary, f"shift_patterns[{i}].site_code", "unknown_reference", "Unknown site_code"
            )
        k = (p.site_code, p.code)
        if k in seen_patterns:
            _err(
                summary,
                f"shift_patterns[{i}].code",
                "duplicate",
                "Duplicate shift pattern code for site in config",
            )
        seen_patterns.add(k)
        if p.team_code and (p.site_code, p.team_code) not in team_codes:
            _err(
                summary,
                f"shift_patterns[{i}].team_code",
                "unknown_reference",
                "Unknown team_code for site",
            )
        for j, sl in enumerate(p.slots):
            if sl.week_index < 0 or sl.week_index >= p.cycle_weeks:
                _err(
                    summary,
                    f"shift_patterns[{i}].slots[{j}].week_index",
                    "out_of_range",
                    "week_index must be within cycle_weeks",
                )
            if (
                sl.shift_template_code
                and (p.site_code, sl.shift_template_code) not in template_codes
            ):
                _err(
                    summary,
                    f"shift_patterns[{i}].slots[{j}].shift_template_code",
                    "unknown_reference",
                    "Unknown shift_template_code for site",
                )

    # holidays
    seen_holidays: set[tuple[str, str]] = set()
    for i, h in enumerate(cfg.holidays):
        if h.site_code not in site_codes:
            _err(summary, f"holidays[{i}].site_code", "unknown_reference", "Unknown site_code")
        k = (h.site_code, h.date.isoformat())
        if k in seen_holidays:
            _err(
                summary,
                f"holidays[{i}].date",
                "duplicate",
                "Duplicate holiday for site+date in config",
            )
        seen_holidays.add(k)

    return summary


def _upsert_setting(
    db: OrmSession,
    *,
    key: str,
    value: dict[str, Any],
    actor_user_id: int | None,
    dry_run: bool,
    summary: ApplySummary,
) -> None:
    if key not in CONFIG_SETTING_KEY_SET:
        summary.warnings.append(
            {
                "field": f"settings.{key}",
                "code": "unknown_key",
                "message": "Unknown setting key ignored",
            }
        )
        return
    validated = validate_value(key, value)
    row = db.get(Setting, key)
    if row is None:
        summary.created += 1
        if not dry_run:
            db.add(
                Setting(
                    key=key, value=validated, updated_by=actor_user_id, updated_at=datetime.now(UTC)
                )
            )
            db.flush()
        return
    if _same(row.value, validated):
        summary.skipped += 1
        return
    summary.updated += 1
    if not dry_run:
        row.value = validated
        row.updated_by = actor_user_id
        row.updated_at = datetime.now(UTC)
        db.flush()


def apply_config(
    db: OrmSession,
    cfg: ConfigV1,
    *,
    actor_user_id: int | None,
    dry_run: bool = False,
) -> ApplySummary:
    """Validate and apply config. When dry_run, performs no writes."""
    summary = validate_config(db, cfg)
    _ensure_no_errors(summary)

    # Settings (including org). If cfg.org provided, merge into org setting value.
    settings_to_apply: dict[str, dict[str, Any]] = dict(cfg.settings or {})
    if cfg.org is not None:
        base = dict(settings_to_apply.get("org") or _org_settings_payload(db))
        base["name"] = cfg.org.name
        base["default_timezone"] = cfg.org.default_timezone
        base["brand_name"] = cfg.org.brand_name
        # Preserve setup_completed state; only explicit setup endpoints flip it.
        existing_org = _org_settings_payload(db)
        base["setup_completed"] = existing_org.get("setup_completed", False)
        base["setup_completed_at"] = existing_org.get("setup_completed_at")
        settings_to_apply["org"] = base
    elif "org" in settings_to_apply:
        # Don't let a raw settings.org payload flip setup_completed.
        base = dict(settings_to_apply.get("org") or {})
        existing_org = _org_settings_payload(db)
        base["setup_completed"] = existing_org.get("setup_completed", False)
        base["setup_completed_at"] = existing_org.get("setup_completed_at")
        settings_to_apply["org"] = base

    # Apply allowlisted settings in stable order
    for key in CONFIG_SETTING_KEYS:
        if key in settings_to_apply:
            _upsert_setting(
                db,
                key=key,
                value=settings_to_apply[key],
                actor_user_id=actor_user_id,
                dry_run=dry_run,
                summary=summary,
            )

    # Sites
    sites = _site_by_code(db)
    for site_cfg in cfg.sites:
        existing_site = sites.get(site_cfg.code)
        desired_site: dict[str, Any] = {
            "code": site_cfg.code,
            "name": site_cfg.name,
            "timezone": site_cfg.timezone,
            "address": site_cfg.address,
        }
        if existing_site is None:
            summary.created += 1
            if not dry_run:
                row_site = Site(**desired_site)
                db.add(row_site)
                db.flush()
                sites[site_cfg.code] = row_site
        else:
            changed = any(getattr(existing_site, k) != v for k, v in desired_site.items())
            if not changed:
                summary.skipped += 1
            else:
                summary.updated += 1
                if not dry_run:
                    for k, v in desired_site.items():
                        setattr(existing_site, k, v)
                    existing_site.updated_at = datetime.now(UTC)
                    db.flush()

    # Refresh site map for resolution (dry-run keeps existing map; refs validated above).
    if not dry_run:
        sites = _site_by_code(db)

    def site_id(code: str) -> int | None:
        found = sites.get(code)
        return found.id if found else None

    # Job roles
    roles = _role_by_code(db)
    for role_cfg in cfg.job_roles:
        existing_role = roles.get(role_cfg.code)
        if existing_role is None:
            summary.created += 1
            if not dry_run:
                row_role = JobRole(code=role_cfg.code, name=role_cfg.name)
                db.add(row_role)
                db.flush()
                roles[role_cfg.code] = row_role
        else:
            if existing_role.name == role_cfg.name:
                summary.skipped += 1
            else:
                summary.updated += 1
                if not dry_run:
                    existing_role.name = role_cfg.name
                    existing_role.updated_at = datetime.now(UTC)
                    db.flush()

    # Skills
    skills = _skill_by_code(db)
    for sk in cfg.skills:
        existing_skill = skills.get(sk.code)
        if existing_skill is None:
            summary.created += 1
            if not dry_run:
                row_skill = Skill(code=sk.code, name=sk.name)
                db.add(row_skill)
                db.flush()
                skills[sk.code] = row_skill
        else:
            if existing_skill.name == sk.name:
                summary.skipped += 1
            else:
                summary.updated += 1
                if not dry_run:
                    existing_skill.name = sk.name
                    existing_skill.updated_at = datetime.now(UTC)
                    db.flush()

    # Teams (site-scoped)
    teams = _team_by_key(db)
    for tm in cfg.teams:
        sid = site_id(tm.site_code)
        if sid is None:
            # site was "created" in dry-run only - can't resolve ID; treat as would-create
            if dry_run:
                summary.created += 1
                continue
            _err(
                summary, f"teams.{tm.site_code}.{tm.code}", "unknown_reference", "Unknown site_code"
            )
            continue
        existing = teams.get((sid, tm.code))
        if existing is None:
            summary.created += 1
            if not dry_run:
                row = Team(site_id=sid, code=tm.code, name=tm.name)
                db.add(row)
                db.flush()
                teams[(sid, tm.code)] = row
        else:
            if existing.name == tm.name:
                summary.skipped += 1
            else:
                summary.updated += 1
                if not dry_run:
                    existing.name = tm.name
                    existing.updated_at = datetime.now(UTC)
                    db.flush()

    # Shift blocks
    blocks = _block_by_key(db)
    for b in cfg.shift_blocks:
        sid = site_id(b.site_code)
        if sid is None:
            if dry_run:
                summary.created += 1
                continue
            _err(
                summary,
                f"shift_blocks.{b.site_code}.{b.code}",
                "unknown_reference",
                "Unknown site_code",
            )
            continue
        existing_block = blocks.get((sid, b.code))
        desired_block: dict[str, Any] = {
            "site_id": sid,
            "code": b.code,
            "name": b.name,
            "window_start": b.window_start,
            "window_end": b.window_end,
            "sort_order": b.sort_order,
        }
        if existing_block is None:
            summary.created += 1
            if not dry_run:
                row_block = ShiftBlock(**desired_block)
                db.add(row_block)
                db.flush()
                blocks[(sid, b.code)] = row_block
        else:
            changed = any(
                getattr(existing_block, k) != v for k, v in desired_block.items() if k != "site_id"
            )
            if not changed:
                summary.skipped += 1
            else:
                summary.updated += 1
                if not dry_run:
                    for k, v in desired_block.items():
                        setattr(existing_block, k, v)
                    existing_block.updated_at = datetime.now(UTC)
                    db.flush()

    if not dry_run:
        blocks = _block_by_key(db)
        skills = _skill_by_code(db)

    def block_id(sid: int, code: str) -> int | None:
        b = blocks.get((sid, code))
        return b.id if b else None

    def skill_id(code: str | None) -> int | None:
        if not code:
            return None
        found = skills.get(code)
        return found.id if found else None

    # Shift templates
    templates = _template_by_key(db)
    for tpl in cfg.shift_templates:
        sid = site_id(tpl.site_code)
        if sid is None:
            if dry_run:
                summary.created += 1
                continue
            _err(
                summary,
                f"shift_templates.{tpl.site_code}.{tpl.code}",
                "unknown_reference",
                "Unknown site_code",
            )
            continue
        bid = block_id(sid, tpl.shift_block_code)
        if bid is None:
            if dry_run:
                summary.created += 1
                continue
            _err(
                summary,
                f"shift_templates.{tpl.code}.shift_block_code",
                "unknown_reference",
                "Unknown shift_block_code",
            )
            continue
        rsid = skill_id(tpl.required_skill_code)
        if tpl.required_skill_code and rsid is None and not dry_run:
            _err(
                summary,
                f"shift_templates.{tpl.code}.required_skill_code",
                "unknown_reference",
                "Unknown skill",
            )
            continue
        existing_tpl = templates.get((sid, tpl.code))
        desired_tpl: dict[str, Any] = {
            "site_id": sid,
            "shift_block_id": bid,
            "code": tpl.code,
            "name": tpl.name,
            "start_time": tpl.start_time,
            "end_time": tpl.end_time,
            "duration_minutes": tpl.duration_minutes,
            "break_minutes": tpl.break_minutes,
            "crosses_midnight": tpl.crosses_midnight,
            "required_skill_id": rsid,
        }
        if existing_tpl is None:
            summary.created += 1
            if not dry_run:
                row_tpl = ShiftTemplate(**desired_tpl)
                db.add(row_tpl)
                db.flush()
                templates[(sid, tpl.code)] = row_tpl
        else:
            changed = any(
                getattr(existing_tpl, k) != v for k, v in desired_tpl.items() if k != "site_id"
            )
            if not changed:
                summary.skipped += 1
            else:
                summary.updated += 1
                if not dry_run:
                    for k, v in desired_tpl.items():
                        setattr(existing_tpl, k, v)
                    existing_tpl.updated_at = datetime.now(UTC)
                    db.flush()

    if not dry_run:
        templates = _template_by_key(db)
        teams = _team_by_key(db)

    def template_id(sid: int, code: str) -> int | None:
        found = templates.get((sid, code))
        return found.id if found else None

    def team_id_for(sid: int, code: str | None) -> int | None:
        if not code:
            return None
        found = teams.get((sid, code))
        return found.id if found else None

    # Patterns + slots
    patterns = _pattern_by_key(db)
    for p in cfg.shift_patterns:
        sid = site_id(p.site_code)
        if sid is None:
            if dry_run:
                summary.created += 1
                continue
            _err(
                summary,
                f"shift_patterns.{p.code}.site_code",
                "unknown_reference",
                "Unknown site_code",
            )
            continue
        tid = team_id_for(sid, p.team_code)
        if p.team_code and tid is None and not dry_run:
            _err(summary, f"shift_patterns.{p.code}.team_code", "unknown_reference", "Unknown team")
            continue
        # resolve slot template ids
        slot_rows: list[tuple[int, int, int | None]] = []
        slot_ref_ok = True
        for sl in p.slots:
            stid = template_id(sid, sl.shift_template_code) if sl.shift_template_code else None
            if sl.shift_template_code and stid is None and not dry_run:
                _err(
                    summary,
                    f"shift_patterns.{p.code}.slots",
                    "unknown_reference",
                    f"Unknown shift_template_code {sl.shift_template_code}",
                )
                slot_ref_ok = False
                break
            slot_rows.append((sl.week_index, sl.weekday, stid))
        if not slot_ref_ok:
            continue
        slot_rows_sorted = sorted(slot_rows)
        existing_pat = patterns.get((sid, p.code))
        if existing_pat is None:
            summary.created += 1
            if not dry_run:
                row_pat = ShiftPattern(
                    site_id=sid,
                    team_id=tid,
                    code=p.code,
                    name=p.name,
                    cycle_weeks=p.cycle_weeks,
                    anchor_date=p.anchor_date,
                )
                db.add(row_pat)
                db.flush()
                for wi, wd, stid in slot_rows_sorted:
                    db.add(
                        ShiftPatternSlot(
                            pattern_id=row_pat.id, week_index=wi, weekday=wd, shift_template_id=stid
                        )
                    )
                db.flush()
                patterns[(sid, p.code)] = row_pat
        else:
            # compare
            existing_slots = sorted(
                (sl.week_index, sl.weekday, sl.shift_template_id)
                for sl in db.scalars(
                    select(ShiftPatternSlot).where(ShiftPatternSlot.pattern_id == existing_pat.id)
                ).all()
            )
            desired_changed = (
                existing_pat.name != p.name
                or existing_pat.cycle_weeks != p.cycle_weeks
                or existing_pat.anchor_date != p.anchor_date
                or existing_pat.team_id != tid
                or existing_slots != slot_rows_sorted
            )
            if not desired_changed:
                summary.skipped += 1
            else:
                summary.updated += 1
                if not dry_run:
                    existing_pat.name = p.name
                    existing_pat.cycle_weeks = p.cycle_weeks
                    existing_pat.anchor_date = p.anchor_date
                    existing_pat.team_id = tid
                    existing_pat.updated_at = datetime.now(UTC)
                    # replace slots
                    db.query(ShiftPatternSlot).filter(
                        ShiftPatternSlot.pattern_id == existing_pat.id
                    ).delete()
                    db.flush()
                    for wi, wd, stid in slot_rows_sorted:
                        db.add(
                            ShiftPatternSlot(
                                pattern_id=existing_pat.id,
                                week_index=wi,
                                weekday=wd,
                                shift_template_id=stid,
                            )
                        )
                    db.flush()

    # Holidays
    holidays = _holiday_by_key(db)
    for h in cfg.holidays:
        sid = site_id(h.site_code)
        if sid is None:
            if dry_run:
                summary.created += 1
                continue
            _err(
                summary,
                f"holidays.{h.site_code}.{h.date}",
                "unknown_reference",
                "Unknown site_code",
            )
            continue
        existing_hol = holidays.get((sid, h.date))
        if existing_hol is None:
            summary.created += 1
            if not dry_run:
                row_hol = Holiday(site_id=sid, date=h.date, name=h.name)
                db.add(row_hol)
                db.flush()
                holidays[(sid, h.date)] = row_hol
        else:
            if existing_hol.name == h.name:
                summary.skipped += 1
            else:
                summary.updated += 1
                if not dry_run:
                    existing_hol.name = h.name
                    existing_hol.updated_at = datetime.now(UTC)
                    db.flush()

    _ensure_no_errors(summary)
    return summary


def load_preset(code: str) -> dict[str, Any]:
    path = PRESETS_DIR / f"{code}.json"
    if not path.is_file():
        raise ProblemError(status=404, code="not_found", detail="Preset not found.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        raise ProblemError(
            status=500, code="internal_error", detail=f"Invalid preset file: {code}"
        ) from e
    if not isinstance(data, dict):
        raise ProblemError(status=500, code="internal_error", detail=f"Invalid preset file: {code}")
    return data


PRESET_META: dict[str, dict[str, str]] = {
    "office-mon-fri": {
        "name": "Office Mon–Fri",
        "description": "Single-site weekday day-shift pattern (Mon-Fri 09:00-17:00).",
    },
    "24x7-shift-ops": {
        "name": "24/7 Shift Ops",
        "description": "24/7 operation with AM/PM/Night blocks and a 3-week rotating pattern.",
    },
    "retail-7day": {
        "name": "Retail 7-day",
        "description": "7-day retail coverage with day and evening shifts.",
    },
}


def list_presets() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for code, meta in PRESET_META.items():
        path = PRESETS_DIR / f"{code}.json"
        if not path.is_file():
            continue
        items.append({"code": code, **meta, "version": CONFIG_VERSION})
    return items


def is_org_configured(db: OrmSession) -> tuple[bool, bool, bool]:
    """Return (configured, setup_completed, has_sites)."""
    org = _org_settings_payload(db)
    setup_completed = bool(org.get("setup_completed", False))
    has_sites = (
        db.scalar(select(func.count()).select_from(Site)) is not None
        and int(db.scalar(select(func.count()).select_from(Site)) or 0) > 0
    )
    configured = setup_completed or has_sites
    return configured, setup_completed, has_sites


def set_setup_completed(
    db: OrmSession, *, actor_user_id: int | None, completed: bool = True
) -> dict[str, Any]:
    """Set org.setup_completed flag (idempotent). Returns the stored org value."""
    current = _org_settings_payload(db)
    desired = dict(current)
    desired["setup_completed"] = completed
    desired["setup_completed_at"] = datetime.now(UTC).isoformat() if completed else None
    # validate via schema
    validated = validate_value("org", desired)
    row = db.get(Setting, "org")
    if row is None:
        db.add(
            Setting(
                key="org", value=validated, updated_by=actor_user_id, updated_at=datetime.now(UTC)
            )
        )
        db.flush()
        return validated
    if _same(row.value, validated):
        return validated
    row.value = validated
    row.updated_by = actor_user_id
    row.updated_at = datetime.now(UTC)
    db.flush()
    return validated
