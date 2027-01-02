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


def test_seasonal_weekly_mean_deterministic_and_shape() -> None:
    key = SeriesKey(team_id=1, job_role_id=2, shift_block_id=3)
    hist = _hist(date(2025, 12, 1), 60)
    a = forecast_series(
        key=key,
        history=hist,
        horizon_start=date(2026, 2, 1),
        horizon_end=date(2026, 2, 14),
        model_id="seasonal_weekly_mean",
    )
    b = forecast_series(
        key=key,
        history=hist,
        horizon_start=date(2026, 2, 1),
        horizon_end=date(2026, 2, 14),
        model_id="seasonal_weekly_mean",
    )
    assert a == b
    assert len(a.points) == 14
    for p in a.points:
        assert p.required_headcount >= 0
        assert p.p10 >= 0
        assert p.p90 >= p.p10
        assert p.method in {"dow_trend", "dow_median"}
    assert len(a.evaluations) > 0


def test_ema_trend_deterministic_and_shape() -> None:
    key = SeriesKey(team_id=1, job_role_id=2, shift_block_id=3)
    hist = _hist(date(2025, 12, 1), 60)
    a = forecast_series(
        key=key,
        history=hist,
        horizon_start=date(2026, 2, 1),
        horizon_end=date(2026, 2, 14),
        model_id="ema_trend",
    )
    b = forecast_series(
        key=key,
        history=hist,
        horizon_start=date(2026, 2, 1),
        horizon_end=date(2026, 2, 14),
        model_id="ema_trend",
    )
    assert a == b
    assert len(a.points) == 14
    for p in a.points:
        assert p.required_headcount >= 0
        assert p.p10 >= 0
        assert p.p90 >= p.p10
    assert len(a.evaluations) > 0


def test_new_models_sparse_fallback() -> None:
    key = SeriesKey(team_id=1, job_role_id=2, shift_block_id=3)
    hist = _hist(date(2026, 1, 1), 3, base=4)
    for model_id in ("seasonal_weekly_mean", "ema_trend"):
        res = forecast_series(
            key=key,
            history=hist,
            horizon_start=date(2026, 1, 10),
            horizon_end=date(2026, 1, 12),
            model_id=model_id,
        )
        assert res.method == "dow_median"
        assert all(p.required_headcount == 4 for p in res.points)
        assert all(p.p10 >= 0 and p.p90 >= p.p10 for p in res.points)


def test_new_models_holiday_heavy_series_deterministic() -> None:
    # holiday-heavy: many zeros interleaved
    key = SeriesKey(team_id=1, job_role_id=2, shift_block_id=3)
    hist = []
    for i in range(90):
        d = date(2025, 11, 1) + timedelta(days=i)
        v = 0 if d.weekday() in (5, 6) else (3 if i % 10 == 0 else 6)
        hist.append(HistoryPoint(day=d, value=v))
    for model_id in ("seasonal_weekly_mean", "ema_trend", "dow_median_trend"):
        a = forecast_series(
            key=key,
            history=hist,
            horizon_start=date(2026, 2, 1),
            horizon_end=date(2026, 2, 14),
            model_id=model_id,
        )
        b = forecast_series(
            key=key,
            history=hist,
            horizon_start=date(2026, 2, 1),
            horizon_end=date(2026, 2, 14),
            model_id=model_id,
        )
        assert a == b
        assert all(p.required_headcount >= 0 for p in a.points)
        assert all(p.p90 >= p.p10 >= 0 for p in a.points)
