# SPDX-License-Identifier: Apache-2.0
"""Idempotent demo/sample workforce data seeder (Slice 6 / AC-7).

Usage (from the ``backend`` directory or inside the API container):
    python -m libreschedule.sample_data [--preset office-mon-fri]
        [--employees 12] [--weeks 4] [--start-date YYYY-MM-DD]
        [--dry-run] [--skip-preset]

The seeder applies an org preset (diffing/idempotent), then ensures sample
skills, employees, skills, pattern assignments, availability rules, time-off
requests, and demand history. Natural keys make reruns safe: immutable
entities are looked up first and skipped when present; demand history uses
the service upsert. Everything runs in one transaction; ``--dry-run`` rolls
it back. No secrets are read, written, or printed.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.db import get_engine
from libreschedule.errors import ProblemError
from libreschedule.models import (
    AvailabilityRule,
    Employee,
    EmployeeSkill,
    EmploymentStatus,
    JobRole,
    PartialDay,
    PatternAssignment,
    RuleKind,
    ShiftBlock,
    ShiftPattern,
    ShiftPatternSlot,
    ShiftTemplate,
    Site,
    Skill,
    Team,
    TimeOffDay,
    TimeOffRequest,
    TimeOffStatus,
    TimeOffType,
    User,
)
from libreschedule.services.availability import (
    find_overlapping_rule,
    validate_rule_kind,
    validate_weekday,
    validate_window,
)
from libreschedule.services.demand import DemandGrain, upsert_rows
from libreschedule.services.setup import (
    ConfigV1,
    apply_config,
    load_preset,
    parse_config_document,
)
from libreschedule.services.time_off import approve_request, iter_days
from libreschedule.services.workforce import (
    ensure_employee_refs,
    find_overlapping_assignment,
    validate_employee_hours,
    validate_employment_status,
    validate_pattern_assignment,
)

DEFAULT_PRESET = "office-mon-fri"
PRESET_CHOICES: tuple[str, ...] = ("office-mon-fri", "24x7-shift-ops", "retail-7day")

SAMPLE_EMPLOYEE_PREFIX = "SAMPLE-"
SAMPLE_SKILLS: tuple[tuple[str, str], ...] = (
    ("FIRST_AID", "First Aid"),
    ("FORKLIFT", "Forklift"),
    ("CUSTOMER_SERVICE", "Customer Service"),
)
SAMPLE_TIME_OFF_TYPES: tuple[tuple[str, str], ...] = (
    ("VACATION", "Vacation"),
    ("SICK", "Sick leave"),
)

FIRST_NAMES: tuple[str, ...] = (
    "Avery",
    "Blake",
    "Cameron",
    "Dakota",
    "Emerson",
    "Finley",
    "Gray",
    "Harper",
    "Indigo",
    "Jordan",
    "Kai",
    "Logan",
    "Marlow",
    "Nova",
    "Oakley",
    "Parker",
)
LAST_NAMES: tuple[str, ...] = (
    "Adams",
    "Baker",
    "Carter",
    "Diaz",
    "Ellis",
    "Foster",
    "Griffin",
    "Hayes",
    "Irwin",
    "Jensen",
    "Keller",
    "Lopez",
    "Morgan",
    "Nolan",
    "Ortiz",
    "Patel",
)

FALLBACK_WEEKLY_HOURS = 40.0
MAX_HOURS_PER_WEEK = 168.0
MAX_HOURS_ABOVE_CONTRACTED = 8.0


@dataclass(frozen=True)
class SampleEmployeeSpec:
    """Deterministic spec for one sample employee."""

    employee_number: str
    first_name: str
    last_name: str
    email: str
    contracted_hours_per_week: float
    max_hours_per_week: float
    seniority_date: date


@dataclass(frozen=True)
class AvailabilityPlanItem:
    weekday: int
    kind: str
    start_time: time | None
    end_time: time | None


@dataclass(frozen=True)
class TimeOffPlanItem:
    employee_offset: int
    type_code: str
    start_offset_days: int
    end_offset_days: int
    status: TimeOffStatus
    reason: str


# ---------------------------------------------------------------------------
# Pure helpers (unit-testable without a database)
# ---------------------------------------------------------------------------


def default_week_start(value: date | None = None) -> date:
    """Return the Monday (ISO week start) of ``value`` or of today (UTC)."""
    day = value or datetime.now(UTC).date()
    return day - timedelta(days=day.isoweekday() - 1)


def compute_weekly_hours(slot_durations_minutes: list[int], cycle_weeks: int) -> float:
    """Average weekly hours from pattern slot durations; 40.0 when unknown."""
    if not slot_durations_minutes or cycle_weeks <= 0:
        return FALLBACK_WEEKLY_HOURS
    total = sum(int(m) for m in slot_durations_minutes)
    if total <= 0:
        return FALLBACK_WEEKLY_HOURS
    return round(total / cycle_weeks / 60.0, 2)


def sample_employee_specs(
    count: int, *, base_hours: float, start_date: date
) -> list[SampleEmployeeSpec]:
    """Build ``count`` deterministic employee specs anchored at ``start_date``."""
    if count < 0:
        raise ValueError("count must be >= 0")
    contracted = round(float(base_hours), 2)
    if contracted <= 0:
        raise ValueError("base_hours must be > 0")
    max_hours = min(MAX_HOURS_PER_WEEK, round(contracted + MAX_HOURS_ABOVE_CONTRACTED, 2))
    specs: list[SampleEmployeeSpec] = []
    for idx in range(1, count + 1):
        zero = idx - 1
        first = FIRST_NAMES[zero % len(FIRST_NAMES)]
        last_idx = (
            zero * 7 + 3 + zero // len(LAST_NAMES)
        ) % len(LAST_NAMES)
        last = LAST_NAMES[last_idx]
        specs.append(
            SampleEmployeeSpec(
                employee_number=f"{SAMPLE_EMPLOYEE_PREFIX}{idx:04d}",
                first_name=first,
                last_name=last,
                email=f"sample.employee{idx}@example.com",
                contracted_hours_per_week=contracted,
                max_hours_per_week=max_hours,
                seniority_date=start_date - timedelta(days=180 + (zero * 53) % 1500),
            )
        )
    return specs


def availability_plan(index: int) -> list[AvailabilityPlanItem]:
    """Deterministic weekly availability rules for sample employee ``index`` (0-based).

    Days never collide for the same kind, so plans never self-overlap.
    """
    unavailable_weekday = (index % 5) + 1
    items = [
        AvailabilityPlanItem(
            weekday=unavailable_weekday,
            kind=RuleKind.UNAVAILABLE.value,
            start_time=None,
            end_time=None,
        ),
        AvailabilityPlanItem(
            weekday=6,
            kind=RuleKind.AVAILABLE.value,
            start_time=time(9, 0),
            end_time=time(13, 0),
        ),
    ]
    if index % 2 == 0:
        items.append(
            AvailabilityPlanItem(
                weekday=7,
                kind=RuleKind.AVAILABLE.value,
                start_time=time(10, 0),
                end_time=time(14, 0),
            )
        )
    return items


def time_off_plan() -> list[TimeOffPlanItem]:
    """Six deterministic sample time-off requests spanning every status."""
    return [
        TimeOffPlanItem(0, "VACATION", 14, 16, TimeOffStatus.SUBMITTED, "Family trip"),
        TimeOffPlanItem(1, "VACATION", 21, 25, TimeOffStatus.APPROVED, "Annual leave"),
        TimeOffPlanItem(2, "SICK", 3, 3, TimeOffStatus.APPROVED, "Medical appointment"),
        TimeOffPlanItem(3, "SICK", 10, 10, TimeOffStatus.DECLINED, "Personal errand"),
        TimeOffPlanItem(4, "VACATION", 28, 30, TimeOffStatus.CANCELLED, "Plans changed"),
        TimeOffPlanItem(5, "VACATION", 35, 35, TimeOffStatus.SUBMITTED, "Long weekend"),
    ]


def week_starts_before(week_start: date, weeks: int) -> list[date]:
    """Return ``weeks`` Monday dates immediately before ``week_start``, oldest first."""
    if weeks <= 0:
        return []
    return [week_start - timedelta(weeks=w) for w in range(weeks, 0, -1)]


def demand_headcount(*, weekday: int, block_index: int = 0, week_index: int = 0) -> int:
    """Deterministic required headcount in [1, 6] for a grain and day."""
    if not 1 <= weekday <= 7:
        raise ValueError("weekday must be 1..7")
    headcount = 2 + ((weekday * 3 + block_index * 2 + week_index) % 5)
    if weekday >= 6:
        headcount = max(1, headcount - 1)
    return headcount


# ---------------------------------------------------------------------------
# Resolution helpers (existing config / fallbacks)
# ---------------------------------------------------------------------------


def _resolve_site(db: OrmSession, cfg: ConfigV1) -> Site:
    preferred = cfg.sites[0].code if cfg.sites else None
    if preferred:
        site = db.scalar(select(Site).where(Site.code == preferred))
        if site is not None:
            return site
    site = db.scalar(select(Site).order_by(Site.id).limit(1))
    if site is None:
        raise ProblemError(
            status=409,
            code="org_not_configured",
            detail=(
                "No site found. Run without --skip-preset (or apply a preset) "
                "before seeding sample data."
            ),
        )
    return site


def _resolve_team(db: OrmSession, site: Site, cfg: ConfigV1) -> Team | None:
    preferred = next((t.code for t in cfg.teams if t.site_code == site.code), None)
    if preferred:
        team = db.scalar(select(Team).where(Team.site_id == site.id, Team.code == preferred))
        if team is not None:
            return team
    return db.scalar(select(Team).where(Team.site_id == site.id).order_by(Team.id).limit(1))


def _resolve_job_role(db: OrmSession, cfg: ConfigV1) -> JobRole:
    preferred = cfg.job_roles[0].code if cfg.job_roles else None
    if preferred:
        role = db.scalar(select(JobRole).where(JobRole.code == preferred))
        if role is not None:
            return role
    role = db.scalar(select(JobRole).order_by(JobRole.id).limit(1))
    if role is None:
        raise ProblemError(
            status=409,
            code="org_not_configured",
            detail=(
                "No job role found. Run without --skip-preset (or apply a preset) "
                "before seeding sample data."
            ),
        )
    return role


def _resolve_pattern(db: OrmSession, site: Site, cfg: ConfigV1) -> ShiftPattern | None:
    preferred = next((p.code for p in cfg.shift_patterns if p.site_code == site.code), None)
    if preferred:
        pattern = db.scalar(
            select(ShiftPattern).where(
                ShiftPattern.site_id == site.id, ShiftPattern.code == preferred
            )
        )
        if pattern is not None:
            return pattern
    return db.scalar(
        select(ShiftPattern)
        .where(ShiftPattern.site_id == site.id)
        .order_by(ShiftPattern.id)
        .limit(1)
    )


def _pattern_blocks(db: OrmSession, pattern: ShiftPattern) -> list[ShiftBlock]:
    return list(
        db.scalars(
            select(ShiftBlock)
            .join(ShiftTemplate, ShiftTemplate.shift_block_id == ShiftBlock.id)
            .join(ShiftPatternSlot, ShiftPatternSlot.shift_template_id == ShiftTemplate.id)
            .where(ShiftPatternSlot.pattern_id == pattern.id)
            .distinct()
            .order_by(ShiftBlock.sort_order, ShiftBlock.id)
        ).all()
    )


def _pattern_slot_durations(db: OrmSession, pattern: ShiftPattern) -> list[int]:
    rows = db.scalars(
        select(ShiftTemplate.duration_minutes)
        .join(ShiftPatternSlot, ShiftPatternSlot.shift_template_id == ShiftTemplate.id)
        .where(ShiftPatternSlot.pattern_id == pattern.id)
    ).all()
    return [int(r) for r in rows]


# ---------------------------------------------------------------------------
# Seeder
# ---------------------------------------------------------------------------


def seed_sample_data(
    db: OrmSession,
    *,
    preset: str = DEFAULT_PRESET,
    employee_count: int = 12,
    weeks: int = 4,
    start_date: date | None = None,
    dry_run: bool = False,
    skip_preset: bool = False,
) -> dict[str, Any]:
    """Seed demo data into ``db`` in one transaction (flushes; caller commits).

    When ``dry_run`` is true all writes are rolled back before returning.
    Raises ``ProblemError``/SQLAlchemy errors after rolling back on failure.
    """
    if employee_count < 0:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="employee_count must be >= 0",
            errors=[{"field": "employees", "code": "out_of_range"}],
        )
    if weeks < 0:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="weeks must be >= 0",
            errors=[{"field": "weeks", "code": "out_of_range"}],
        )

    anchor = default_week_start(start_date)

    try:
        cfg = parse_config_document(load_preset(preset))

        preset_counts: dict[str, int] | None = None
        if not skip_preset:
            applied = apply_config(db, cfg, actor_user_id=None, dry_run=False)
            preset_counts = {
                "created": applied.created,
                "updated": applied.updated,
                "skipped": applied.skipped,
            }
            db.flush()

        site = _resolve_site(db, cfg)
        team = _resolve_team(db, site, cfg)
        role = _resolve_job_role(db, cfg)
        pattern = _resolve_pattern(db, site, cfg)
        team_id = team.id if team is not None else None

        # --- Skills (not part of presets) ---
        skills_created = 0
        sample_skills: list[Skill] = []
        for code, name in SAMPLE_SKILLS:
            skill = db.scalar(select(Skill).where(Skill.code == code))
            if skill is None:
                skill = Skill(code=code, name=name)
                db.add(skill)
                db.flush()
                skills_created += 1
            sample_skills.append(skill)

        # --- Employees ---
        base_hours = FALLBACK_WEEKLY_HOURS
        cycle_weeks = 1
        if pattern is not None:
            cycle_weeks = pattern.cycle_weeks
            base_hours = compute_weekly_hours(_pattern_slot_durations(db, pattern), cycle_weeks)

        specs = sample_employee_specs(
            employee_count, base_hours=base_hours, start_date=anchor
        )
        ensure_employee_refs(db=db, site_id=site.id, team_id=team_id, job_role_id=role.id)
        status = validate_employment_status(EmploymentStatus.ACTIVE.value)

        employees_created = 0
        employees_skipped = 0
        employees: list[Employee] = []
        for spec in specs:
            existing = db.scalar(
                select(Employee).where(Employee.employee_number == spec.employee_number)
            )
            if existing is not None:
                employees_skipped += 1
                employees.append(existing)
                continue
            existing_email = db.scalar(select(Employee).where(Employee.email == spec.email))
            if existing_email is not None:
                # Do not hijack an unrelated employee that happens to use our email.
                employees_skipped += 1
                continue
            validate_employee_hours(
                contracted=spec.contracted_hours_per_week,
                maximum=spec.max_hours_per_week,
            )
            employee = Employee(
                employee_number=spec.employee_number,
                first_name=spec.first_name,
                last_name=spec.last_name,
                email=spec.email,
                site_id=site.id,
                team_id=team_id,
                job_role_id=role.id,
                employment_status=status,
                contracted_hours_per_week=spec.contracted_hours_per_week,
                max_hours_per_week=spec.max_hours_per_week,
                seniority_date=spec.seniority_date,
            )
            db.add(employee)
            db.flush()
            employees_created += 1
            employees.append(employee)

        # --- Employee skills (two per sample employee) ---
        employee_skills_created = 0
        employee_skills_skipped = 0
        if sample_skills:
            primary = sample_skills[0]
            secondary = sample_skills[1] if len(sample_skills) > 1 else sample_skills[0]
            wanted: list[tuple[Skill, int]] = [
                (primary, 2),
                (secondary, 3),
            ]
            for idx, employee in enumerate(employees):
                for skill, level in wanted:
                    exists = db.scalar(
                        select(EmployeeSkill).where(
                            EmployeeSkill.employee_id == employee.id,
                            EmployeeSkill.skill_id == skill.id,
                        )
                    )
                    if exists is not None:
                        employee_skills_skipped += 1
                        continue
                    db.add(
                        EmployeeSkill(
                            employee_id=employee.id,
                            skill_id=skill.id,
                            level=level if idx % 2 == 0 else max(1, level - 1),
                        )
                    )
                    employee_skills_created += 1
                db.flush()

        # --- Pattern assignments (first ~75% of employees) ---
        assignments_created = 0
        assignments_skipped = 0
        if pattern is not None and employees:
            assign_count = max(1, (len(employees) * 3 + 3) // 4)
            for employee in employees[:assign_count]:
                overlap = find_overlapping_assignment(
                    db=db,
                    employee_id=employee.id,
                    effective_from=anchor,
                    effective_to=None,
                )
                if overlap is not None:
                    assignments_skipped += 1
                    continue
                validate_pattern_assignment(
                    db=db,
                    employee=employee,
                    pattern_id=pattern.id,
                    effective_from=anchor,
                    effective_to=None,
                )
                db.add(
                    PatternAssignment(
                        employee_id=employee.id,
                        pattern_id=pattern.id,
                        effective_from=anchor,
                        effective_to=None,
                        created_by=None,
                    )
                )
                db.flush()
                assignments_created += 1

        # --- Weekly availability rules ---
        availability_rules_created = 0
        availability_rules_skipped = 0
        for idx, employee in enumerate(employees):
            for rule_item in availability_plan(idx):
                kind = validate_rule_kind(rule_item.kind)
                weekday = validate_weekday(rule_item.weekday)
                validate_window(start_time=rule_item.start_time, end_time=rule_item.end_time)
                overlap_rule = find_overlapping_rule(
                    db=db,
                    employee_id=employee.id,
                    weekday=weekday,
                    kind=kind,
                    start_time=rule_item.start_time,
                    end_time=rule_item.end_time,
                )
                if overlap_rule is not None:
                    availability_rules_skipped += 1
                    continue
                db.add(
                    AvailabilityRule(
                        employee_id=employee.id,
                        weekday=weekday,
                        kind=kind,
                        start_time=rule_item.start_time,
                        end_time=rule_item.end_time,
                    )
                )
                availability_rules_created += 1
            db.flush()

        # --- Time-off types + requests ---
        time_off_types_created = 0
        type_by_code: dict[str, TimeOffType] = {}
        for code, name in SAMPLE_TIME_OFF_TYPES:
            time_off_type = db.scalar(select(TimeOffType).where(TimeOffType.code == code))
            if time_off_type is None:
                time_off_type = TimeOffType(code=code, name=name, counts_as_absence=True)
                db.add(time_off_type)
                db.flush()
                time_off_types_created += 1
            type_by_code[code] = time_off_type

        actor_id: int | None = db.scalar(
            select(User.id)
            .where(User.role_code == "admin", User.active.is_(True))
            .order_by(User.id)
            .limit(1)
        )

        time_off_created = 0
        time_off_skipped = 0
        if employees:
            now = datetime.now(UTC)
            for item in time_off_plan():
                employee = employees[item.employee_offset % len(employees)]
                time_off_type = type_by_code[item.type_code]
                req_start = anchor + timedelta(days=item.start_offset_days)
                req_end = anchor + timedelta(days=item.end_offset_days)
                existing_req = db.scalar(
                    select(TimeOffRequest).where(
                        TimeOffRequest.employee_id == employee.id,
                        TimeOffRequest.type_id == time_off_type.id,
                        TimeOffRequest.start_date == req_start,
                        TimeOffRequest.end_date == req_end,
                    )
                )
                if existing_req is not None:
                    time_off_skipped += 1
                    continue
                request = TimeOffRequest(
                    employee_id=employee.id,
                    type_id=time_off_type.id,
                    start_date=req_start,
                    end_date=req_end,
                    partial_day=PartialDay.FULL,
                    reason=item.reason,
                    status=TimeOffStatus.SUBMITTED,
                    submitted_at=now,
                )
                if item.status == TimeOffStatus.APPROVED and actor_id is not None:
                    db.add(request)
                    db.flush()
                    approve_request(
                        db,
                        req=request,
                        actor_user_id=actor_id,
                        decision_note=None,
                    )
                elif item.status == TimeOffStatus.APPROVED:
                    # No user exists yet (fresh DB): mirror approve_request's
                    # day claims without an attributable decider.
                    request.status = TimeOffStatus.APPROVED
                    request.decided_at = now
                    db.add(request)
                    db.flush()
                    for day in iter_days(req_start, req_end):
                        db.add(
                            TimeOffDay(
                                request_id=request.id,
                                employee_id=employee.id,
                                date=day,
                                status=TimeOffStatus.APPROVED,
                            )
                        )
                    db.flush()
                elif item.status == TimeOffStatus.SUBMITTED:
                    db.add(request)
                    db.flush()
                else:
                    request.status = item.status
                    request.decided_at = now
                    db.add(request)
                    db.flush()
                time_off_created += 1

        # --- Demand history (previous N weeks before current week) ---
        demand_blocks: list[ShiftBlock] = []
        if pattern is not None:
            demand_blocks = _pattern_blocks(db, pattern)
        if not demand_blocks:
            demand_blocks = list(
                db.scalars(
                    select(ShiftBlock)
                    .where(ShiftBlock.site_id == site.id)
                    .order_by(ShiftBlock.sort_order, ShiftBlock.id)
                ).all()
            )

        demand_rows_created = 0
        demand_rows_updated = 0
        demand_rows_skipped = 0
        if team is not None and demand_blocks and weeks > 0:
            grains: list[DemandGrain] = []
            for week_idx, week_start in enumerate(week_starts_before(anchor, weeks)):
                for day_offset in range(7):
                    demand_date = week_start + timedelta(days=day_offset)
                    weekday = demand_date.isoweekday()
                    for block_idx, block in enumerate(demand_blocks):
                        grains.append(
                            DemandGrain(
                                team_id=team.id,
                                job_role_id=role.id,
                                shift_block_id=block.id,
                                date=demand_date,
                                required_headcount=demand_headcount(
                                    weekday=weekday,
                                    block_index=block_idx,
                                    week_index=week_idx,
                                ),
                            )
                        )
            result = upsert_rows(
                db,
                grains=grains,
                source="manual",
                updated_by=None,
                expected_site_id=site.id,
            )
            demand_rows_created = int(result.get("created", 0))
            demand_rows_updated = int(result.get("updated", 0))
            demand_rows_skipped = int(result.get("skipped", 0))
            db.flush()

        summary: dict[str, Any] = {
            "preset": preset,
            "preset_applied": preset_counts is not None,
            "preset_config": preset_counts,
            "site": site.code,
            "team": team.code if team is not None else None,
            "job_role": role.code,
            "pattern": pattern.code if pattern is not None else None,
            "start_date": anchor.isoformat(),
            "employees_created": employees_created,
            "employees_skipped": employees_skipped,
            "employees_total": len(employees),
            "skills_created": skills_created,
            "employee_skills_created": employee_skills_created,
            "employee_skills_skipped": employee_skills_skipped,
            "assignments_created": assignments_created,
            "assignments_skipped": assignments_skipped,
            "availability_rules_created": availability_rules_created,
            "availability_rules_skipped": availability_rules_skipped,
            "time_off_types_created": time_off_types_created,
            "time_off_created": time_off_created,
            "time_off_skipped": time_off_skipped,
            "demand_rows_created": demand_rows_created,
            "demand_rows_updated": demand_rows_updated,
            "demand_rows_skipped": demand_rows_skipped,
            "dry_run": bool(dry_run),
        }
    except Exception:
        db.rollback()
        raise

    if dry_run:
        db.rollback()
    return summary


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected YYYY-MM-DD") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m libreschedule.sample_data",
        description="Idempotently seed demo workforce data into the configured database.",
    )
    parser.add_argument(
        "--preset",
        choices=PRESET_CHOICES,
        default=DEFAULT_PRESET,
        help=f"Org preset to apply/resolve (default: {DEFAULT_PRESET})",
    )
    parser.add_argument(
        "--employees",
        type=int,
        default=12,
        help="Number of sample employees to ensure (default: 12)",
    )
    parser.add_argument(
        "--weeks",
        type=int,
        default=4,
        help="Weeks of demand history before the current week (default: 4)",
    )
    parser.add_argument(
        "--start-date",
        type=_iso_date,
        default=None,
        help="Anchor date (snapped to its Monday; default: Monday of current UTC week)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run all writes then roll back; print the would-be summary",
    )
    parser.add_argument(
        "--skip-preset",
        action="store_true",
        help=(
            "Do not apply the preset config; resolve existing site/team/role/pattern "
            "by code (falling back to first existing) before seeding"
        ),
    )
    return parser


def _short_error(exc: Exception) -> str:
    text = str(exc).strip().splitlines()
    first = text[0] if text else ""
    return first[:240]


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        engine = get_engine()
        with OrmSession(engine) as db:
            try:
                summary = seed_sample_data(
                    db,
                    preset=args.preset,
                    employee_count=args.employees,
                    weeks=args.weeks,
                    start_date=args.start_date,
                    dry_run=bool(args.dry_run),
                    skip_preset=bool(args.skip_preset),
                )
                if args.dry_run:
                    db.rollback()
                else:
                    db.commit()
            except ProblemError as exc:
                db.rollback()
                print(
                    json.dumps(
                        {
                            "ok": False,
                            "error": exc.detail,
                            "code": exc.code,
                            "errors": exc.errors or [],
                        },
                        ensure_ascii=False,
                    ),
                    file=sys.stderr,
                )
                return 2
            except Exception as exc:
                db.rollback()
                print(
                    json.dumps(
                        {
                            "ok": False,
                            "error": (
                                f"seed failed ({type(exc).__name__}): {_short_error(exc)}. "
                                "Check DATABASE_URL and that migrations are applied."
                            ),
                        },
                        ensure_ascii=False,
                    ),
                    file=sys.stderr,
                )
                return 2
    except Exception as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": (
                        f"database unavailable ({type(exc).__name__}): {_short_error(exc)}. "
                        "Check DATABASE_URL and that PostgreSQL is reachable."
                    ),
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2

    print(json.dumps({"ok": True, **summary}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
