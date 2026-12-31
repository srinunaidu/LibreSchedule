# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from datetime import date, timedelta

from libreschedule.services.forecast_engine import HistoryPoint, SeriesKey, forecast_series


def _hist(start: date, days: int, base: int = 5) -> list[HistoryPoint]:
    # weekly pattern: Mon higher, Sun lower
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        v = base + (2 if d.weekday() == 0 else 0) - (1 if d.weekday() == 6 else 0)
        out.append(HistoryPoint(day=d, value=max(0, v)))
    return out


def test_engine_deterministic_same_inputs() -> None:
    key = SeriesKey(team_id=1, job_role_id=2, shift_block_id=3)
    hist = _hist(date(2025, 12, 1), 60)
    a = forecast_series(
        key=key, history=hist, horizon_start=date(2026, 2, 1), horizon_end=date(2026, 2, 14)
    )
    b = forecast_series(
        key=key, history=hist, horizon_start=date(2026, 2, 1), horizon_end=date(2026, 2, 14)
    )
    assert a == b
    assert [p.required_headcount for p in a.points] == [p.required_headcount for p in b.points]
    assert a.method in {"dow_trend", "dow_median"}


def test_engine_non_negative_and_interval() -> None:
    key = SeriesKey(team_id=1, job_role_id=2, shift_block_id=3)
    hist = _hist(date(2025, 12, 1), 10, base=0)
    res = forecast_series(
        key=key, history=hist, horizon_start=date(2026, 1, 1), horizon_end=date(2026, 1, 7)
    )
    assert len(res.points) == 7
    for p in res.points:
        assert p.required_headcount >= 0
        assert p.p10 >= 0
        assert p.p90 >= p.p10


def test_engine_sparse_fallback() -> None:
    key = SeriesKey(team_id=1, job_role_id=2, shift_block_id=3)
    hist = _hist(date(2026, 1, 1), 3, base=4)
    res = forecast_series(
        key=key, history=hist, horizon_start=date(2026, 1, 10), horizon_end=date(2026, 1, 12)
    )
    assert res.method == "dow_median"
    assert all(p.method == "dow_median" for p in res.points)
    # 7-day moving average fallback: mean of last 7 (or fewer) history values
    assert all(p.required_headcount == 4 for p in res.points)


def test_engine_backtest_produces_evaluations() -> None:
    key = SeriesKey(team_id=1, job_role_id=2, shift_block_id=3)
    hist = _hist(date(2025, 11, 1), 120, base=6)
    res = forecast_series(
        key=key, history=hist, horizon_start=date(2026, 3, 1), horizon_end=date(2026, 3, 7)
    )
    # should have evals for last 28 days where actuals exist
    assert len(res.evaluations) > 0
    assert len(res.evaluations) <= 28
    for e in res.evaluations:
        assert e.abs_error >= 0
