# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from libreschedule.models.availability import RuleKind
from libreschedule.models.time_off import PartialDay
from libreschedule.services.solver import (
    AvailabilityWindow,
    DemandInput,
    EmpInput,
    LockedAssignment,
    SolveResult,
    TmplInput,
    solve_team_week_core,
)


def _days(ws: date) -> list[date]:
    return [ws + timedelta(days=i) for i in range(7)]


def _emp(
    eid: int,
    *,
    role: int = 1,
    contracted: float = 40,
    maxh: float = 40,
    skills: frozenset[int] = frozenset(),
) -> EmpInput:
    return EmpInput(
        id=eid,
        team_id=1,
        site_id=1,
        job_role_id=role,
        contracted_hours_per_week=contracted,
        max_hours_per_week=maxh,
        skill_ids=skills,
        active=True,
    )


def _tmpl(
    tid: int,
    *,
    block: int = 1,
    minutes: int = 480,
    skill: int | None = None,
    evening: bool = False,
    start: int = 9 * 60,
) -> TmplInput:
    return TmplInput(
        id=tid,
        site_id=1,
        shift_block_id=block,
        required_skill_id=skill,
        paid_minutes=minutes,
        is_evening_night=evening,
        start_min=start,
        end_min=start + minutes,
    )


def _demand(d: date, *, block: int = 1, role: int = 1, n: int = 1) -> DemandInput:
    return DemandInput(date=d, shift_block_id=block, job_role_id=role, required_headcount=n)


def _solve(
    *,
    ws: date,
    employees: list[EmpInput],
    templates: list[TmplInput],
    demand: list[DemandInput],
    **kw: Any,
) -> SolveResult:
    base: dict[str, Any] = dict(
        site_id=1,
        team_id=1,
        week_start=ws,
        employees=employees,
        templates=templates,
        demand=demand,
        availability_rules={},
        availability_overrides={},
        approved_time_off={},
        pattern_by_emp={e.id: {d: "no_pattern" for d in _days(ws)} for e in employees},
        locked=[],
        prior_assignments=set(),
        max_consecutive_days=6,
        fairness_weights={
            "weekends": 1.0,
            "evenings_nights": 1.0,
            "total_hours": 1.0,
            "overtime": 1.0,
        },
        hours_deviation_enabled=True,
        time_limit_s=5,
        seed=42,
        relax_pattern=False,
    )
    base.update(kw)
    return solve_team_week_core(**base)


def test_availability_hard_constraint() -> None:
    ws = date(2026, 1, 5)
    mon = ws
    employees = [_emp(1)]
    templates = [_tmpl(10)]
    demand = [_demand(mon, n=1)]
    # Unavailable all day Monday
    res = _solve(
        ws=ws,
        employees=employees,
        templates=templates,
        demand=demand,
        availability_rules={
            1: {1: [AvailabilityWindow(kind=RuleKind.UNAVAILABLE, start_min=None, end_min=None)]}
        },
    )
    assert all(not (a["employee_id"] == 1 and a["date"] == mon) for a in res.assignments)
    assert res.stats["shortfall_total"] == 1
    assert any(a["employee_id"] is None for a in res.assignments)


def test_time_off_hard_constraint() -> None:
    ws = date(2026, 1, 5)
    mon = ws
    employees = [_emp(1)]
    templates = [_tmpl(10)]
    demand = [_demand(mon, n=1)]
    res = _solve(
        ws=ws,
        employees=employees,
        templates=templates,
        demand=demand,
        approved_time_off={1: {mon: PartialDay.FULL}},
    )
    assert all(not (a["employee_id"] == 1 and a["date"] == mon) for a in res.assignments)
    assert res.stats["shortfall_total"] == 1


def test_skill_hard_constraint() -> None:
    ws = date(2026, 1, 5)
    mon = ws
    employees = [_emp(1, skills=frozenset())]  # no skill
    templates = [_tmpl(10, skill=99)]
    demand = [_demand(mon, n=1)]
    res = _solve(ws=ws, employees=employees, templates=templates, demand=demand)
    assert all(a["employee_id"] != 1 for a in res.assignments)
    assert res.stats["shortfall_total"] == 1


