# SPDX-License-Identifier: Apache-2.0
"""CP-SAT team-week solver core (B17).

Deterministic per-team, per-ISO-week solve into a draft schedule. Hard
constraints are never violated; unmet demand becomes open-shift assignments
(`employee_id=null`). The pure solver is DB-free; `solve_team_week` loads
inputs, persists assignments/stats, and is callable from the B04 job handler.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast

from ortools.sat.python import cp_model
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.core.jobs import JobCancelled, JobContext, enqueue_job, register_handler
from libreschedule.errors import ProblemError
from libreschedule.models.availability import AvailabilityOverride, AvailabilityRule, RuleKind
from libreschedule.models.demand import DemandHistory
from libreschedule.models.forecast import Forecast, ForecastOverride
from libreschedule.models.job import Job
from libreschedule.models.org import (
    ShiftPattern,
    ShiftPatternSlot,
    ShiftTemplate,
    Team,
)
from libreschedule.models.schedule import (
    Schedule,
    ScheduleAssignment,
    ScheduleStatus,
    SolverRun,
)
from libreschedule.models.setting import Setting
from libreschedule.models.time_off import PartialDay, TimeOffDay, TimeOffRequest, TimeOffStatus
from libreschedule.models.workforce import (
    Employee,
    EmployeeSkill,
    EmploymentStatus,
    PatternAssignment,
)
from libreschedule.services.schedule import get_schedule_or_404, week_end
from libreschedule.services.settings import default_for, validate_value

logger = logging.getLogger("libreschedule.solver")

SOLVER_VERSION = "b17-cpsat-v1"
KIND_SOLVER_RUN = "solver.run"
KIND_SOLVER_RUN_SITE_WEEK = "solver.run_site_week"

DEFAULT_MAX_CONSECUTIVE_DAYS = 6
DEFAULT_TIME_LIMIT_S = 30
MAX_TIME_LIMIT_S = 60
DEFAULT_FAIRNESS_WEIGHTS: dict[str, float] = {
    "weekends": 1.0,
    "evenings_nights": 1.0,
    "total_hours": 1.0,
    "overtime": 1.0,
}
# Lexicographic priority (Q5): weekends, evening/night, total hours, overtime.
FAIRNESS_PRIORITY = ("weekends", "evenings_nights", "total_hours", "overtime")
W_SHORTFALL = 10_000_000
W_HOURS_DEV = 10_000
W_FAIRNESS = 100
W_STABILITY = 1


def utcnow() -> datetime:
    return datetime.now(UTC)


def _stable_seed(*, site_id: int, team_id: int, week_start: date) -> int:
    raw = f"{SOLVER_VERSION}|{site_id}|{team_id}|{week_start.isoformat()}"
    digest = hashlib.sha256(raw.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") & 0x7FFF_FFFF_FFFF_FFFF


def _paid_minutes(t: ShiftTemplate) -> int:
    return max(0, int(t.duration_minutes) - int(t.break_minutes or 0))


def _is_evening_or_night(t: ShiftTemplate) -> bool:
    start = t.start_time.hour * 60 + t.start_time.minute
    end = t.end_time.hour * 60 + t.end_time.minute
    if bool(t.crosses_midnight):
        return True
    if start >= 16 * 60:
        return True
    return end <= 6 * 60


def _overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


def _tmpl_window(t: ShiftTemplate) -> tuple[int, int]:
    start = t.start_time.hour * 60 + t.start_time.minute
    # use duration to get end robustly (handles cross-midnight)
    end = start + int(t.duration_minutes)
    return start, end


@dataclass(frozen=True)
class EmpInput:
    id: int
    team_id: int | None
    site_id: int
    job_role_id: int
    contracted_hours_per_week: float | None
    max_hours_per_week: float | None
    skill_ids: frozenset[int]
    active: bool


@dataclass(frozen=True)
class TmplInput:
    id: int
    site_id: int
    shift_block_id: int
    required_skill_id: int | None
    paid_minutes: int
    is_evening_night: bool
    start_min: int
    end_min: int


@dataclass(frozen=True)
class DemandInput:
    date: date
    shift_block_id: int
    job_role_id: int
    required_headcount: int


@dataclass(frozen=True)
class LockedAssignment:
    employee_id: int | None
    shift_template_id: int
    date: date
    source: str


@dataclass(frozen=True)
class AvailabilityWindow:
    kind: RuleKind
    start_min: int | None
    end_min: int | None


@dataclass
class SolveResult:
    assignments: list[dict[str, Any]]
    stats: dict[str, Any]
    objective_value: float | None
    fallback: bool
    infeasible: bool


def _window_covers(
    window_start: int | None, window_end: int | None, shift_start: int, shift_end: int
) -> bool:
    # Whole-day window (None,None) covers any shift. For a timed window, shift must be fully inside.
    if window_start is None or window_end is None:
        return True
    return window_start <= shift_start and shift_end <= window_end


def _window_overlaps(
    window_start: int | None, window_end: int | None, shift_start: int, shift_end: int
) -> bool:
    if window_start is None or window_end is None:
        return True
    return _overlaps(window_start, window_end, shift_start, shift_end)


def is_available(
    *,
    weekday_rules: list[AvailabilityWindow],
    date_overrides: list[AvailabilityWindow],
    shift_start: int,
    shift_end: int,
) -> bool:
    # B08: overrides win; no rule => available.
    if date_overrides:
        for ov in date_overrides:
            if ov.kind == RuleKind.UNAVAILABLE and _window_overlaps(
                ov.start_min, ov.end_min, shift_start, shift_end
            ):
                return False
        avail_ovs = [ov for ov in date_overrides if ov.kind == RuleKind.AVAILABLE]
        if avail_ovs:
            return any(
                _window_covers(ov.start_min, ov.end_min, shift_start, shift_end) for ov in avail_ovs
            )
        return True

    if not weekday_rules:
        return True
    for r in weekday_rules:
        if r.kind == RuleKind.UNAVAILABLE and _window_overlaps(
            r.start_min, r.end_min, shift_start, shift_end
        ):
            return False
    avail_rules = [r for r in weekday_rules if r.kind == RuleKind.AVAILABLE]
    if avail_rules:
        return any(
            _window_covers(r.start_min, r.end_min, shift_start, shift_end) for r in avail_rules
        )
    return True


def time_off_blocks(*, partial_day: PartialDay, shift_start: int, shift_end: int) -> bool:
    if partial_day == PartialDay.FULL:
        return True
    if partial_day == PartialDay.AM:
        return _overlaps(0, 12 * 60, shift_start, shift_end)
    if partial_day == PartialDay.PM:
        return _overlaps(12 * 60, 24 * 60, shift_start, shift_end)
    return True


def effective_pattern_template_id(
    *,
    assignments: list[PatternAssignment],
    slots_by_pattern: dict[int, list[ShiftPatternSlot]],
    patterns: dict[int, ShiftPattern],
    day: date,
) -> int | None | str:
    # Returns template_id (int), None for explicit off-slot, or "no_pattern".
    matches: list[PatternAssignment] = []
    for pa in assignments:
        if pa.effective_from <= day and (pa.effective_to is None or pa.effective_to >= day):
            matches.append(pa)
    if not matches:
        return "no_pattern"
    matches.sort(key=lambda x: (x.effective_from, x.id))
    pa = matches[-1]
    pattern = patterns.get(pa.pattern_id)
    if pattern is None:
        return "no_pattern"
    anchor = pattern.anchor_date
    delta_days = (day - anchor).days
    cycle_days = int(pattern.cycle_weeks) * 7
    if cycle_days <= 0:
        return "no_pattern"
    offset = delta_days % cycle_days
    week_index = offset // 7
    weekday = day.isoweekday()  # 1..7
    for slot in slots_by_pattern.get(pa.pattern_id, []):
        if int(slot.week_index) == int(week_index) and int(slot.weekday) == int(weekday):
            return slot.shift_template_id  # may be None => off
    # No slot defined for day => off (pattern fixes the day)
    return None


def _pick_open_template(templates: list[TmplInput], block_id: int) -> int | None:
    cands = [t for t in templates if t.shift_block_id == block_id]
    if not cands:
        return None
    cands.sort(key=lambda t: t.id)
    return cands[0].id


def solve_team_week_core(
    *,
    site_id: int,
    team_id: int,
    week_start: date,
    employees: list[EmpInput],
    templates: list[TmplInput],
    demand: list[DemandInput],
    availability_rules: dict[
        int, dict[int, list[AvailabilityWindow]]
    ],  # emp_id -> weekday -> windows
    availability_overrides: dict[
        int, dict[date, list[AvailabilityWindow]]
    ],  # emp_id -> date -> windows
    approved_time_off: dict[int, dict[date, PartialDay]],  # emp_id -> date -> partial_day
    pattern_by_emp: dict[
        int, dict[date, int | None | str]
    ],  # emp_id -> date -> template_id/None/"no_pattern"
    locked: list[LockedAssignment],
    prior_assignments: set[tuple[int, int, date]],  # (employee_id, template_id, date)
    max_consecutive_days: int,
    fairness_weights: dict[str, float],
    hours_deviation_enabled: bool,
    time_limit_s: int,
    seed: int,
    relax_pattern: bool = False,
) -> SolveResult:
    days = [week_start + timedelta(days=i) for i in range(7)]
    day_index = {d: i for i, d in enumerate(days)}
    templates_by_id = {t.id: t for t in templates}
    templates_by_block: dict[int, list[TmplInput]] = {}
    for t in templates:
        templates_by_block.setdefault(t.shift_block_id, []).append(t)
    for b in templates_by_block:
        templates_by_block[b].sort(key=lambda x: x.id)

    # Normalize locked rows to scope days only.
    locked_in_scope = [la for la in locked if la.date in day_index]
    locked_by_emp_day: dict[tuple[int, date], int] = {}
    locked_open: list[LockedAssignment] = []
    for la in locked_in_scope:
        if la.employee_id is None:
            locked_open.append(la)
        else:
            locked_by_emp_day[(la.employee_id, la.date)] = la.shift_template_id

    model: Any = cp_model.CpModel()
    # Decision vars only for eligible pairs.
    x: dict[tuple[int, int, date], cp_model.IntVar] = {}
    eligible_templates_by_emp: dict[int, list[TmplInput]] = {}

    for e in employees:
        etemps: list[TmplInput] = []
        for t in templates:
            # skill hard constraint
            if t.required_skill_id is not None and t.required_skill_id not in e.skill_ids:
                continue
            etemps.append(t)
        eligible_templates_by_emp[e.id] = etemps
        for d in days:
            # Locked assignment fixes the day.
            locked_tid = locked_by_emp_day.get((e.id, d))
            for t in etemps:
                allowed = True
                # availability
                rules = availability_rules.get(e.id, {}).get(d.isoweekday(), [])
                ovs = availability_overrides.get(e.id, {}).get(d, [])
                if not is_available(
                    weekday_rules=rules,
                    date_overrides=ovs,
                    shift_start=t.start_min,
                    shift_end=t.end_min,
                ):
                    allowed = False
                # time off
                to = approved_time_off.get(e.id, {}).get(d)
                if to is not None and time_off_blocks(
                    partial_day=to, shift_start=t.start_min, shift_end=t.end_min
                ):
                    allowed = False
                # fixed pattern
                if not relax_pattern:
                    patt = pattern_by_emp.get(e.id, {}).get(d, "no_pattern")
                    if patt != "no_pattern" and (patt is None or int(patt) != t.id):
                        allowed = False
                # locked row: must keep it
                if locked_tid is not None:
                    allowed = t.id == locked_tid
                if not allowed:
                    continue
                x[(e.id, t.id, d)] = model.NewBoolVar(
                    f"x_e{e.id}_t{t.id}_d{day_index[d]}"
                )

            # Locked row fixed even if not otherwise eligible (contract: fixed input).
            if locked_tid is not None and (e.id, locked_tid, d) not in x:
                locked_tmpl = templates_by_id.get(locked_tid)
                if locked_tmpl is not None:
                    var = model.NewBoolVar(f"x_lock_e{e.id}_t{locked_tid}_d{day_index[d]}")
                    x[(e.id, locked_tid, d)] = var
                    model.Add(var == 1)
            # If locked to some template, forbid others.
            if locked_tid is not None:
                for t in etemps:
                    v = x.get((e.id, t.id, d))
                    if v is not None and t.id != locked_tid:
                        model.Add(v == 0)

    # One shift per day
    for e in employees:
        for d in days:
            vars_day = [
                x[(e.id, t.id, d)] for t in eligible_templates_by_emp[e.id] if (e.id, t.id, d) in x
            ]
            # also include locked non-eligible template var if any
            locked_tid = locked_by_emp_day.get((e.id, d))
            if locked_tid is not None and (e.id, locked_tid, d) in x:
                vlock = x[(e.id, locked_tid, d)]
                if vlock not in vars_day:
                    vars_day.append(vlock)
            if vars_day:
                model.Add(sum(vars_day) <= 1)
            elif locked_tid is not None:
                # locked_tid existed but we didn't create var? shouldn't happen
                pass

    # Max hours per week
    for e in employees:
        max_h = e.max_hours_per_week
        if max_h is None:
            # missing max handled at load time; skip here
            continue
        max_minutes = int(round(float(max_h) * 60))
        terms = []
        for d in days:
            for t in templates:
                v = x.get((e.id, t.id, d))
                if v is not None:
                    terms.append(v * t.paid_minutes)
        if terms:
            model.Add(sum(terms) <= max_minutes)

    # Max consecutive days
    for e in employees:
        # build worked_d[d] var
        worked = []
        for d in days:
            terms = [x[(e.id, t.id, d)] for t in templates if (e.id, t.id, d) in x]
            w = model.NewBoolVar(f"work_e{e.id}_d{day_index[d]}")
            if terms:
                model.AddMaxEquality(w, terms)
            else:
                model.Add(w == 0)
            worked.append(w)
        # no window of (max_consecutive_days + 1) all ones
        k = max(0, int(max_consecutive_days))
        if k < 7:
            window = k + 1
            for i in range(0, 7 - window + 1):
                model.Add(sum(worked[i : i + window]) <= k)

    # Demand coverage with open-shift slacks
    open_vars: dict[tuple[date, int, int], cp_model.IntVar] = {}
    demand_terms_total: list[cp_model.IntVar] = []
    demand_total = 0
    for dem in demand:
        if dem.date not in day_index:
            continue
        demand_total += max(0, int(dem.required_headcount))
        eligible_es = [e for e in employees if e.job_role_id == dem.job_role_id]
        block_tmpls = templates_by_block.get(dem.shift_block_id, [])
        cover_terms = []
        for e in eligible_es:
            for t in block_tmpls:
                v = x.get((e.id, t.id, dem.date))
                if v is not None:
                    cover_terms.append(v)
        open_v = model.NewIntVar(
            0,
            max(0, int(dem.required_headcount)),
            f"open_d{day_index[dem.date]}_b{dem.shift_block_id}_r{dem.job_role_id}",
        )
        open_vars[(dem.date, dem.shift_block_id, dem.job_role_id)] = open_v
        demand_terms_total.append(open_v)
        if cover_terms:
            model.Add(sum(cover_terms) + open_v >= int(dem.required_headcount))
        else:
            model.Add(open_v >= int(dem.required_headcount))

    # Soft objective components
    # 1) shortfall
    shortfall_expr = (
        sum(demand_terms_total) if demand_terms_total else model.NewIntVar(0, 0, "shortfall_zero")
    )

    # 2) hours deviation from contracted (weekly). Skip where contracted missing.
    hours_dev_terms = []
    if hours_deviation_enabled:
        for e in employees:
            contracted = e.contracted_hours_per_week
            if contracted is None:
                continue
            contracted_min = int(round(float(contracted) * 60))
            worked_minutes_terms = []
            for d in days:
                for t in templates:
                    v = x.get((e.id, t.id, d))
                    if v is not None:
                        worked_minutes_terms.append(v * t.paid_minutes)
            actual = model.NewIntVar(0, 7 * 24 * 60, f"actual_min_e{e.id}")
            model.Add(actual == (sum(worked_minutes_terms) if worked_minutes_terms else 0))
            dev = model.NewIntVar(0, 7 * 24 * 60, f"dev_min_e{e.id}")
            # dev >= actual - contracted, dev >= contracted - actual
            model.Add(dev >= actual - contracted_min)
            model.Add(dev >= contracted_min - actual)
            hours_dev_terms.append(dev)
    hours_dev_expr = sum(hours_dev_terms) if hours_dev_terms else 0

    # 3) fairness (Q5 order: weekends, evening/night, total hours, overtime)
    # We minimize weighted spread (max-min) per metric in priority order.
    fairness_expr_terms: list[Any] = []

    def _spread(metric_name: str, values: list[Any], scale: int) -> Any:
        if not values:
            return 0
        mx = model.NewIntVar(0, 7 * 24 * 60, f"fair_{metric_name}_max")
        mn = model.NewIntVar(0, 7 * 24 * 60, f"fair_{metric_name}_min")
        model.AddMaxEquality(mx, values)
        model.AddMinEquality(mn, values)
        spread = model.NewIntVar(0, 7 * 24 * 60, f"fair_{metric_name}_spread")
        model.Add(spread == mx - mn)
        priority_mult = len(FAIRNESS_PRIORITY) - FAIRNESS_PRIORITY.index(metric_name)
        w = int(round(float(fairness_weights.get(metric_name, 1.0)) * scale * priority_mult))
        if w <= 0:
            return 0
        return spread * w

    if employees:
        weekend_vals: list[cp_model.IntVar] = []
        evening_vals: list[cp_model.IntVar] = []
        total_vals: list[cp_model.IntVar] = []
        overtime_vals: list[cp_model.IntVar] = []
        for e in employees:
            worked_minutes_terms = []
            weekend_terms = []
            evening_terms = []
            for d in days:
                is_weekend = d.isoweekday() >= 6
                for t in templates:
                    v = x.get((e.id, t.id, d))
                    if v is None:
                        continue
                    worked_minutes_terms.append(v * t.paid_minutes)
                    if is_weekend:
                        weekend_terms.append(v)
                    if t.is_evening_night:
                        evening_terms.append(v)
            total = model.NewIntVar(0, 7 * 24 * 60, f"total_min_e{e.id}")
            model.Add(total == (sum(worked_minutes_terms) if worked_minutes_terms else 0))
            total_vals.append(total)
            we = model.NewIntVar(0, 7, f"weekend_e{e.id}")
            model.Add(we == (sum(weekend_terms) if weekend_terms else 0))
            weekend_vals.append(we)
            ev = model.NewIntVar(0, 7, f"evening_e{e.id}")
            model.Add(ev == (sum(evening_terms) if evening_terms else 0))
            evening_vals.append(ev)
            contracted = e.contracted_hours_per_week
            contracted_min_val: int | None = (
                int(round(float(contracted) * 60)) if contracted is not None else None
            )
            ot = model.NewIntVar(0, 7 * 24 * 60, f"ot_e{e.id}")
            if contracted_min_val is not None:
                cm = contracted_min_val
                is_ot = model.NewBoolVar(f"isot_e{e.id}")
                model.Add(total - cm > 0).OnlyEnforceIf(is_ot)
                model.Add(total - cm <= 0).OnlyEnforceIf(is_ot.Not())
                model.Add(ot == total - cm).OnlyEnforceIf(is_ot)
                model.Add(ot == 0).OnlyEnforceIf(is_ot.Not())
            else:
                model.Add(ot == 0)
            overtime_vals.append(ot)

        fairness_expr_terms.append(_spread("weekends", weekend_vals, W_FAIRNESS))
        fairness_expr_terms.append(_spread("evenings_nights", evening_vals, W_FAIRNESS))
        fairness_expr_terms.append(_spread("total_hours", total_vals, W_FAIRNESS))
        fairness_expr_terms.append(_spread("overtime", overtime_vals, W_FAIRNESS))

    fairness_expr = sum((t for t in fairness_expr_terms if not isinstance(t, int)), 0)

    # 4) stability: penalize changes vs prior published week
    stability_penalty_terms = []
    for e in employees:
        for d in days:
            for t in templates:
                v = x.get((e.id, t.id, d))
                if v is None:
                    continue
                if (e.id, t.id, d) in prior_assignments:
                    # reward keeping it (penalize not keeping by adding (1-v))
                    stability_penalty_terms.append(1 - v)
                else:
                    # penalty for assigning something not in prior
                    stability_penalty_terms.append(v)
    # This is a simple change-distance; lower is better.
    stability_expr = sum(stability_penalty_terms) if stability_penalty_terms else 0

    # Total objective (lexicographic via tiered weights)
    obj_parts: list[Any] = [shortfall_expr * W_SHORTFALL]
    if not isinstance(hours_dev_expr, int) or hours_dev_expr != 0:
        obj_parts.append(hours_dev_expr * W_HOURS_DEV)
    if not isinstance(fairness_expr, int) or fairness_expr != 0:
        obj_parts.append(fairness_expr)
    if not isinstance(stability_expr, int) or stability_expr != 0:
        obj_parts.append(stability_expr * W_STABILITY)
    model.Minimize(sum(obj_parts))

    solver: Any = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(max(1, min(MAX_TIME_LIMIT_S, time_limit_s)))
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = int(seed) & 0x7FFFFFFF
    # determinism helpers
    solver.parameters.log_search_progress = False

    status = solver.Solve(model)
    status_name = solver.StatusName(status)
    feasible = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)

    result_assignments: list[dict[str, Any]] = []
    assigned_count = 0
    open_shift_count = 0

    # Preserve locked rows as-is in output (they are fixed)
    locked_keys: set[tuple[int | None, int, date]] = set()
    for la in locked_in_scope:
        result_assignments.append(
            {
                "employee_id": la.employee_id,
                "shift_template_id": la.shift_template_id,
                "date": la.date,
                "source": la.source or "manual",
                "locked": True,
            }
        )
        locked_keys.add((la.employee_id, la.shift_template_id, la.date))
        if la.employee_id is None:
            open_shift_count += 1
        else:
            assigned_count += 1

    if feasible:
        # Extract chosen assignments
        for e in employees:
            for d in days:
                chosen_tid: int | None = None
                # check locked first
                locked_tid = locked_by_emp_day.get((e.id, d))
                if locked_tid is not None:
                    continue  # already added
                for t in templates:
                    v = x.get((e.id, t.id, d))
                    if v is not None and solver.Value(v) == 1:
                        chosen_tid = t.id
                        break
                if chosen_tid is not None:
                    result_assignments.append(
                        {
                            "employee_id": e.id,
                            "shift_template_id": chosen_tid,
                            "date": d,
                            "source": "solver",
                            "locked": False,
                        }
                    )
                    assigned_count += 1

        # Open shifts from unmet demand
        for dem in demand:
            if dem.date not in day_index:
                continue
            key = (dem.date, dem.shift_block_id, dem.job_role_id)
            ov = open_vars.get(key)
            n_open = (
                int(solver.Value(ov)) if ov is not None else max(0, int(dem.required_headcount))
            )
            # Emit open shifts as (employee_id null) rows using representative template.
            tmpl_id = _pick_open_template(templates, dem.shift_block_id)
            if tmpl_id is None:
                # no template exists for block; cannot materialize open shift row safely
                # record in stats but skip row (no hard-constraint violation)
                continue
            # Avoid duplicating locked open rows for same (date, template, null)
            for _ in range(n_open):
                # count how many locked open already for this template/date
                pass
            # emit n_open open assignments; but avoid duplicates of locked open rows
            existing_locked_open = sum(
                1 for la in locked_open if la.date == dem.date and la.shift_template_id == tmpl_id
            )
            to_emit = max(0, n_open - existing_locked_open)
            for _ in range(to_emit):
                result_assignments.append(
                    {
                        "employee_id": None,
                        "shift_template_id": tmpl_id,
                        "date": dem.date,
                        "source": "solver_open",
                        "locked": False,
                    }
                )
                open_shift_count += 1
    else:
        # no feasible solution found
        return SolveResult(
            assignments=[],
            stats={
                "status": status_name,
                "feasible": False,
                "fallback": False,
            },
            objective_value=None,
            fallback=False,
            infeasible=True,
        )

    # Deterministic sort
    result_assignments.sort(
        key=lambda r: (
            r["date"].isoformat(),
            int(r["shift_template_id"]),
            -1 if r["employee_id"] is None else int(r["employee_id"]),
            str(r["source"]),
        )
    )

    # Compute stats
    shortfall_total = (
        int(sum(int(solver.Value(v)) for v in demand_terms_total)) if demand_terms_total else 0
    )
    # stability pct
    stability_pct = None
    if prior_assignments:
        kept = 0
        total_prior = len(prior_assignments)
        assigned_keys: set[tuple[int, int, date]] = {
            (int(r["employee_id"]), int(r["shift_template_id"]), r["date"])
            for r in result_assignments
            if r.get("employee_id") is not None
        }
        for pk in prior_assignments:
            if pk in assigned_keys:
                kept += 1
        stability_pct = round((kept / total_prior) * 100.0, 2) if total_prior else 100.0

    # fairness spread metrics (simple post-hoc)
    by_emp_hours: dict[int, int] = {e.id: 0 for e in employees}
    by_emp_weekends: dict[int, int] = {e.id: 0 for e in employees}
    by_emp_evening: dict[int, int] = {e.id: 0 for e in employees}
    by_emp_ot: dict[int, int] = {e.id: 0 for e in employees}
    tmpl_by_id: dict[int, TmplInput] = {t.id: t for t in templates}
    for r in result_assignments:
        if r.get("employee_id") is None:
            continue
        eid = int(r["employee_id"])
        tmpl_obj = tmpl_by_id.get(int(r["shift_template_id"]))
        if tmpl_obj is None or eid not in by_emp_hours:
            continue
        by_emp_hours[eid] += tmpl_obj.paid_minutes
        if r["date"].isoweekday() >= 6:
            by_emp_weekends[eid] += 1
        if tmpl_obj.is_evening_night:
            by_emp_evening[eid] += 1
    for e in employees:
        contracted = e.contracted_hours_per_week
        if contracted is None:
            by_emp_ot[e.id] = 0
        else:
            by_emp_ot[e.id] = max(0, by_emp_hours.get(e.id, 0) - int(round(float(contracted) * 60)))

    def _spread_vals(vals: list[int]) -> int:
        return (max(vals) - min(vals)) if vals else 0

    fairness_spread = {
        "weekends": _spread_vals(list(by_emp_weekends.values())),
        "evenings_nights": _spread_vals(list(by_emp_evening.values())),
        "total_hours_minutes": _spread_vals(list(by_emp_hours.values())),
        "overtime_minutes": _spread_vals(list(by_emp_ot.values())),
    }

    stats = {
        "solver_version": SOLVER_VERSION,
        "status": status_name,
        "feasible": True,
        "fallback": False,
        "shortfall_total": shortfall_total,
        "assigned_count": assigned_count,
        "open_shift_count": open_shift_count,
        "demand_total": demand_total,
        "stability_pct": stability_pct,
        "fairness_spread": fairness_spread,
        "wall_time_s": round(float(solver.WallTime()), 4),
        "objective_value": float(solver.ObjectiveValue())
        if solver.ObjectiveValue() is not None
        else None,
        "num_branches": int(solver.NumBranches()),
        "num_conflicts": int(solver.NumConflicts()),
    }
    return SolveResult(
        assignments=result_assignments,
        stats=stats,
        objective_value=float(solver.ObjectiveValue()),
        fallback=False,
        infeasible=False,
    )


def pattern_fallback(
    *,
    site_id: int,
    team_id: int,
    week_start: date,
    employees: list[EmpInput],
    templates: list[TmplInput],
    demand: list[DemandInput],
    availability_rules: dict[int, dict[int, list[AvailabilityWindow]]],
    availability_overrides: dict[int, dict[date, list[AvailabilityWindow]]],
    approved_time_off: dict[int, dict[date, PartialDay]],
    pattern_by_emp: dict[int, dict[date, int | None | str]],
    locked: list[LockedAssignment],
    prior_assignments: set[tuple[int, int, date]],
    max_consecutive_days: int,
    reason: str,
) -> SolveResult:
    # Hard-constraint-safe pattern assignments; unmet demand becomes open shifts.
    days = [week_start + timedelta(days=i) for i in range(7)]
    day_index = {d: i for i, d in enumerate(days)}
    templates_by_id = {t.id: t for t in templates}
    locked_in_scope = [la for la in locked if la.date in day_index]
    locked_by_emp_day: dict[tuple[int, date], int] = {}
    locked_open: list[LockedAssignment] = []
    for la in locked_in_scope:
        if la.employee_id is None:
            locked_open.append(la)
        else:
            locked_by_emp_day[(la.employee_id, la.date)] = la.shift_template_id

    result: list[dict[str, Any]] = []
    assigned_count = 0
    open_shift_count = 0
    for la in locked_in_scope:
        result.append(
            {
                "employee_id": la.employee_id,
                "shift_template_id": la.shift_template_id,
                "date": la.date,
                "source": la.source or "manual",
                "locked": True,
            }
        )
        if la.employee_id is None:
            open_shift_count += 1
        else:
            assigned_count += 1

    minutes_by_emp: dict[int, int] = {e.id: 0 for e in employees}
    worked_days: dict[int, list[bool]] = {e.id: [False] * 7 for e in employees}
    for la in locked_in_scope:
        if la.employee_id is None:
            continue
        t = templates_by_id.get(la.shift_template_id)
        if t and la.employee_id in minutes_by_emp:
            minutes_by_emp[la.employee_id] += t.paid_minutes
            idx = day_index.get(la.date)
            if idx is not None:
                worked_days[la.employee_id][idx] = True

    def consec_ok(eid: int, day_idx: int) -> bool:
        seq = worked_days[eid][:]
        seq[day_idx] = True
        k = max(0, int(max_consecutive_days))
        if k >= 7:
            return True
        window = k + 1
        return all(sum(1 for v in seq[i:i + window] if v) <= k for i in range(0, 7 - window + 1))

    for e in employees:
        for d in days:
            idx = day_index[d]
            if (e.id, d) in locked_by_emp_day:
                continue
            patt = pattern_by_emp.get(e.id, {}).get(d, "no_pattern")
            if patt == "no_pattern" or patt is None:
                continue
            tid = int(patt)
            t = templates_by_id.get(tid)
            if t is None:
                continue
            if t.required_skill_id is not None and t.required_skill_id not in e.skill_ids:
                continue
            rules = availability_rules.get(e.id, {}).get(d.isoweekday(), [])
            ovs = availability_overrides.get(e.id, {}).get(d, [])
            if not is_available(
                weekday_rules=rules,
                date_overrides=ovs,
                shift_start=t.start_min,
                shift_end=t.end_min,
            ):
                continue
            to = approved_time_off.get(e.id, {}).get(d)
            if to is not None and time_off_blocks(
                partial_day=to, shift_start=t.start_min, shift_end=t.end_min
            ):
                continue
            if e.max_hours_per_week is not None:
                max_minutes = int(round(float(e.max_hours_per_week) * 60))
                if minutes_by_emp.get(e.id, 0) + t.paid_minutes > max_minutes:
                    continue
            if not consec_ok(e.id, idx):
                continue
            result.append(
                {
                    "employee_id": e.id,
                    "shift_template_id": tid,
                    "date": d,
                    "source": "pattern_fallback",
                    "locked": False,
                }
            )
            minutes_by_emp[e.id] = minutes_by_emp.get(e.id, 0) + t.paid_minutes
            worked_days[e.id][idx] = True
            assigned_count += 1

    demand_total = 0
    shortfall_total = 0
    for dem in demand:
        if dem.date not in day_index:
            continue
        demand_total += max(0, int(dem.required_headcount))
        covered = 0
        for r in result:
            if r["employee_id"] is None or r["date"] != dem.date:
                continue
            emp = next((e for e in employees if e.id == r["employee_id"]), None)
            tmpl = templates_by_id.get(int(r["shift_template_id"]))
            if emp is None or tmpl is None:
                continue
            if emp.job_role_id == dem.job_role_id and tmpl.shift_block_id == dem.shift_block_id:
                covered += 1
        uncovered = max(0, int(dem.required_headcount) - covered)
        shortfall_total += uncovered
        tmpl_id = _pick_open_template(templates, dem.shift_block_id)
        if tmpl_id is None:
            continue
        existing_locked_open = sum(
            1 for la in locked_open if la.date == dem.date and la.shift_template_id == tmpl_id
        )
        to_emit = max(0, uncovered - existing_locked_open)
        for _ in range(to_emit):
            result.append(
                {
                    "employee_id": None,
                    "shift_template_id": tmpl_id,
                    "date": dem.date,
                    "source": "solver_open",
                    "locked": False,
                }
            )
            open_shift_count += 1

    result.sort(
        key=lambda r: (
            r["date"].isoformat(),
            int(r["shift_template_id"]),
            -1 if r["employee_id"] is None else int(r["employee_id"]),
            str(r["source"]),
        )
    )
    stats = {
        "solver_version": SOLVER_VERSION,
        "status": "fallback",
        "feasible": False,
        "fallback": True,
        "fallback_reason": reason,
        "shortfall_total": shortfall_total,
        "assigned_count": assigned_count,
        "open_shift_count": open_shift_count,
        "demand_total": demand_total,
        "stability_pct": None,
        "fairness_spread": None,
    }
    return SolveResult(
        assignments=result, stats=stats, objective_value=None, fallback=True, infeasible=True
    )


def _get_setting(db: OrmSession, key: str) -> dict[str, Any]:
    row = db.get(Setting, key)
    if row is None or not isinstance(row.value, dict):
        return default_for(key)
    try:
        return validate_value(key, row.value)
    except Exception:
        return default_for(key)


def _resolve_max_consecutive_days(db: OrmSession, params: dict[str, Any]) -> int:
    if "max_consecutive_days" in params and params["max_consecutive_days"] is not None:
        return max(1, min(7, int(params["max_consecutive_days"])))
    sched = _get_setting(db, "schedule.constraints")
    val = sched.get("max_consecutive_days", DEFAULT_MAX_CONSECUTIVE_DAYS)
    try:
        return max(1, min(7, int(val)))
    except Exception:
        return DEFAULT_MAX_CONSECUTIVE_DAYS


def _resolve_time_limit(params: dict[str, Any], db: OrmSession) -> int:
    if "time_limit_s" in params and params["time_limit_s"] is not None:
        return max(1, min(MAX_TIME_LIMIT_S, int(params["time_limit_s"])))
    solver_defaults = _get_setting(db, "solver.defaults")
    val = solver_defaults.get("time_limit_s", DEFAULT_TIME_LIMIT_S)
    try:
        return max(1, min(MAX_TIME_LIMIT_S, int(val)))
    except Exception:
        return DEFAULT_TIME_LIMIT_S


def _resolve_fairness_weights(db: OrmSession, params: dict[str, Any]) -> dict[str, float]:
    # Start from defaults, overlay settings, overlay params.
    weights = dict(DEFAULT_FAIRNESS_WEIGHTS)
    sched = _get_setting(db, "schedule.constraints")
    mapping = {
        "weekends": "fairness_weight_weekends",
        "evenings_nights": "fairness_weight_evenings",
        "total_hours": "fairness_weight_hours",
        "overtime": "fairness_weight_overtime",
    }
    for k, sk in mapping.items():
        if sk in sched and sched[sk] is not None:
            with contextlib.suppress(Exception):
                weights[k] = float(sched[sk])
    p = params.get("fairness_weights")
    if isinstance(p, dict):
        for k in weights:
            if k in p and p[k] is not None:
                with contextlib.suppress(Exception):
                    weights[k] = float(p[k])
    return weights


def _resolve_demand(
    db: OrmSession,
    *,
    team_id: int,
    week_start: date,
    demand_source: str | None,
    forecast_run_id: int | None,
) -> tuple[list[DemandInput], str, dict[str, Any]]:
    ws = week_start
    we = week_end(week_start)
    source = (demand_source or "demand_history").lower()
    meta: dict[str, Any] = {"demand_source": source}
    rows: list[DemandInput] = []
    if source in ("none", "empty"):
        return [], source, meta
    if source == "forecast":
        q = select(Forecast).where(
            Forecast.team_id == team_id,
            Forecast.date >= ws,
            Forecast.date <= we,
        )
        if forecast_run_id is not None:
            q = q.where(Forecast.run_id == int(forecast_run_id))
        else:
            # latest run per (team,block,role,date)? Use latest run_id overall for team/week.
            latest_run_id = db.scalar(
                select(func.max(Forecast.run_id)).where(
                    Forecast.team_id == team_id, Forecast.date >= ws, Forecast.date <= we
                )
            )
            if latest_run_id is not None:
                q = q.where(Forecast.run_id == int(latest_run_id))
            else:
                meta["missing_demand"] = True
                return [], source, meta
        forecasts = list(db.scalars(q).all())
        # apply overrides
        overrides = list(
            db.scalars(
                select(ForecastOverride).where(
                    ForecastOverride.team_id == team_id,
                    ForecastOverride.date >= ws,
                    ForecastOverride.date <= we,
                )
            ).all()
        )
        ov_map = {
            (o.job_role_id, o.shift_block_id, o.date): o.required_headcount for o in overrides
        }
        for f in forecasts:
            req = ov_map.get((f.job_role_id, f.shift_block_id, f.date), int(f.required_headcount))
            rows.append(
                DemandInput(
                    date=f.date,
                    shift_block_id=f.shift_block_id,
                    job_role_id=f.job_role_id,
                    required_headcount=max(0, int(req)),
                )
            )
        meta["forecast_run_id"] = int(forecast_run_id) if forecast_run_id is not None else None
        meta["forecast_rows"] = len(forecasts)
        if not rows:
            meta["missing_demand"] = True
        return rows, source, meta
    # default: demand_history
    hist = list(
        db.scalars(
            select(DemandHistory).where(
                DemandHistory.team_id == team_id,
                DemandHistory.date >= ws,
                DemandHistory.date <= we,
            )
        ).all()
    )
    for h in hist:
        rows.append(
            DemandInput(
                date=h.date,
                shift_block_id=h.shift_block_id,
                job_role_id=h.job_role_id,
                required_headcount=max(0, int(h.required_headcount)),
            )
        )
    meta["demand_history_rows"] = len(hist)
    if not rows:
        meta["missing_demand"] = True
    return rows, "demand_history", meta


def _load_solver_inputs(
    db: OrmSession,
    *,
    schedule: Schedule,
    team_id: int,
    params: dict[str, Any],
) -> dict[str, Any]:
    ws = schedule.week_start
    we = week_end(ws)
    team = db.get(Team, team_id)
    if team is None or team.archived_at is not None:
        raise ProblemError(status=404, code="not_found", detail="Team not found.")
    if int(team.site_id) != int(schedule.site_id):
        raise ProblemError(
            status=422,
            code="invalid_solver_input",
            detail="Team does not belong to schedule site.",
            errors=[{"field": "team_id", "code": "wrong_site"}],
        )

    employees_db = list(
        db.scalars(
            select(Employee)
            .where(
                Employee.team_id == team_id,
                Employee.site_id == schedule.site_id,
                Employee.archived_at.is_(None),
                Employee.employment_status == EmploymentStatus.ACTIVE,
            )
            .order_by(Employee.id.asc())
        ).all()
    )
    # skills
    emp_ids = [e.id for e in employees_db]
    skills_by_emp: dict[int, set[int]] = {eid: set() for eid in emp_ids}
    if emp_ids:
        skill_rows = list(
            db.scalars(select(EmployeeSkill).where(EmployeeSkill.employee_id.in_(emp_ids))).all()
        )
        for sr in skill_rows:
            skills_by_emp.setdefault(sr.employee_id, set()).add(sr.skill_id)

    # max_hours_per_week: use explicit max; fallback to contracted cap when missing (contract).
    def _effective_max_hours(e: Employee) -> float | None:
        if e.max_hours_per_week is not None:
            return float(e.max_hours_per_week)
        if e.contracted_hours_per_week is not None:
            return float(e.contracted_hours_per_week)
        return None

    employees = [
        EmpInput(
            id=e.id,
            team_id=e.team_id,
            site_id=e.site_id,
            job_role_id=e.job_role_id,
            contracted_hours_per_week=float(e.contracted_hours_per_week)
            if e.contracted_hours_per_week is not None
            else None,
            max_hours_per_week=_effective_max_hours(e),
            skill_ids=frozenset(skills_by_emp.get(e.id, set())),
            active=True,
        )
        for e in employees_db
    ]

    templates_db = list(
        db.scalars(
            select(ShiftTemplate)
            .where(
                ShiftTemplate.site_id == schedule.site_id,
                ShiftTemplate.archived_at.is_(None),
            )
            .order_by(ShiftTemplate.id.asc())
        ).all()
    )
    templates = [
        TmplInput(
            id=t.id,
            site_id=t.site_id,
            shift_block_id=t.shift_block_id,
            required_skill_id=t.required_skill_id,
            paid_minutes=_paid_minutes(t),
            is_evening_night=_is_evening_or_night(t),
            start_min=_tmpl_window(t)[0],
            end_min=_tmpl_window(t)[1],
        )
        for t in templates_db
    ]

    # availability
    rules_by_emp: dict[int, dict[int, list[AvailabilityWindow]]] = {}
    if emp_ids:
        rule_rows = list(
            db.scalars(
                select(AvailabilityRule).where(AvailabilityRule.employee_id.in_(emp_ids))
            ).all()
        )
        for r in rule_rows:
            start = (
                (r.start_time.hour * 60 + r.start_time.minute) if r.start_time is not None else None
            )
            end = (r.end_time.hour * 60 + r.end_time.minute) if r.end_time is not None else None
            rules_by_emp.setdefault(r.employee_id, {}).setdefault(int(r.weekday), []).append(
                AvailabilityWindow(kind=r.kind, start_min=start, end_min=end)
            )
    overrides_by_emp: dict[int, dict[date, list[AvailabilityWindow]]] = {}
    if emp_ids:
        ov_rows = list(
            db.scalars(
                select(AvailabilityOverride).where(
                    AvailabilityOverride.employee_id.in_(emp_ids),
                    AvailabilityOverride.date >= ws,
                    AvailabilityOverride.date <= we,
                )
            ).all()
        )
        for o in ov_rows:
            start = (
                (o.start_time.hour * 60 + o.start_time.minute) if o.start_time is not None else None
            )
            end = (o.end_time.hour * 60 + o.end_time.minute) if o.end_time is not None else None
            overrides_by_emp.setdefault(o.employee_id, {}).setdefault(o.date, []).append(
                AvailabilityWindow(kind=o.kind, start_min=start, end_min=end)
            )

    # approved time off (days)
    time_off_by_emp: dict[int, dict[date, PartialDay]] = {}
    if emp_ids:
        to_rows = list(
            db.execute(
                select(TimeOffDay, TimeOffRequest.partial_day)
                .join(TimeOffRequest, TimeOffRequest.id == TimeOffDay.request_id)
                .where(
                    TimeOffDay.employee_id.in_(emp_ids),
                    TimeOffDay.date >= ws,
                    TimeOffDay.date <= we,
                    TimeOffDay.status == TimeOffStatus.APPROVED,
                )
            ).all()
        )
        for day_row, partial in to_rows:
            time_off_by_emp.setdefault(day_row.employee_id, {})[day_row.date] = partial

    # patterns
    pattern_by_emp: dict[int, dict[date, int | None | str]] = {e.id: {} for e in employees}
    if emp_ids:
        pa_rows = list(
            db.scalars(
                select(PatternAssignment)
                .where(
                    PatternAssignment.employee_id.in_(emp_ids),
                    PatternAssignment.effective_from <= we,
                    and_(
                        (PatternAssignment.effective_to.is_(None))
                        | (PatternAssignment.effective_to >= ws)
                    ),
                )
                .order_by(
                    PatternAssignment.employee_id.asc(),
                    PatternAssignment.effective_from.asc(),
                    PatternAssignment.id.asc(),
                )
            ).all()
        )
        pattern_ids = sorted({pa.pattern_id for pa in pa_rows})
        patterns: dict[int, ShiftPattern] = {}
        slots_by_pattern: dict[int, list[ShiftPatternSlot]] = {}
        if pattern_ids:
            for p in db.scalars(select(ShiftPattern).where(ShiftPattern.id.in_(pattern_ids))).all():
                patterns[p.id] = p
            for sl in db.scalars(
                select(ShiftPatternSlot).where(ShiftPatternSlot.pattern_id.in_(pattern_ids))
            ).all():
                slots_by_pattern.setdefault(sl.pattern_id, []).append(sl)
        pa_by_emp: dict[int, list[PatternAssignment]] = {}
        for pa in pa_rows:
            pa_by_emp.setdefault(pa.employee_id, []).append(pa)
        days = [ws + timedelta(days=i) for i in range(7)]
        for emp_in in employees:
            emp_pas = pa_by_emp.get(emp_in.id, [])
            for d in days:
                pattern_by_emp[emp_in.id][d] = effective_pattern_template_id(
                    assignments=emp_pas,
                    slots_by_pattern=slots_by_pattern,
                    patterns=patterns,
                    day=d,
                )

    # locked assignments in scope (team employees; locked open shifts in schedule scope)
    locked_rows: list[LockedAssignment] = []
    existing = list(
        db.scalars(
            select(ScheduleAssignment).where(
                ScheduleAssignment.schedule_id == schedule.id,
                ScheduleAssignment.date >= ws,
                ScheduleAssignment.date <= we,
            )
        ).all()
    )
    team_emp_ids = set(emp_ids)
    for a in existing:
        if not a.locked:
            continue
        if a.employee_id is None:
            locked_rows.append(
                LockedAssignment(
                    employee_id=None,
                    shift_template_id=a.shift_template_id,
                    date=a.date,
                    source=a.source,
                )
            )
        elif a.employee_id in team_emp_ids:
            locked_rows.append(
                LockedAssignment(
                    employee_id=a.employee_id,
                    shift_template_id=a.shift_template_id,
                    date=a.date,
                    source=a.source,
                )
            )

    # prior published assignments for same team (previous week) for stability
    prev_week = ws - timedelta(days=7)
    prior: set[tuple[int, int, date]] = set()
    prev_sched = db.scalar(
        select(Schedule)
        .where(
            Schedule.site_id == schedule.site_id,
            Schedule.week_start == prev_week,
            Schedule.status == ScheduleStatus.PUBLISHED,
        )
        .order_by(Schedule.version.desc())
        .limit(1)
    )
    if prev_sched is not None and emp_ids:
        prev_rows = list(
            db.scalars(
                select(ScheduleAssignment).where(
                    ScheduleAssignment.schedule_id == prev_sched.id,
                    ScheduleAssignment.employee_id.in_(emp_ids),
                )
            ).all()
        )
        # Compare by weekday+template+employee (shifted to current week).
        for pr in prev_rows:
            if pr.employee_id is None:
                continue
            offset = (pr.date - prev_week).days
            if 0 <= offset <= 6:
                prior.add(
                    (int(pr.employee_id), int(pr.shift_template_id), ws + timedelta(days=offset))
                )

    # demand
    demand_source = params.get("demand_source")
    forecast_run_id = params.get("forecast_run_id")
    demand, resolved_source, demand_meta = _resolve_demand(
        db,
        team_id=team_id,
        week_start=ws,
        demand_source=demand_source,
        forecast_run_id=forecast_run_id,
    )

    max_consecutive_days = _resolve_max_consecutive_days(db, params)
    time_limit_s = _resolve_time_limit(params, db)
    fairness_weights = _resolve_fairness_weights(db, params)
    hours_deviation_enabled = bool(params.get("hours_deviation_enabled", True))

    # Q3: weekly contracted-hours baseline controls hours deviation
    overtime_rules = _get_setting(db, "overtime.rules")
    if isinstance(overtime_rules, dict) and overtime_rules.get("weekly_overtime_enabled") is False:
        hours_deviation_enabled = False

    return {
        "team": team,
        "employees": employees,
        "templates": templates,
        "demand": demand,
        "availability_rules": rules_by_emp,
        "availability_overrides": overrides_by_emp,
        "approved_time_off": time_off_by_emp,
        "pattern_by_emp": pattern_by_emp,
        "locked": locked_rows,
        "prior_assignments": prior,
        "max_consecutive_days": max_consecutive_days,
        "time_limit_s": time_limit_s,
        "fairness_weights": fairness_weights,
        "hours_deviation_enabled": hours_deviation_enabled,
        "demand_meta": demand_meta,
        "resolved_demand_source": resolved_source,
    }


def _replace_solver_assignments(
    db: OrmSession,
    *,
    schedule: Schedule,
    team_id: int,
    team_employee_ids: set[int],
    demand_block_ids: set[int],
    week_start: date,
    new_assignments: list[dict[str, Any]],
) -> None:
    ws = week_start
    we = week_end(ws)
    existing = list(
        db.scalars(
            select(ScheduleAssignment).where(
                ScheduleAssignment.schedule_id == schedule.id,
                ScheduleAssignment.date >= ws,
                ScheduleAssignment.date <= we,
            )
        ).all()
    )
    # Team-scoped block ids for safe solver_open cleanup (do not delete other teams' rows).
    # Include current demand blocks plus this team's historical demand blocks for the week.
    team_block_ids = set(demand_block_ids)
    if not team_block_ids:
        team_block_ids = set(
            db.scalars(
                select(DemandHistory.shift_block_id).where(
                    DemandHistory.team_id == team_id,
                    DemandHistory.date >= ws,
                    DemandHistory.date <= we,
                )
            ).all()
        )
        team_block_ids.update(
            db.scalars(
                select(ForecastOverride.shift_block_id).where(
                    ForecastOverride.team_id == team_id,
                    ForecastOverride.date >= ws,
                    ForecastOverride.date <= we,
                )
            ).all()
        )

    # Determine which existing rows are in-scope solver-generated/unlocked for this team.
    for a in existing:
        if a.locked:
            continue
        is_team_emp = a.employee_id is not None and int(a.employee_id) in team_employee_ids
        is_solver_open = a.employee_id is None and str(a.source or "").startswith("solver")
        if is_team_emp and str(a.source or "") in {"solver", "solver_open", "pattern_fallback"}:
            db.delete(a)
        elif is_team_emp and str(a.source or "") == "manual":
            # preserve manual unlocked rows
            pass
        elif is_team_emp:
            # unknown source but unlocked and belongs to team scope - preserve
            pass
        elif is_solver_open:
            # Remove stale solver_open rows for this team's demand blocks only.
            tmpl = db.get(ShiftTemplate, a.shift_template_id)
            tmpl_block = int(tmpl.shift_block_id) if tmpl is not None else None
            if tmpl_block is not None and tmpl_block in team_block_ids:
                db.delete(a)
            elif not team_block_ids:
                # No team demand blocks known: only remove rows whose template has no
                # team attribution risk is impossible to prove; keep to avoid cross-team delete.
                pass
    db.flush()

    # Insert new assignments (skip locked ones already present)
    # Re-read remaining to avoid conflicts
    remaining = list(
        db.scalars(
            select(ScheduleAssignment).where(
                ScheduleAssignment.schedule_id == schedule.id,
                ScheduleAssignment.date >= ws,
                ScheduleAssignment.date <= we,
            )
        ).all()
    )
    remaining_emp_day: set[tuple[int, date]] = set()
    remaining_emp_template_day: set[tuple[int, int, date]] = set()
    for a in remaining:
        if a.employee_id is not None:
            eid = int(a.employee_id)
            remaining_emp_day.add((eid, a.date))
            remaining_emp_template_day.add((eid, int(a.shift_template_id), a.date))

    remaining_open_template_day: set[tuple[int, date]] = set()
    for a in remaining:
        if a.employee_id is None:
            remaining_open_template_day.add((int(a.shift_template_id), a.date))

    for r in new_assignments:
        emp_id = r.get("employee_id")
        tid = int(r["shift_template_id"])
        day = r["date"]
        if emp_id is not None:
            eid = int(emp_id)
            if (eid, day) in remaining_emp_day:
                # don't violate unique employee/day (locked/manual row exists)
                continue
            if (eid, tid, day) in remaining_emp_template_day:
                continue
        else:
            # DB allows one open row per (schedule,date,template); keep one marker row.
            if (tid, day) in remaining_open_template_day:
                continue
        row = ScheduleAssignment(
            schedule_id=schedule.id,
            employee_id=emp_id,
            shift_template_id=tid,
            date=day,
            source=str(r.get("source") or "solver"),
            locked=bool(r.get("locked", False)),
            created_by=None,
        )
        db.add(row)
        if emp_id is not None:
            eid = int(emp_id)
            remaining_emp_day.add((eid, day))
            remaining_emp_template_day.add((eid, tid, day))
        else:
            remaining_open_template_day.add((tid, day))
    db.flush()


def solve_team_week(
    db: OrmSession,
    *,
    schedule_id: int,
    team_id: int,
    actor_user_id: int | None,
    params: dict[str, Any] | None = None,
    job: Job | None = None,
    job_context: JobContext | None = None,
    solver_run: SolverRun | None = None,
    set_schedule_solver_run_id: bool = True,
) -> tuple[SolverRun, dict[str, Any]]:
    params = dict(params or {})
    schedule = get_schedule_or_404(db, schedule_id)
    if schedule.status != ScheduleStatus.DRAFT:
        raise ProblemError(
            status=409, code="invalid_transition", detail="Schedule must be draft for solver."
        )

    ctx = _load_solver_inputs(db, schedule=schedule, team_id=team_id, params=params)
    _team: Team = ctx["team"]
    employees: list[EmpInput] = ctx["employees"]
    templates: list[TmplInput] = ctx["templates"]
    demand: list[DemandInput] = ctx["demand"]
    seed = _stable_seed(site_id=schedule.site_id, team_id=team_id, week_start=schedule.week_start)

    run_params = {
        "team_id": team_id,
        "seed": seed,
        "time_limit_s": ctx["time_limit_s"],
        "solver_version": SOLVER_VERSION,
        "objective_weights": {
            "shortfall": W_SHORTFALL,
            "hours_deviation": W_HOURS_DEV,
            "fairness": W_FAIRNESS,
            "stability": W_STABILITY,
            "fairness_priority": list(FAIRNESS_PRIORITY),
            "fairness_metric_weights": ctx["fairness_weights"],
        },
        "max_consecutive_days": ctx["max_consecutive_days"],
        "demand_source": ctx["resolved_demand_source"],
        "demand_meta": ctx["demand_meta"],
        "idempotency_key": params.get("idempotency_key"),
        "requested_by": actor_user_id,
    }
    if job is not None:
        run_params["job_id"] = job.id

    run = solver_run
    if run is None:
        run = SolverRun(
            schedule_id=schedule.id,
            site_id=schedule.site_id,
            week_start=schedule.week_start,
            status="running",
            params=run_params,
            solver_version=SOLVER_VERSION,
            started_at=utcnow(),
        )
        db.add(run)
        db.flush()
    else:
        run.schedule_id = schedule.id
        run.site_id = schedule.site_id
        run.week_start = schedule.week_start
        run.status = "running"
        run.params = {**(run.params or {}), **run_params}
        run.solver_version = SOLVER_VERSION
        run.started_at = run.started_at or utcnow()
        db.flush()

    def _check_cancel() -> None:
        if job_context is not None:
            job_context.check_cancel()
        if job is not None:
            db.refresh(job, attribute_names=["cancel_requested"])
            if bool(job.cancel_requested):
                raise JobCancelled("cancelled")

    try:
        if job_context is not None:
            job_context.set_progress(10, "loading")
        _check_cancel()

        if job_context is not None:
            job_context.set_progress(30, "solving")
        result = solve_team_week_core(
            site_id=schedule.site_id,
            team_id=team_id,
            week_start=schedule.week_start,
            employees=employees,
            templates=templates,
            demand=demand,
            availability_rules=ctx["availability_rules"],
            availability_overrides=ctx["availability_overrides"],
            approved_time_off=ctx["approved_time_off"],
            pattern_by_emp=ctx["pattern_by_emp"],
            locked=ctx["locked"],
            prior_assignments=ctx["prior_assignments"],
            max_consecutive_days=ctx["max_consecutive_days"],
            fairness_weights=ctx["fairness_weights"],
            hours_deviation_enabled=ctx["hours_deviation_enabled"],
            time_limit_s=ctx["time_limit_s"],
            seed=seed,
        )

        if result.infeasible:
            # Pattern fallback
            if job_context is not None:
                job_context.set_progress(70, "fallback")
            result = pattern_fallback(
                site_id=schedule.site_id,
                team_id=team_id,
                week_start=schedule.week_start,
                employees=employees,
                templates=templates,
                demand=demand,
                availability_rules=ctx["availability_rules"],
                availability_overrides=ctx["availability_overrides"],
                approved_time_off=ctx["approved_time_off"],
                pattern_by_emp=ctx["pattern_by_emp"],
                locked=ctx["locked"],
                prior_assignments=ctx["prior_assignments"],
                max_consecutive_days=ctx["max_consecutive_days"],
                reason=str(result.stats.get("status") or "infeasible"),
            )

        _check_cancel()
        if job_context is not None:
            job_context.set_progress(85, "persisting")

        is_what_if = bool(params.get("what_if"))
        demand_block_ids = {d.shift_block_id for d in demand}
        team_employee_ids = {e.id for e in employees}

        # Baseline for comparison (used by what-if and useful for re-solve provenance).
        baseline_rows = list(
            db.scalars(
                select(ScheduleAssignment).where(
                    ScheduleAssignment.schedule_id == schedule.id,
                    ScheduleAssignment.date >= schedule.week_start,
                    ScheduleAssignment.date <= week_end(schedule.week_start),
                )
            ).all()
        )
        baseline_assigned = sum(1 for a in baseline_rows if a.employee_id is not None)
        baseline_open = sum(1 for a in baseline_rows if a.employee_id is None)

        if not is_what_if:
            _replace_solver_assignments(
                db,
                schedule=schedule,
                team_id=team_id,
                team_employee_ids=team_employee_ids,
                demand_block_ids=demand_block_ids,
                week_start=schedule.week_start,
                new_assignments=result.assignments,
            )
            if set_schedule_solver_run_id:
                schedule.solver_run_id = run.id

        run.status = "succeeded"
        run.objective_value = result.objective_value
        stats = dict(result.stats)
        stats["team_id"] = team_id
        stats["schedule_id"] = schedule.id
        stats["seed"] = seed
        stats["time_limit_s"] = ctx["time_limit_s"]
        stats["what_if"] = is_what_if
        stats["baseline"] = {
            "assigned_count": baseline_assigned,
            "open_shift_count": baseline_open,
        }
        stats["delta"] = {
            "assigned_count": int(stats.get("assigned_count") or 0) - baseline_assigned,
            "open_shift_count": int(stats.get("open_shift_count") or 0) - baseline_open,
        }
        run.stats = stats
        # Preserve what-if label/source in params for UI/audit.
        if is_what_if:
            run.params = {
                **(run.params or {}),
                "what_if": True,
                "what_if_label": params.get("what_if_label"),
                "what_if_source_schedule_id": params.get("what_if_source_schedule_id"),
            }
        run.finished_at = utcnow()
        db.flush()

        if job_context is not None:
            job_context.set_progress(100, "done")

        summary = {
            "solver_run_id": run.id,
            "schedule_id": schedule.id,
            "team_id": team_id,
            "status": run.status,
            "assigned_count": stats.get("assigned_count"),
            "open_shift_count": stats.get("open_shift_count"),
            "shortfall_total": stats.get("shortfall_total"),
            "fallback": stats.get("fallback", False),
        }
        return run, summary
    except JobCancelled:
        run.status = "cancelled"
        run.finished_at = utcnow()
        run.stats = {**(run.stats or {}), "cancelled": True, "team_id": team_id}
        db.flush()
        raise
    except ProblemError:
        run.status = "failed"
        run.finished_at = utcnow()
        run.stats = {**(run.stats or {}), "team_id": team_id}
        db.flush()
        raise
    except Exception as exc:
        run.status = "failed"
        run.finished_at = utcnow()
        run.stats = {**(run.stats or {}), "error": str(exc)[:500], "team_id": team_id}
        db.flush()
        raise


def enqueue_solver_run(
    db: OrmSession,
    *,
    schedule_id: int,
    team_id: int,
    created_by: int | None,
    params: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
) -> tuple[SolverRun, Job]:
    params = dict(params or {})
    schedule = get_schedule_or_404(db, schedule_id)
    if schedule.status != ScheduleStatus.DRAFT:
        raise ProblemError(
            status=409, code="invalid_transition", detail="Schedule must be draft for solver."
        )
    # validate team belongs to site early
    team = db.get(Team, team_id)
    if team is None or team.archived_at is not None:
        raise ProblemError(status=404, code="not_found", detail="Team not found.")
    if int(team.site_id) != int(schedule.site_id):
        raise ProblemError(
            status=422,
            code="invalid_solver_input",
            detail="Team does not belong to schedule site.",
            errors=[{"field": "team_id", "code": "wrong_site"}],
        )

    scope_key = f"solver:schedule:{schedule_id}:team:{team_id}"
    # prevent duplicate active run via scope (job unique partial index also enforces)
    active = db.scalar(
        select(Job).where(
            Job.kind == KIND_SOLVER_RUN,
            Job.scope_key == scope_key,
            Job.status.in_(["queued", "running"]),
        )
    )
    if active is not None:
        # If idempotency key matches existing run, return it.
        existing_run = _find_run_for_job(db, active.id)
        if (
            existing_run is not None
            and idempotency_key
            and (existing_run.params or {}).get("idempotency_key") == idempotency_key
        ):
            return existing_run, active
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="An active solver run already exists for this schedule/team.",
        )

    payload = {
        "schedule_id": schedule_id,
        "team_id": team_id,
        "params": params,
        "requested_by": created_by,
        "idempotency_key": idempotency_key,
    }
    job = enqueue_job(
        db,
        kind=KIND_SOLVER_RUN,
        payload=payload,
        scope_key=scope_key,
        idempotency_key=idempotency_key,
        priority=50,
        max_attempts=1,
        created_by=created_by,
    )

    # Create or find solver_runs row (queued).
    run = _find_run_for_job(db, job.id)
    if run is None:
        run = SolverRun(
            schedule_id=schedule.id,
            site_id=schedule.site_id,
            week_start=schedule.week_start,
            status="queued",
            params={
                "team_id": team_id,
                "solver_version": SOLVER_VERSION,
                "idempotency_key": idempotency_key,
                "job_id": job.id,
                "schedule_id": schedule_id,
                **{
                    k: v
                    for k, v in params.items()
                    if k
                    in (
                        "demand_source",
                        "forecast_run_id",
                        "time_limit_s",
                        "max_consecutive_days",
                        "action",
                        "what_if",
                        "what_if_label",
                        "what_if_source_schedule_id",
                    )
                },
            },
            solver_version=SOLVER_VERSION,
        )
        db.add(run)
        db.flush()
    return run, job


def _find_run_for_job(db: OrmSession, job_id: int) -> SolverRun | None:
    # We store job_id in params; look up by it.
    rows = list(
        db.scalars(
            select(SolverRun)
            .where(SolverRun.status.in_(["queued", "running", "succeeded", "failed", "cancelled"]))
            .order_by(SolverRun.id.desc())
            .limit(200)
        ).all()
    )
    for r in rows:
        p = r.params or {}
        if isinstance(p, dict) and p.get("job_id") == job_id:
            return r
    return None


def get_solver_run_or_404(db: OrmSession, run_id: int) -> SolverRun:
    row = db.get(SolverRun, run_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Solver run not found.")
    return row


def mark_solver_run_cancelled(db: OrmSession, run_id: int) -> SolverRun:
    run = get_solver_run_or_404(db, run_id)
    if run.status in {"succeeded", "failed", "cancelled"}:
        return run
    run.status = "cancelled"
    run.finished_at = utcnow()
    run.stats = {**(run.stats or {}), "cancelled": True}
    db.flush()
    return run


def _handle_solver_run(ctx: JobContext, job: Job) -> dict[str, Any]:
    payload = job.payload or {}
    schedule_id = int(payload["schedule_id"])
    team_id = int(payload["team_id"])
    params = dict(payload.get("params") or {})
    requested_by = payload.get("requested_by")
    actor_user_id = int(requested_by) if requested_by is not None else None

    run = _find_run_for_job(ctx.db, job.id)
    if run is None:
        sched = get_schedule_or_404(ctx.db, schedule_id)
        run = SolverRun(
            schedule_id=sched.id,
            site_id=sched.site_id,
            week_start=sched.week_start,
            status="queued",
            params={
                "team_id": team_id,
                "job_id": job.id,
                "solver_version": SOLVER_VERSION,
                **params,
            },
            solver_version=SOLVER_VERSION,
        )
        ctx.db.add(run)
        ctx.db.flush()

    run.status = "running"
    run.started_at = run.started_at or utcnow()
    run.params = {**(run.params or {}), "job_id": job.id, "team_id": team_id}
    ctx.db.flush()

    try:
        run, summary = solve_team_week(
            ctx.db,
            schedule_id=schedule_id,
            team_id=team_id,
            actor_user_id=actor_user_id,
            params=params,
            job=job,
            job_context=ctx,
            solver_run=run,
        )
        run.params = {**(run.params or {}), "job_id": job.id}
        ctx.db.flush()
        return summary
    except JobCancelled:
        run.status = "cancelled"
        run.finished_at = utcnow()
        run.stats = {**(run.stats or {}), "cancelled": True}
        ctx.db.flush()
        raise


# ---- B18 site-week orchestration ----


def _resolve_site_week_time_limit(params: dict[str, Any]) -> int:
    from libreschedule.config import get_settings

    settings = get_settings()
    if "site_week_time_limit_s" in params and params["site_week_time_limit_s"] is not None:
        return max(1, int(params["site_week_time_limit_s"]))
    return max(1, int(settings.solver_site_week_time_limit_s))


def _resolve_parallelism() -> int:
    from libreschedule.config import get_settings

    return max(1, int(get_settings().solver_parallelism))


class _CancelOnlyContext:
    """Cancel/progress shim for per-team threads (no job progress writes)."""

    def __init__(self, *, job_id: int | None, engine: Any, shared_event: Any) -> None:
        self.job_id = job_id
        self.engine = engine
        self.cancel_event = shared_event

    def cancel_requested(self) -> bool:
        if self.cancel_event.is_set():
            return True
        if self.job_id is None or self.job_id < 0:
            return False
        from sqlalchemy import text as _text

        with self.engine.connect() as conn:
            row = conn.execute(
                _text("SELECT cancel_requested FROM jobs WHERE id = :id"), {"id": self.job_id}
            ).first()
        if row is not None and bool(row[0]):
            self.cancel_event.set()
            return True
        return False

    def check_cancel(self) -> None:
        if self.cancel_requested():
            raise JobCancelled("cancelled")

    def set_progress(self, pct: int, message: str | None = None) -> None:  # noqa: ARG002
        return None


def _team_week_scope_key(schedule_id: int, team_id: int) -> str:
    return f"solver:schedule:{schedule_id}:team:{team_id}"


def _active_team_ids_for_site(db: OrmSession, site_id: int) -> list[int]:
    rows = list(
        db.scalars(
            select(Team.id)
            .where(Team.site_id == site_id, Team.archived_at.is_(None))
            .order_by(Team.id.asc())
        ).all()
    )
    return [int(r) for r in rows]


def enqueue_site_week_solver_run(
    db: OrmSession,
    *,
    schedule_id: int,
    created_by: int | None,
    params: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
) -> tuple[SolverRun, Job]:
    params = dict(params or {})
    schedule = get_schedule_or_404(db, schedule_id)
    if schedule.status != ScheduleStatus.DRAFT:
        raise ProblemError(
            status=409, code="invalid_transition", detail="Schedule must be draft for solver."
        )

    scope_key = f"solver:site_week:schedule:{schedule_id}"
    active = db.scalar(
        select(Job).where(
            Job.kind == KIND_SOLVER_RUN_SITE_WEEK,
            Job.scope_key == scope_key,
            Job.status.in_(["queued", "running"]),
        )
    )
    if active is not None:
        existing_run = _find_run_for_job(db, active.id)
        if (
            existing_run is not None
            and idempotency_key
            and (existing_run.params or {}).get("idempotency_key") == idempotency_key
        ):
            return existing_run, active
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="An active site-week solver run already exists for this schedule.",
        )

    payload = {
        "schedule_id": schedule_id,
        "site_id": schedule.site_id,
        "week_start": schedule.week_start.isoformat(),
        "params": params,
        "requested_by": created_by,
        "idempotency_key": idempotency_key,
    }
    job = enqueue_job(
        db,
        kind=KIND_SOLVER_RUN_SITE_WEEK,
        payload=payload,
        scope_key=scope_key,
        idempotency_key=idempotency_key,
        priority=50,
        max_attempts=1,
        created_by=created_by,
    )

    run = _find_run_for_job(db, job.id)
    if run is None:
        run = SolverRun(
            schedule_id=schedule.id,
            site_id=schedule.site_id,
            week_start=schedule.week_start,
            status="queued",
            params={
                "kind": "site_week",
                "solver_version": SOLVER_VERSION,
                "idempotency_key": idempotency_key,
                "job_id": job.id,
                "schedule_id": schedule_id,
                **{k: v for k, v in params.items() if k in (
                    "demand_source", "forecast_run_id", "time_limit_s",
                    "max_consecutive_days", "site_week_time_limit_s",
                    "action", "what_if", "what_if_label", "what_if_source_schedule_id",
                )},
            },
            solver_version=SOLVER_VERSION,
        )
        db.add(run)
        db.flush()
    return run, job


def _aggregate_site_week_stats(
    *, team_results: list[dict[str, Any]], teams_total: int, wall_time_s: float
) -> dict[str, Any]:
    succeeded = [r for r in team_results if r.get("status") == "succeeded"]
    failed = [r for r in team_results if r.get("status") == "failed"]
    cancelled = [r for r in team_results if r.get("status") == "cancelled"]
    shortfall_total = sum(int(r.get("shortfall_total") or 0) for r in succeeded)
    assigned_count = sum(int(r.get("assigned_count") or 0) for r in succeeded)
    open_shift_count = sum(int(r.get("open_shift_count") or 0) for r in succeeded)
    fallback = any(bool(r.get("fallback")) for r in succeeded)
    fallback_count = sum(1 for r in succeeded if bool(r.get("fallback")))
    stability_vals = [
        float(r["stability_pct"])
        for r in succeeded
        if r.get("stability_pct") is not None
    ]
    stability_pct = (sum(stability_vals) / len(stability_vals)) if stability_vals else None
    # fairness_spread aggregate: mean of per-team max_spread when present
    spreads: list[float] = []
    for r in succeeded:
        fs = r.get("fairness_spread")
        if isinstance(fs, dict):
            vals = [float(v) for v in fs.values() if isinstance(v, (int, float))]
            if vals:
                spreads.append(max(vals))
    fairness_spread = {
        "mean_max_spread": (sum(spreads) / len(spreads)) if spreads else None,
        "teams_with_spread": len(spreads),
    }
    return {
        "kind": "site_week",
        "solver_version": SOLVER_VERSION,
        "teams_total": teams_total,
        "teams_succeeded": len(succeeded),
        "teams_failed": len(failed),
        "teams_cancelled": len(cancelled),
        "shortfall_total": shortfall_total,
        "assigned_count": assigned_count,
        "open_shift_count": open_shift_count,
        "fallback": fallback,
        "fallback_count": fallback_count,
        "stability_pct": stability_pct,
        "fairness_spread": fairness_spread,
        "wall_time_s": round(wall_time_s, 3),
        "team_results": team_results,
    }


def _solve_one_team_for_site_week(
    *,
    engine: Any,
    job_id: int,
    schedule_id: int,
    team_id: int,
    actor_user_id: int | None,
    params: dict[str, Any],
    shared_cancel: Any,
    worker_id: str,
) -> dict[str, Any]:
    from sqlalchemy.orm import Session as _Session

    _ = worker_id
    started = time.monotonic()
    try:
        with _Session(engine) as session:
            if job_id is not None and job_id >= 0:
                job = session.get(Job, job_id)
                if job is None:
                    return {
                        "team_id": team_id,
                        "status": "failed",
                        "error": "orchestration_job_not_found",
                    }
            ctx = _CancelOnlyContext(job_id=job_id, engine=engine, shared_event=shared_cancel)
            # also honor shared cancel event early
            ctx.check_cancel()
            run, summary = solve_team_week(
                session,
                schedule_id=schedule_id,
                team_id=team_id,
                actor_user_id=actor_user_id,
                params=params,
                job=None,
                job_context=cast("JobContext", ctx),
                solver_run=None,
                set_schedule_solver_run_id=False,
            )
            session.commit()
            stats = run.stats or {}
            return {
                "team_id": team_id,
                "status": "succeeded",
                "solver_run_id": run.id,
                "assigned_count": stats.get("assigned_count", 0),
                "open_shift_count": stats.get("open_shift_count", 0),
                "shortfall_total": stats.get("shortfall_total", 0),
                "fallback": bool(stats.get("fallback", False)),
                "stability_pct": stats.get("stability_pct"),
                "fairness_spread": stats.get("fairness_spread"),
                "wall_time_s": round(time.monotonic() - started, 3),
            }
    except JobCancelled:
        return {
            "team_id": team_id,
            "status": "cancelled",
            "error": "cancelled",
            "wall_time_s": round(time.monotonic() - started, 3),
        }
    except ProblemError as exc:
        return {
            "team_id": team_id,
            "status": "failed",
            "error": exc.detail[:200],
            "wall_time_s": round(time.monotonic() - started, 3),
        }
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("site_week_team_solve_failed", extra={"team_id": team_id})
        from libreschedule.core.jobs import sanitize_error

        return {
            "team_id": team_id,
            "status": "failed",
            "error": sanitize_error(exc),
            "wall_time_s": round(time.monotonic() - started, 3),
        }


def solve_site_week(
    db: OrmSession,
    *,
    schedule_id: int,
    actor_user_id: int | None,
    params: dict[str, Any] | None = None,
    job: Job | None = None,
    job_context: JobContext | None = None,
    solver_run: SolverRun | None = None,
) -> tuple[SolverRun, dict[str, Any]]:
    import threading as _threading
    from concurrent.futures import ThreadPoolExecutor, as_completed

    from libreschedule.db import get_engine

    params = dict(params or {})
    schedule = get_schedule_or_404(db, schedule_id)
    if schedule.status != ScheduleStatus.DRAFT:
        raise ProblemError(
            status=409, code="invalid_transition", detail="Schedule must be draft for solver."
        )

    team_ids = _active_team_ids_for_site(db, schedule.site_id)
    parallelism = min(_resolve_parallelism(), max(1, len(team_ids))) if team_ids else 1
    site_week_cap_s = _resolve_site_week_time_limit(params)
    start_mon = time.monotonic()
    deadline = start_mon + site_week_cap_s

    run_params = {
        "kind": "site_week",
        "schedule_id": schedule_id,
        "site_id": schedule.site_id,
        "week_start": schedule.week_start.isoformat(),
        "team_ids": team_ids,
        "parallelism": parallelism,
        "site_week_time_limit_s": site_week_cap_s,
        "solver_version": SOLVER_VERSION,
        "requested_by": actor_user_id,
        "idempotency_key": params.get("idempotency_key"),
        "what_if": bool(params.get("what_if")),
        "what_if_label": params.get("what_if_label"),
        "what_if_source_schedule_id": params.get("what_if_source_schedule_id"),
    }
    if job is not None:
        run_params["job_id"] = job.id

    run = solver_run
    if run is None:
        run = SolverRun(
            schedule_id=schedule.id,
            site_id=schedule.site_id,
            week_start=schedule.week_start,
            status="running",
            params=run_params,
            solver_version=SOLVER_VERSION,
            started_at=utcnow(),
        )
        db.add(run)
        db.flush()
    else:
        run.status = "running"
        run.params = {**(run.params or {}), **run_params}
        run.solver_version = SOLVER_VERSION
        run.started_at = run.started_at or utcnow()
        db.flush()

    is_what_if = bool(params.get("what_if"))
    # reflect aggregate run on schedule (skip mutation for what-if)
    if not is_what_if:
        schedule.solver_run_id = run.id
    db.flush()

    shared_cancel = _threading.Event()
    team_results: list[dict[str, Any]] = []
    total = len(team_ids)
    completed = 0

    def _progress() -> None:
        if job_context is not None:
            pct = int((completed / total) * 100) if total else 100
            job_context.set_progress(pct, f"{completed}/{total} team-weeks")

    def _explicit_cancel_requested() -> bool:
        if job_context is not None and job_context.cancel_requested():
            return True
        if job is not None:
            db.refresh(job, attribute_names=["cancel_requested"])
            if bool(job.cancel_requested):
                return True
        return False

    def _cap_hit() -> bool:
        return time.monotonic() >= deadline

    def _stop_reason() -> str:
        return "cancelled" if _explicit_cancel_requested() else "site_week_time_cap"

    def _should_stop() -> bool:
        if shared_cancel.is_set():
            return True
        if _explicit_cancel_requested():
            shared_cancel.set()
            return True
        if _cap_hit():
            # cap hit: stop dispatching but do not conflate with explicit cancel
            shared_cancel.set()
            return True
        return False

    def _append_result(res: dict[str, Any]) -> None:
        nonlocal completed
        team_results.append(res)
        completed += 1

    def _drain_pending_futures(pending_map: dict[Any, int], *, reason: str) -> None:
        # Signal stop; do not start new ones. Wait bounded for in-flight futures
        # so they can observe cancel (best-effort, <=15s, within remaining budget).
        shared_cancel.set()
        if not pending_map:
            return
        remaining_budget = max(0.0, deadline - time.monotonic())
        wait_s = min(15.0, remaining_budget if remaining_budget > 0 else 5.0)
        end_wait = time.monotonic() + wait_s
        for fut, tid in list(pending_map.items()):
            if fut.done():
                pending_map.pop(fut, None)
                try:
                    res = fut.result()
                except JobCancelled:
                    res = {"team_id": tid, "status": "cancelled", "error": reason}
                except Exception as exc:  # pragma: no cover
                    from libreschedule.core.jobs import sanitize_error

                    res = {"team_id": tid, "status": "failed", "error": sanitize_error(exc)}
                _append_result(res)
                continue
            # still running: wait bounded
            remaining = max(0.0, end_wait - time.monotonic())
            try:
                res = fut.result(timeout=remaining)
                pending_map.pop(fut, None)
                _append_result(res)
            except Exception:
                pending_map.pop(fut, None)
                if fut.done() and not fut.cancelled():
                    try:
                        res = fut.result()
                    except Exception as exc:  # pragma: no cover
                        from libreschedule.core.jobs import sanitize_error

                        res = {"team_id": tid, "status": "failed", "error": sanitize_error(exc)}
                    _append_result(res)
                else:
                    fut.cancel()
                    _append_result({"team_id": tid, "status": "cancelled", "error": reason})

    if total == 0:
        _progress()
    else:
        engine = get_engine()
        # submit in deterministic order; bound in-flight to parallelism
        pending: dict[Any, int] = {}
        it = iter(team_ids)
        with ThreadPoolExecutor(max_workers=parallelism) as ex:
            def _submit_next() -> bool:
                try:
                    tid = next(it)
                except StopIteration:
                    return False
                fut = ex.submit(
                    _solve_one_team_for_site_week,
                    engine=engine,
                    job_id=job.id if job is not None else -1,
                    schedule_id=schedule_id,
                    team_id=tid,
                    actor_user_id=actor_user_id,
                    params=params,
                    shared_cancel=shared_cancel,
                    worker_id=job_context.worker_id if job_context is not None else "",
                )
                pending[fut] = tid
                return True

            # prime
            for _ in range(parallelism):
                if _should_stop():
                    break
                if not _submit_next():
                    break

            while pending:
                # wait for at least one to complete, but also enforce overall cap
                remaining_cap = max(0.0, deadline - time.monotonic())
                done_fut = None
                try:
                    for fut in as_completed(list(pending.keys()), timeout=max(0.1, remaining_cap)):
                        done_fut = fut
                        break
                except Exception:
                    done_fut = None

                if done_fut is None:
                    # cap/budget wait expired: stop and drain
                    reason = _stop_reason()
                    _drain_pending_futures(pending, reason=reason)
                    _progress()
                    break

                tid = pending.pop(done_fut)
                try:
                    res = done_fut.result()
                except Exception as exc:  # pragma: no cover
                    from libreschedule.core.jobs import sanitize_error

                    res = {"team_id": tid, "status": "failed", "error": sanitize_error(exc)}
                _append_result(res)
                _progress()
                # persist progress on aggregate run (preserve aggregate fields)
                run.stats = {
                    **(run.stats or {}),
                    "kind": "site_week",
                    "teams_total": total,
                    "completed": completed,
                    "team_results": list(team_results),
                    "cancelled": bool(_explicit_cancel_requested()),
                }
                db.flush()

                # if cancelled or cap hit, stop dispatching remaining
                if _explicit_cancel_requested() or _cap_hit() or shared_cancel.is_set():
                    reason = _stop_reason()
                    _drain_pending_futures(pending, reason=reason)
                    _progress()
                    break

                # dispatch next if budget allows
                if not _should_stop():
                    _submit_next()

        # mark any teams never submitted (cap/cancel before dispatch)
        submitted_ids = {int(r["team_id"]) for r in team_results if "team_id" in r}
        for tid in team_ids:
            if tid not in submitted_ids:
                reason = _stop_reason()
                team_results.append({"team_id": tid, "status": "cancelled", "error": reason})
                completed += 1

    # final aggregate
    wall = time.monotonic() - start_mon
    explicit_cancel = _explicit_cancel_requested()
    # normalize: if explicit cancel, mark non-succeeded as cancelled where appropriate
    if explicit_cancel:
        for r in team_results:
            if r.get("status") not in {"succeeded", "failed"}:
                r["status"] = "cancelled"
                r["error"] = "cancelled"
    agg = _aggregate_site_week_stats(team_results=team_results, teams_total=total, wall_time_s=wall)
    agg["parallelism"] = parallelism
    agg["site_week_time_limit_s"] = site_week_cap_s
    agg["cancelled"] = bool(explicit_cancel)
    run.objective_value = None
    run.finished_at = utcnow()
    # determine status
    if explicit_cancel:
        run.status = "cancelled"
        run.stats = agg
    elif any(r.get("status") == "failed" for r in team_results):
        # partial failure: mark failed but keep per-team results
        run.status = "failed"
        run.stats = agg
    elif any(r.get("status") == "cancelled" for r in team_results):
        # cap-hit teams marked cancelled but no explicit cancel
        run.status = "failed"
        agg["failure_reason"] = "site_week_time_cap"
        run.stats = agg
    else:
        run.status = "succeeded"
        run.stats = agg

    if not is_what_if:
        schedule.solver_run_id = run.id
    # what-if provenance on aggregate run
    if is_what_if:
        agg["what_if"] = True
        agg["what_if_label"] = params.get("what_if_label")
        agg["what_if_source_schedule_id"] = params.get("what_if_source_schedule_id")
        run.params = {
            **(run.params or {}),
            "what_if": True,
            "what_if_label": params.get("what_if_label"),
            "what_if_source_schedule_id": params.get("what_if_source_schedule_id"),
        }
        run.stats = agg
    db.flush()
    if job_context is not None:
        job_context.set_progress(100, f"{completed}/{total} team-weeks")

    summary = {
        "solver_run_id": run.id,
        "schedule_id": schedule.id,
        "kind": "site_week",
        "status": run.status,
        "teams_total": total,
        "teams_succeeded": agg["teams_succeeded"],
        "teams_failed": agg["teams_failed"],
        "teams_cancelled": agg["teams_cancelled"],
        "shortfall_total": agg["shortfall_total"],
        "fallback": agg["fallback"],
        "what_if": is_what_if,
    }
    if run.status == "cancelled":
        raise JobCancelled("cancelled")
    return run, summary


def _handle_solver_run_site_week(ctx: JobContext, job: Job) -> dict[str, Any]:
    payload = job.payload or {}
    schedule_id = int(payload["schedule_id"])
    params = dict(payload.get("params") or {})
    requested_by = payload.get("requested_by")
    actor_user_id = int(requested_by) if requested_by is not None else None

    run = _find_run_for_job(ctx.db, job.id)
    if run is None:
        sched = get_schedule_or_404(ctx.db, schedule_id)
        run = SolverRun(
            schedule_id=sched.id,
            site_id=sched.site_id,
            week_start=sched.week_start,
            status="queued",
            params={
                "kind": "site_week",
                "job_id": job.id,
                "solver_version": SOLVER_VERSION,
                **params,
            },
            solver_version=SOLVER_VERSION,
        )
        ctx.db.add(run)
        ctx.db.flush()

    run.status = "running"
    run.started_at = run.started_at or utcnow()
    run.params = {**(run.params or {}), "job_id": job.id, "kind": "site_week"}
    ctx.db.flush()

    try:
        _run, summary = solve_site_week(
            ctx.db,
            schedule_id=schedule_id,
            actor_user_id=actor_user_id,
            params=params,
            job=job,
            job_context=ctx,
            solver_run=run,
        )
        return summary
    except JobCancelled:
        run.status = "cancelled"
        run.finished_at = utcnow()
        run.stats = {**(run.stats or {}), "cancelled": True, "kind": "site_week"}
        ctx.db.flush()
        raise


def register_solver_handlers() -> None:
    register_handler(KIND_SOLVER_RUN, _handle_solver_run)
    register_handler(KIND_SOLVER_RUN_SITE_WEEK, _handle_solver_run_site_week)
