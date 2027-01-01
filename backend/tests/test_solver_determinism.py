# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from datetime import date

from libreschedule.services.solver import (
    DemandInput,
    EmpInput,
    TmplInput,
    _stable_seed,
    solve_team_week_core,
)


def _emp(eid: int, *, role: int = 1, contracted: float = 40, maxh: float = 40) -> EmpInput:
    return EmpInput(
        id=eid,
        team_id=1,
        site_id=1,
        job_role_id=role,
        contracted_hours_per_week=contracted,
        max_hours_per_week=maxh,
        skill_ids=frozenset(),
        active=True,
    )


def _tmpl(tid: int, *, block: int = 1, minutes: int = 480, evening: bool = False) -> TmplInput:
    return TmplInput(
        id=tid,
        site_id=1,
        shift_block_id=block,
        required_skill_id=None,
        paid_minutes=minutes,
        is_evening_night=evening,
        start_min=9 * 60,
        end_min=9 * 60 + minutes,
    )


def _demand(d: date, *, block: int = 1, role: int = 1, n: int = 1) -> DemandInput:
    return DemandInput(date=d, shift_block_id=block, job_role_id=role, required_headcount=n)


def test_stable_seed_deterministic() -> None:
    ws = date(2026, 1, 5)  # Monday
    a = _stable_seed(site_id=1, team_id=2, week_start=ws)
    b = _stable_seed(site_id=1, team_id=2, week_start=ws)
    assert a == b
    c = _stable_seed(site_id=1, team_id=3, week_start=ws)
    assert a != c


def test_same_inputs_same_assignments() -> None:
    ws = date(2026, 1, 5)
    days = [date(2026, 1, d) for d in range(5, 10)]  # Mon-Fri
    employees = [_emp(1), _emp(2)]
    templates = [_tmpl(10)]
    demand = [_demand(d, n=1) for d in days]

    kwargs = dict(
        site_id=1,
        team_id=1,
        week_start=ws,
        employees=employees,
        templates=templates,
        demand=demand,
        availability_rules={},
        availability_overrides={},
        approved_time_off={},
        pattern_by_emp={
            1: {
                d: "no_pattern"
                for d in [ws + __import__("datetime").timedelta(days=i) for i in range(7)]
            },
            2: {
                d: "no_pattern"
                for d in [ws + __import__("datetime").timedelta(days=i) for i in range(7)]
            },
        },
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
        seed=_stable_seed(site_id=1, team_id=1, week_start=ws),
        relax_pattern=False,
    )
    r1 = solve_team_week_core(**kwargs)
    r2 = solve_team_week_core(**kwargs)
    assert r1.fallback is False
    assert r2.fallback is False
    norm1 = [
        (a["employee_id"], a["shift_template_id"], a["date"].isoformat(), a["source"], a["locked"])
        for a in r1.assignments
    ]
    norm2 = [
        (a["employee_id"], a["shift_template_id"], a["date"].isoformat(), a["source"], a["locked"])
        for a in r2.assignments
    ]
    assert norm1 == norm2
    assert r1.stats["objective_value"] == r2.stats["objective_value"]