def test_one_shift_per_day() -> None:
    ws = date(2026, 1, 5)
    mon = ws
    employees = [_emp(1)]
    templates = [_tmpl(10, block=1), _tmpl(11, block=2, start=13 * 60)]
    # demand two shifts same day but employee can do only one
    demand = [_demand(mon, block=1, n=1), _demand(mon, block=2, n=1)]
    res = _solve(ws=ws, employees=employees, templates=templates, demand=demand)
    emp_mon = [a for a in res.assignments if a["employee_id"] == 1 and a["date"] == mon]
    assert len(emp_mon) == 1
    assert res.stats["shortfall_total"] == 1
    opens = [a for a in res.assignments if a["employee_id"] is None and a["date"] == mon]
    assert len(opens) == 1


def test_max_hours_per_week() -> None:
    ws = date(2026, 1, 5)
    days = _days(ws)[:6]  # 6 days
    employees = [_emp(1, contracted=16, maxh=16)]  # 16h = 960 min
    templates = [_tmpl(10, minutes=480)]  # 8h
    demand = [_demand(d, n=1) for d in days]
    res = _solve(ws=ws, employees=employees, templates=templates, demand=demand)
    emp_rows = [a for a in res.assignments if a["employee_id"] == 1]
    total = sum(480 for _ in emp_rows)
    assert total <= 960
    assert len(emp_rows) <= 2


def test_max_consecutive_days() -> None:
    ws = date(2026, 1, 5)
    days = _days(ws)
    employees = [_emp(1, contracted=56, maxh=56)]
    templates = [_tmpl(10, minutes=480)]
    demand = [_demand(d, n=1) for d in days]
    res = _solve(
        ws=ws, employees=employees, templates=templates, demand=demand, max_consecutive_days=5
    )
    worked = [False] * 7
    for a in res.assignments:
        if a["employee_id"] == 1:
            worked[(a["date"] - ws).days] = True
    for i in range(0, 2):  # windows of 6
        assert sum(1 for v in worked[i : i + 6] if v) <= 5


def test_shortfall_becomes_open_shifts() -> None:
    ws = date(2026, 1, 5)
    mon = ws
    employees = [_emp(1)]
    templates = [_tmpl(10)]
    demand = [_demand(mon, n=3)]  # need 3, have 1
    res = _solve(ws=ws, employees=employees, templates=templates, demand=demand)
    assert res.stats["shortfall_total"] >= 2
    opens = [a for a in res.assignments if a["employee_id"] is None and a["date"] == mon]
    assert len(opens) >= 2
    # should be a successful feasible solve (not hard error)
    assert res.infeasible is False


def test_locked_row_preserved() -> None:
    ws = date(2026, 1, 5)
    mon = ws
    employees = [_emp(1), _emp(2)]
    templates = [_tmpl(10)]
    demand = [_demand(mon, n=1)]
    locked = [LockedAssignment(employee_id=2, shift_template_id=10, date=mon, source="manual")]
    res = _solve(ws=ws, employees=employees, templates=templates, demand=demand, locked=locked)
    # locked assignment for emp2 must be present
    assert any(
        a["employee_id"] == 2
        and a["date"] == mon
        and a["shift_template_id"] == 10
        and a["locked"] is True
        for a in res.assignments
    )
    # no employee may be assigned twice on same day
    for d in _days(ws):
        for e in employees:
            assert (
                len([a for a in res.assignments if a["employee_id"] == e.id and a["date"] == d])
                <= 1
            )

def test_partial_time_off_blocks_overlapping_shift_only() -> None:
    ws = date(2026, 1, 5)  # Monday
    mon = ws
    employees = [_emp(1), _emp(2)]
    am_tmpl = _tmpl(10, start=8 * 60, minutes=240)  # 08:00-12:00 overlaps AM
    pm_tmpl = _tmpl(11, start=13 * 60, minutes=240)  # 13:00-17:00 overlaps PM
    demand = [_demand(mon, n=2)]
    # Emp 1 has AM off (blocks morning) but can work PM; emp 2 has PM off.
    res = _solve(
        ws=ws,
        employees=employees,
        templates=[am_tmpl, pm_tmpl],
        demand=demand,
        approved_time_off={1: {mon: PartialDay.AM}, 2: {mon: PartialDay.PM}},
    )
    assert res.infeasible is False
    emp1 = [a for a in res.assignments if a["employee_id"] == 1 and a["date"] == mon]
    emp2 = [a for a in res.assignments if a["employee_id"] == 2 and a["date"] == mon]
    assert len(emp1) == 1
    assert emp1[0]["shift_template_id"] == 11  # AM off => only PM shift allowed
    assert len(emp2) == 1
    assert emp2[0]["shift_template_id"] == 10  # PM off => only AM shift allowed
    assert res.stats["shortfall_total"] == 0
