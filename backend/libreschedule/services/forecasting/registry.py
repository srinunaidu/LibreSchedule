# SPDX-License-Identifier: Apache-2.0
"""Forecast model registry (V06-S3, extended V06-S4)."""

from __future__ import annotations

from libreschedule.errors import ProblemError
from libreschedule.services.forecast_engine import ENGINE_VERSION
from libreschedule.services.forecasting.base import ForecastModelSpec

# Canonical default model. Keeps existing B15 deterministic engine behavior.
DOW_MEDIAN_TREND = ForecastModelSpec(
    model_id="dow_median_trend",
    name="Day-of-week median + damped trend",
    description=(
        "Deterministic baseline: day-of-week median with damped weekly trend; "
        "falls back to 7-day moving average on sparse history. Produces p10/p90."
    ),
    min_history=8,
    supports_intervals=False,
    supports_p10_p90=True,
    engine_version=ENGINE_VERSION,
    # Legacy method names accepted as aliases for this model.
    aliases=("dow_trend", "dow_median"),
)

SEASONAL_WEEKLY_MEAN = ForecastModelSpec(
    model_id="seasonal_weekly_mean",
    name="Seasonal weekly mean",
    description=(
        "Same-weekday mean over a fixed lookback window (deterministic). "
        "Falls back to 7-day moving average on sparse history. Produces p10/p90."
    ),
    min_history=8,
    supports_intervals=False,
    supports_p10_p90=True,
    engine_version=ENGINE_VERSION,
)

EMA_TREND = ForecastModelSpec(
    model_id="ema_trend",
    name="EMA + weekday factor",
    description=(
        "Deterministic exponential moving average level adjusted by weekday factors. "
        "Falls back to 7-day moving average on sparse history. Produces p10/p90."
    ),
    min_history=8,
    supports_intervals=False,
    supports_p10_p90=True,
    engine_version=ENGINE_VERSION,
)

_MODELS: tuple[ForecastModelSpec, ...] = (DOW_MEDIAN_TREND, SEASONAL_WEEKLY_MEAN, EMA_TREND)

_BY_ID: dict[str, ForecastModelSpec] = {}
for _m in _MODELS:
    _BY_ID[_m.model_id] = _m
    for _a in _m.aliases:
        _BY_ID[_a] = _m


def list_models() -> list[ForecastModelSpec]:
    """Return registered models in stable order (canonical entries only)."""
    return list(_MODELS)


def get_model(model_id: str) -> ForecastModelSpec | None:
    return _BY_ID.get(model_id)


def resolve_model_id(model_id: str) -> str:
    """Return canonical model_id or raise 422 unknown_forecast_model."""
    spec = _BY_ID.get(model_id)
    if spec is None:
        known = [m.model_id for m in _MODELS]
        raise ProblemError(
            status=422,
            code="unknown_forecast_model",
            detail=f"Unknown forecast model '{model_id}'.",
            errors=[
                {
                    "field": "model_id",
                    "code": "unknown_forecast_model",
                    "message": f"Allowed: {', '.join(known)}",
                }
            ],
        )
    return spec.model_id


def default_model_id() -> str:
    return DOW_MEDIAN_TREND.model_id
