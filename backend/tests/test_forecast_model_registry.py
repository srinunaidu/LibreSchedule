# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from libreschedule.errors import ProblemError
from libreschedule.services.forecasting import resolve_effective_model
from libreschedule.services.forecasting.registry import (
    default_model_id,
    get_model,
    list_models,
    resolve_model_id,
)
from libreschedule.services.settings import default_for, validate_value


def test_registry_lists_default_model() -> None:
    models = list_models()
    ids = [m.model_id for m in models]
    assert "dow_median_trend" in ids
    assert "seasonal_weekly_mean" in ids
    assert "ema_trend" in ids
    m = get_model("dow_median_trend")
    assert m is not None
    assert m.supports_p10_p90 is True
    assert m.supports_intervals is False
    assert m.min_history >= 0
    assert m.engine_version
    for mid in ("seasonal_weekly_mean", "ema_trend"):
        spec = get_model(mid)
        assert spec is not None
        assert spec.supports_p10_p90 is True
        assert spec.min_history >= 0


def test_unknown_model_rejected() -> None:
    with pytest.raises(ProblemError) as exc:
        resolve_model_id("nope-model")
    err = exc.value
    assert err.status == 422
    assert err.code == "unknown_forecast_model"


def test_legacy_aliases_resolve_to_canonical() -> None:
    assert resolve_model_id("dow_trend") == "dow_median_trend"
    assert resolve_model_id("dow_median") == "dow_median_trend"
    assert default_model_id() == "dow_median_trend"


def test_model_selection_settings_schema_defaults_and_validation() -> None:
    d = default_for("forecast.model_selection")
    assert d["global_model_id"] == "dow_median_trend"
    assert d["sites"] == {}
    assert d["teams"] == {}

    v = validate_value(
        "forecast.model_selection",
        {
            "global_model_id": "dow_trend",
            "sites": {"1": "dow_median_trend"},
            "teams": {"2": "dow_median"},
        },
    )
    # aliases normalized to canonical
    assert v["global_model_id"] == "dow_median_trend"
    assert v["sites"] == {"1": "dow_median_trend"}
    assert v["teams"] == {"2": "dow_median_trend"}

    with pytest.raises(ProblemError) as exc:
        validate_value(
            "forecast.model_selection",
            {"global_model_id": "bad", "sites": {}, "teams": {}},
        )
    assert exc.value.code == "unknown_forecast_model"

    with pytest.raises(ProblemError):
        validate_value(
            "forecast.model_selection",
            {
                "global_model_id": "dow_median_trend",
                "sites": {"x": "dow_median_trend"},
                "teams": {},
            },
        )


class _FakeDB:
    def __init__(self, rows: dict[str, object]):
        self.rows = rows

    def get(self, _model: object, key: str) -> object:
        return self.rows.get(key)


def _setting(value: dict[str, Any]) -> object:
    return SimpleNamespace(value=value)


def test_effective_model_precedence() -> None:
    db: Any = _FakeDB(
        {
            "forecast.model_selection": _setting(
                {
                    "global_model_id": "dow_median_trend",
                    "sites": {"10": "dow_median_trend"},
                    "teams": {"20": "dow_median_trend"},
                }
            ),
            "forecast.defaults": _setting({"horizon_weeks": 4, "method": "dow_trend"}),
        }
    )
    # run override wins
    mid, scope = resolve_effective_model(db, model_id_override="dow_trend", site_id=10, team_id=20)
    assert mid == "dow_median_trend"
    assert scope == "run_override"

    # team > site > global
    mid, scope = resolve_effective_model(db, model_id_override=None, site_id=10, team_id=20)
    assert mid == "dow_median_trend"
    assert scope == "team:20"

    mid, scope = resolve_effective_model(db, model_id_override=None, site_id=10, team_id=None)
    assert mid == "dow_median_trend"
    assert scope == "site:10"

    mid, scope = resolve_effective_model(db, model_id_override=None, site_id=None, team_id=None)
    assert mid == "dow_median_trend"
    assert scope == "global"


def test_effective_model_legacy_fallback() -> None:
    # no selection row -> falls back to forecast.defaults.method
    db: Any = _FakeDB({"forecast.defaults": _setting({"horizon_weeks": 4, "method": "dow_median"})})
    mid, scope = resolve_effective_model(db, model_id_override=None, site_id=None, team_id=None)
    assert mid == "dow_median_trend"  # alias normalized
    assert scope in {"global", "global_legacy_default"}
