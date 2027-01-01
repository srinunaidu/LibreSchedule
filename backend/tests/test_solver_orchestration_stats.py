# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from libreschedule.services.solver import _aggregate_site_week_stats


def test_aggregate_stats_rollup() -> None:
    team_results = [
        {
            "team_id": 1,
            "status": "succeeded",
            "assigned_count": 5,
            "open_shift_count": 1,
            "shortfall_total": 2,
            "fallback": False,
            "stability_pct": 80.0,
            "fairness_spread": {"weekends": 1.0, "total_hours": 3.0},
        },
        {
            "team_id": 2,
            "status": "succeeded",
            "assigned_count": 3,
            "open_shift_count": 0,
            "shortfall_total": 0,
            "fallback": True,
            "stability_pct": 100.0,
            "fairness_spread": {"weekends": 0.0},
        },
        {"team_id": 3, "status": "failed", "error": "boom"},
    ]
    agg = _aggregate_site_week_stats(team_results=team_results, teams_total=3, wall_time_s=1.23)
    assert agg["teams_total"] == 3
    assert agg["teams_succeeded"] == 2
    assert agg["teams_failed"] == 1
    assert agg["teams_cancelled"] == 0
    assert agg["shortfall_total"] == 2
    assert agg["assigned_count"] == 8
    assert agg["open_shift_count"] == 1
    assert agg["fallback"] is True
    assert agg["fallback_count"] == 1
    assert agg["stability_pct"] == 90.0
    assert agg["fairness_spread"]["teams_with_spread"] == 2
    assert agg["fairness_spread"]["mean_max_spread"] == 1.5
    assert agg["wall_time_s"] == 1.23
    assert len(agg["team_results"]) == 3


def test_aggregate_stats_empty() -> None:
    agg = _aggregate_site_week_stats(team_results=[], teams_total=0, wall_time_s=0.0)
    assert agg["teams_total"] == 0
    assert agg["shortfall_total"] == 0
    assert agg["stability_pct"] is None
    assert agg["fallback"] is False
