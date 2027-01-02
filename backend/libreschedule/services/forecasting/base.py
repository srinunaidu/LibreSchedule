# SPDX-License-Identifier: Apache-2.0
"""Forecast model registry types (V06-S3)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ForecastModelSpec:
    """Registered deterministic forecast model."""

    model_id: str
    name: str
    description: str
    min_history: int
    supports_intervals: bool
    supports_p10_p90: bool
    engine_version: str
    # Legacy method names accepted as aliases for this model.
    aliases: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "model_id": self.model_id,
            "name": self.name,
            "description": self.description,
            "min_history": self.min_history,
            "supports_intervals": self.supports_intervals,
            "supports_p10_p90": self.supports_p10_p90,
            "engine_version": self.engine_version,
        }
