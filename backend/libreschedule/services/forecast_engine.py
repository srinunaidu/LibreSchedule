# SPDX-License-Identifier: Apache-2.0
"""Deterministic forecasting engine (B15, AD-14; extended V06-S4).

Pure, numpy-based. No DB, no randomness. Stable ordering + fixed math =>
identical inputs produce identical outputs.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

ENGINE_VERSION = "b15-dow-trend-v1"
DAMP_PHI = 0.9
BACKTEST_DAYS = 28
MIN_POINTS_FOR_TREND = 8
SEASONAL_LOOKBACK_WEEKS = 8
EMA_ALPHA = 0.35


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


def _dow_medians(values_by_dow: dict[int, list[float]], *, lookback: int = 8) -> dict[int, float]:
    out: dict[int, float] = {}
    for dow in range(7):
        vals = values_by_dow.get(dow, [])
        if vals:
            arr = np.asarray(vals[-lookback:], dtype=np.float64)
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
    x = weeks - weeks.mean()
    y = means
    denom = float(np.dot(x, x))
    slope = 0.0 if denom == 0.0 else float(np.dot(x, y) / denom)
    level = float(y[-1])
    return level, slope


def _predict_one_dow_trend(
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
    step_weeks = ((day - horizon_start).days) / 7.0
    h = max(0.0, step_weeks)
    trend = 0.0 if h == 0.0 else slope * DAMP_PHI * (1.0 - (DAMP_PHI**h)) / (1.0 - DAMP_PHI)
    factor = (base / overall_median) if overall_median > 0 else 1.0
    pred = (level + trend) * factor
    pred = 0.7 * pred + 0.3 * base
    return max(0.0, float(pred))


def _compute_residual_quantiles(residuals: list[float]) -> tuple[float, float]:
    if not residuals:
        return 0.0, 0.0
    arr = np.asarray(residuals, dtype=np.float64)
    p10 = float(np.quantile(arr, 0.10, method="linear"))
    p90 = float(np.quantile(arr, 0.90, method="linear"))
    if p10 > p90:
        p10, p90 = p90, p10
    return p10, p90


def _build_by_dow(hist: list[HistoryPoint]) -> dict[int, list[float]]:
    by_dow: dict[int, list[float]] = {i: [] for i in range(7)}
    for p in hist:
        by_dow[p.day.weekday()].append(float(p.value))
    return by_dow


def _overall_median(hist: list[HistoryPoint]) -> float:
    values = np.array([p.value for p in hist], dtype=np.float64)
    return float(np.median(values)) if len(values) else 0.0


def _is_sparse(hist: list[HistoryPoint], *, min_points: int = MIN_POINTS_FOR_TREND) -> bool:
    return len(hist) < min_points


def _residuals_dow_trend(
    hist: list[HistoryPoint],
    *,
    dow_meds: dict[int, float],
    overall_median: float,
    sparse: bool,
    slope: float,
) -> list[float]:
    residuals: list[float] = []
    for p in hist:
        if sparse:
            prior_values = [float(h.value) for h in hist if h.day <= p.day]
            base = _moving_average(prior_values, window=7)
        else:
            base = dow_meds.get(p.day.weekday(), overall_median)
            if not np.isfinite(base):
                base = overall_median
        residuals.append(float(p.value) - float(base))
    return residuals


def _backtest(
    hist: list[HistoryPoint],
    *,
    horizon_start: date,
    predict_fn: Callable[[list[HistoryPoint], date], float],
) -> list[EvalPoint]:
    eval_start = horizon_start - timedelta(days=BACKTEST_DAYS)
    eval_end = horizon_start - timedelta(days=1)
    evals: list[EvalPoint] = []
    for p in hist:
        if p.day < eval_start or p.day > eval_end:
            continue
        prior = [h for h in hist if h.day < p.day]
        if not prior:
            continue
        pred = float(predict_fn(prior, p.day))
        abs_err = abs(pred - float(p.value))
        evals.append(
            EvalPoint(
                day=p.day,
                predicted=round(float(pred), 6),
                actual=int(p.value),
                abs_error=round(abs_err, 6),
            )
        )
    return evals


def _forecast_dow_median_trend(
    *, key: SeriesKey, history: list[HistoryPoint], horizon_start: date, horizon_end: date
) -> SeriesForecast:
    """Original B15 model (kept behavior-identical)."""
    hist = sorted(history, key=lambda p: p.day)
    values = np.array([p.value for p in hist], dtype=np.float64)
    overall_median = float(np.median(values)) if len(values) else 0.0
    by_dow = _build_by_dow(hist)
    dow_meds = _dow_medians(by_dow)

    sparse = _is_sparse(hist, min_points=MIN_POINTS_FOR_TREND)
    fallback_ma = _moving_average([float(p.value) for p in hist], window=7)
    if sparse:
        method = "dow_median"
        level = fallback_ma
        slope = 0.0
    else:
        method = "dow_trend"
        weeks, means = _weekly_means(hist)
        level, slope = _damped_trend(weeks, means)
        if not np.isfinite(level):
            level = overall_median
        if not np.isfinite(slope):
            slope = 0.0

    residuals = _residuals_dow_trend(
        hist, dow_meds=dow_meds, overall_median=overall_median, sparse=sparse, slope=slope
    )
    q10, q90 = _compute_residual_quantiles(residuals)

    points: list[ForecastPoint] = []
    d = horizon_start
    while d <= horizon_end:
        if sparse:
            pred = fallback_ma
        else:
            pred = _predict_one_dow_trend(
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
        if p10 > p90:
            p10, p90 = p90, p10
        req = int(max(0, round(pred)))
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

    def _bt_predict(prior: list[HistoryPoint], day: date) -> float:
        prior_sparse = len(prior) < MIN_POINTS_FOR_TREND
        if prior_sparse:
            return _moving_average([float(x.value) for x in prior], window=7)
        prior_vals = np.array([x.value for x in prior], dtype=np.float64)
        prior_overall = float(np.median(prior_vals)) if len(prior_vals) else 0.0
        prior_dow_meds = _dow_medians(_build_by_dow(prior))
        w, m = _weekly_means(prior)
        prior_level, prior_slope = _damped_trend(w, m)
        return _predict_one_dow_trend(
            day=day,
            horizon_start=day,
            dow_meds=prior_dow_meds,
            overall_median=prior_overall,
            level=prior_level,
            slope=prior_slope,
            method="dow_trend",
        )

    evals = _backtest(hist, horizon_start=horizon_start, predict_fn=_bt_predict)
    return SeriesForecast(key=key, points=points, evaluations=evals, method=method)


def _seasonal_weekday_mean(
    values_by_dow: dict[int, list[float]], *, lookback: int = SEASONAL_LOOKBACK_WEEKS
) -> dict[int, float]:
    out: dict[int, float] = {}
    for dow in range(7):
        vals = values_by_dow.get(dow, [])
        if vals:
            arr = np.asarray(vals[-lookback:], dtype=np.float64)
            out[dow] = float(np.mean(arr))
        else:
            out[dow] = float("nan")
    return out


def _forecast_seasonal_weekly_mean(
    *, key: SeriesKey, history: list[HistoryPoint], horizon_start: date, horizon_end: date
) -> SeriesForecast:
    """Same-weekday mean over configurable lookback (deterministic)."""
    hist = sorted(history, key=lambda p: p.day)
    overall = _overall_median(hist)
    by_dow = _build_by_dow(hist)
    dow_means = _seasonal_weekday_mean(by_dow, lookback=SEASONAL_LOOKBACK_WEEKS)
    sparse = _is_sparse(hist, min_points=MIN_POINTS_FOR_TREND)
    fallback_ma = _moving_average([float(p.value) for p in hist], window=7)
    method = "dow_median" if sparse else "dow_trend"  # dow_trend=normal, dow_median=fallback

    # residuals from same baseline
    residuals: list[float] = []
    for p in hist:
        if sparse:
            prior_values = [float(h.value) for h in hist if h.day <= p.day]
            base = _moving_average(prior_values, window=7)
        else:
            base = dow_means.get(p.day.weekday(), overall)
            if not np.isfinite(base):
                base = overall
        residuals.append(float(p.value) - float(base))
    q10, q90 = _compute_residual_quantiles(residuals)

    points: list[ForecastPoint] = []
    d = horizon_start
    while d <= horizon_end:
        if sparse:
            pred = fallback_ma
        else:
            base = dow_means.get(d.weekday(), overall)
            if not np.isfinite(base):
                base = overall
            pred = max(0.0, float(base))
        p10 = max(0.0, pred + q10)
        p90 = max(0.0, pred + q90)
        if p10 > p90:
            p10, p90 = p90, p10
        req = int(max(0, round(pred)))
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

    def _bt_predict(prior: list[HistoryPoint], day: date) -> float:
        if len(prior) < MIN_POINTS_FOR_TREND:
            return _moving_average([float(x.value) for x in prior], window=7)
        prior_overall = _overall_median(prior)
        prior_means = _seasonal_weekday_mean(_build_by_dow(prior), lookback=SEASONAL_LOOKBACK_WEEKS)
        base = prior_means.get(day.weekday(), prior_overall)
        if not np.isfinite(base):
            base = prior_overall
        return max(0.0, float(base))

    evals = _backtest(hist, horizon_start=horizon_start, predict_fn=_bt_predict)
    return SeriesForecast(key=key, points=points, evaluations=evals, method=method)


def _ema(values: list[float], *, alpha: float = EMA_ALPHA) -> float:
    if not values:
        return 0.0
    s = float(values[0])
    for v in values[1:]:
        s = alpha * float(v) + (1.0 - alpha) * s
    return float(s)


def _weekday_factors(values_by_dow: dict[int, list[float]], overall: float) -> dict[int, float]:
    # deterministic factor: weekday mean / overall mean (clamped)
    factors: dict[int, float] = {}
    for dow in range(7):
        vals = values_by_dow.get(dow, [])
        if vals and overall > 0:
            m = float(np.mean(np.asarray(vals[-SEASONAL_LOOKBACK_WEEKS:], dtype=np.float64)))
            factors[dow] = m / overall
        else:
            factors[dow] = 1.0
    return factors


def _forecast_ema_trend(
    *, key: SeriesKey, history: list[HistoryPoint], horizon_start: date, horizon_end: date
) -> SeriesForecast:
    """Deterministic EMA + weekday factor."""
    hist = sorted(history, key=lambda p: p.day)
    overall = _overall_median(hist)
    by_dow = _build_by_dow(hist)
    sparse = _is_sparse(hist, min_points=MIN_POINTS_FOR_TREND)
    fallback_ma = _moving_average([float(p.value) for p in hist], window=7)
    method = "dow_median" if sparse else "dow_trend"

    series_vals = [float(p.value) for p in hist]
    level = _ema(series_vals, alpha=EMA_ALPHA) if series_vals else 0.0
    factors = _weekday_factors(by_dow, overall)

    residuals: list[float] = []
    for p in hist:
        if sparse:
            prior_values = [float(h.value) for h in hist if h.day <= p.day]
            base = _moving_average(prior_values, window=7)
        else:
            base = max(0.0, level * factors.get(p.day.weekday(), 1.0))
        residuals.append(float(p.value) - float(base))
    q10, q90 = _compute_residual_quantiles(residuals)

    points: list[ForecastPoint] = []
    d = horizon_start
    while d <= horizon_end:
        pred = fallback_ma if sparse else max(0.0, level * factors.get(d.weekday(), 1.0))
        p10 = max(0.0, pred + q10)
        p90 = max(0.0, pred + q90)
        if p10 > p90:
            p10, p90 = p90, p10
        req = int(max(0, round(pred)))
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

    def _bt_predict(prior: list[HistoryPoint], day: date) -> float:
        if len(prior) < MIN_POINTS_FOR_TREND:
            return _moving_average([float(x.value) for x in prior], window=7)
        prior_vals = [float(x.value) for x in prior]
        prior_overall = (
            float(np.median(np.asarray(prior_vals, dtype=np.float64))) if prior_vals else 0.0
        )
        prior_level = _ema(prior_vals, alpha=EMA_ALPHA)
        prior_factors = _weekday_factors(_build_by_dow(prior), prior_overall)
        return max(0.0, prior_level * prior_factors.get(day.weekday(), 1.0))

    evals = _backtest(hist, horizon_start=horizon_start, predict_fn=_bt_predict)
    return SeriesForecast(key=key, points=points, evaluations=evals, method=method)


MODEL_DISPATCH = {
    "dow_median_trend": _forecast_dow_median_trend,
    "seasonal_weekly_mean": _forecast_seasonal_weekly_mean,
    "ema_trend": _forecast_ema_trend,
}


def forecast_series(
    *,
    key: SeriesKey,
    history: list[HistoryPoint],
    horizon_start: date,
    horizon_end: date,
    model_id: str = "dow_median_trend",
) -> SeriesForecast:
    """Forecast one series deterministically using the selected model.

    model_id defaults to dow_median_trend for backward compatibility.
    """
    fn = MODEL_DISPATCH.get(model_id)
    if fn is None:
        # defensive: unknown model falls back to default deterministic model
        fn = _forecast_dow_median_trend
    return fn(key=key, history=history, horizon_start=horizon_start, horizon_end=horizon_end)
