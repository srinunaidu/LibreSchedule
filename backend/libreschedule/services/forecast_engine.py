# SPDX-License-Identifier: Apache-2.0
"""Deterministic forecasting engine (B15, AD-14).

Pure, numpy-based. No DB, no randomness. Stable ordering + fixed math =>
identical inputs produce identical outputs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

ENGINE_VERSION = "b15-dow-trend-v1"
DAMP_PHI = 0.9
BACKTEST_DAYS = 28
MIN_POINTS_FOR_TREND = 8


@dataclass(frozen=True)
class SeriesKey:
    team_id: int
    job_role_id: int
    shift_block_id: int


@dataclass(frozen=True)
class HistoryPoint:
    day: date
    value: int


@dataclass(frozen=True)
class ForecastPoint:
    day: date
    required_headcount: int
    p10: float
    p90: float
    method: str  # dow_trend | dow_median


@dataclass(frozen=True)
class EvalPoint:
    day: date
    predicted: float
    actual: int
    abs_error: float


@dataclass(frozen=True)
class SeriesForecast:
    key: SeriesKey
    points: list[ForecastPoint]
    evaluations: list[EvalPoint]
    method: str


def _dow_medians(values_by_dow: dict[int, list[float]]) -> dict[int, float]:
    out: dict[int, float] = {}
    for dow in range(7):
        vals = values_by_dow.get(dow, [])
        if vals:
            # last 8 same weekdays
            arr = np.asarray(vals[-8:], dtype=np.float64)
            out[dow] = float(np.median(arr))
        else:
            out[dow] = float("nan")
    return out


def _moving_average(values: list[float], window: int = 7) -> float:
    """7-day (last N points) moving average fallback."""
    if not values:
        return 0.0
    tail = np.asarray(values[-window:], dtype=np.float64)
    return float(np.mean(tail))


def _weekly_means(points: list[HistoryPoint]) -> tuple[np.ndarray, np.ndarray]:
    if not points:
        return np.array([], dtype=np.float64), np.array([], dtype=np.float64)
    # week index relative to first point's ISO week start
    base = points[0].day - timedelta(days=points[0].day.weekday())
    buckets: dict[int, list[float]] = {}
    for p in points:
        wk = ((p.day - base).days) // 7
        buckets.setdefault(wk, []).append(float(p.value))
    weeks = np.array(sorted(buckets.keys()), dtype=np.float64)
    means = np.array([float(np.mean(buckets[int(w)])) for w in weeks], dtype=np.float64)
    return weeks, means


def _damped_trend(weeks: np.ndarray, means: np.ndarray) -> tuple[float, float]:
    # returns (level, trend_per_week) with damping phi applied at prediction time
    if len(means) == 0:
        return 0.0, 0.0
    if len(means) == 1:
        return float(means[0]), 0.0
    # simple linear fit on weekly means for stability/determinism
    x = weeks - weeks.mean()
    y = means
    denom = float(np.dot(x, x))
    slope = 0.0 if denom == 0.0 else float(np.dot(x, y) / denom)
    level = float(y[-1])
    return level, slope


def _predict_one(
    *,
    day: date,
    horizon_start: date,
    dow_meds: dict[int, float],
    overall_median: float,
    level: float,
    slope: float,
    method: str,
) -> float:
    dow = day.weekday()
    base = dow_meds.get(dow, float("nan"))
    if not np.isfinite(base):
        base = overall_median
    if not np.isfinite(base):
        base = 0.0
    if method == "dow_median" or (level == 0.0 and slope == 0.0):
        return max(0.0, float(base))
    # trend step in weeks from last-history anchor approximated by horizon start offset.
    # Use days from horizon_start as step reference; caller passes level anchored at last week mean.
    step_weeks = ((day - horizon_start).days) / 7.0
    # damped trend: level + slope * phi * (1-phi^h)/(1-phi) approx; for simplicity use damped linear
    # with phi applied per week step: trend contribution = slope * sum_{i=1..h} phi^i
    h = max(0.0, step_weeks)
    # geometric damped sum
    trend = (
        0.0
        if h == 0.0
        else slope * DAMP_PHI * (1.0 - (DAMP_PHI**h)) / (1.0 - DAMP_PHI)
    )
    # scale by weekday factor relative to overall median
    factor = (base / overall_median) if overall_median > 0 else 1.0
    pred = (level + trend) * factor
    # blend with dow baseline for stability
    pred = 0.7 * pred + 0.3 * base
    return max(0.0, float(pred))


def _compute_residual_quantiles(residuals: list[float]) -> tuple[float, float]:
    if not residuals:
        return 0.0, 0.0
    arr = np.asarray(residuals, dtype=np.float64)
    p10 = float(np.quantile(arr, 0.10, method="linear"))
    p90 = float(np.quantile(arr, 0.90, method="linear"))
    # ensure interval makes sense
    if p10 > p90:
        p10, p90 = p90, p10
    return p10, p90


def forecast_series(
    *,
    key: SeriesKey,
    history: list[HistoryPoint],
    horizon_start: date,
    horizon_end: date,
) -> SeriesForecast:
    """Forecast one series deterministically.

    history should contain actuals (sparse missing dates allowed). It is sorted internally.
    Backtest is computed on last BACKTEST_DAYS calendar days ending at horizon_start-1
    where actuals exist.
    """
    hist = sorted(history, key=lambda p: p.day)
    values = np.array([p.value for p in hist], dtype=np.float64)
    overall_median = float(np.median(values)) if len(values) else 0.0

    by_dow: dict[int, list[float]] = {i: [] for i in range(7)}
    for p in hist:
        by_dow[p.day.weekday()].append(float(p.value))
    dow_meds = _dow_medians(by_dow)

    sparse = len(hist) < MIN_POINTS_FOR_TREND
    fallback_ma = _moving_average([float(p.value) for p in hist], window=7)
    if sparse:
        # 7-day moving average fallback (AC-B15-2), marked as fallback.
        method = "dow_median"
        level = fallback_ma
        slope = 0.0
    else:
        method = "dow_trend"
        weeks, means = _weekly_means(hist)
        level, slope = _damped_trend(weeks, means)
        # if trend is degenerate, still dow_trend but slope 0
        if not np.isfinite(level):
            level = overall_median
        if not np.isfinite(slope):
            slope = 0.0

    # residuals for interval: backfit on history points using same model (no leakage beyond history)
    residuals: list[float] = []
    for p in hist:
        if sparse:
            # fallback baseline: 7-day moving average over history up to this point
            prior_values = [float(h.value) for h in hist if h.day <= p.day]
            base = _moving_average(prior_values, window=7)
        else:
            pred = _predict_one(
                day=p.day,
                horizon_start=p.day,  # anchor at point's own day for backfit baseline
                dow_meds=dow_meds,
                overall_median=overall_median,
                level=float(np.median(values[max(0, len(values) - 28) :])),
                slope=slope,
                method=method,
            )
            # simpler/deterministic residual: actual - dow median baseline
            base = dow_meds.get(p.day.weekday(), overall_median)
            if not np.isfinite(base):
                base = overall_median
        residuals.append(float(p.value) - float(base))

    q10, q90 = _compute_residual_quantiles(residuals)

    # forecast horizon
    points: list[ForecastPoint] = []
    d = horizon_start
    while d <= horizon_end:
        if sparse:
            pred = fallback_ma
        else:
            pred = _predict_one(
                day=d,
                horizon_start=horizon_start,
                dow_meds=dow_meds,
                overall_median=overall_median,
                level=level,
                slope=slope,
                method=method,
            )
        p10 = max(0.0, pred + q10)
        p90 = max(0.0, pred + q90)
        # ensure ordering
        if p10 > p90:
            p10, p90 = p90, p10
        # required_headcount is non-negative int (rounded)
        req = int(max(0, round(pred)))
        # keep p10/p90 consistent around req but non-negative
        p10 = min(p10, float(req)) if pred >= 0 else p10
        p90 = max(p90, float(req))
        if p10 > p90:
            p10 = p90
        points.append(
            ForecastPoint(
                day=d,
                required_headcount=req,
                p10=round(float(p10), 6),
                p90=round(float(p90), 6),
                method=method,
            )
        )
        d += timedelta(days=1)

    # backtest: last 28 calendar days ending at horizon_start-1 where actuals exist
    eval_start = horizon_start - timedelta(days=BACKTEST_DAYS)
    eval_end = horizon_start - timedelta(days=1)
    evals: list[EvalPoint] = []
    # To avoid leakage, compute backtest prediction using history strictly before eval day.
    # For determinism and simplicity, use expanding-window one-step baseline per day.
    # We precompute prefix arrays by date.
    for p in hist:
        if p.day < eval_start or p.day > eval_end:
            continue
        # history before p.day
        prior = [h for h in hist if h.day < p.day]
        if not prior:
            continue
        prior_sparse = len(prior) < MIN_POINTS_FOR_TREND
        if prior_sparse:
            pred = _moving_average([float(x.value) for x in prior], window=7)
        else:
            prior_vals = np.array([x.value for x in prior], dtype=np.float64)
            prior_overall = float(np.median(prior_vals)) if len(prior_vals) else 0.0
            prior_by_dow: dict[int, list[float]] = {i: [] for i in range(7)}
            for h in prior:
                prior_by_dow[h.day.weekday()].append(float(h.value))
            prior_dow_meds = _dow_medians(prior_by_dow)
            w, m = _weekly_means(prior)
            prior_level, prior_slope = _damped_trend(w, m)
            pred = _predict_one(
                day=p.day,
                horizon_start=p.day,
                dow_meds=prior_dow_meds,
                overall_median=prior_overall,
                level=prior_level,
                slope=prior_slope,
                method="dow_trend",
            )
        abs_err = abs(float(pred) - float(p.value))
        evals.append(
            EvalPoint(
                day=p.day,
                predicted=round(float(pred), 6),
                actual=int(p.value),
                abs_error=round(abs_err, 6),
            )
        )

    return SeriesForecast(key=key, points=points, evaluations=evals, method=method)
