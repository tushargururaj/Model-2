"""Regional cyclone/storm disturbance context and post-storm canopy retention estimator."""

from __future__ import annotations

from typing import Any

import numpy as np

REGIONAL_STORM_EVENTS = [
    {
        "event_id": "NIVAR-2020",
        "label": "Cyclone Nivar (Nov 2020)",
        "quarter": "2020-10",
        "post_quarter": "2021-01",
        "recovery_quarter": "2021-10",
        "context": "Historical storm impact window (landfall near Puducherry/Pichavaram, Nov 2020).",
    },
    {
        "event_id": "MANDOUS-2022",
        "label": "Cyclone Mandous (Dec 2022)",
        "quarter": "2022-10",
        "post_quarter": "2023-01",
        "recovery_quarter": "2023-10",
        "context": "Historical storm impact window (coastal wind/surge across Tamil Nadu, Dec 2022).",
    },
    {
        "event_id": "MICHAUNG-2023",
        "label": "Cyclone Michaung (Dec 2023)",
        "quarter": "2023-10",
        "post_quarter": "2024-01",
        "recovery_quarter": "2024-10",
        "context": "Historical storm impact window (heavy coastal rainfall & tidal surge, Dec 2023).",
    },
]


def _nearest_observation(
    time_series: list[dict[str, Any]],
    target_ym: str,
    direction: str = "before",
) -> float | None:
    """Pick closest real observation on/before or on/after target YYYY-MM."""
    if not time_series:
        return None
    if direction == "before":
        candidates = [pt for pt in time_series if str(pt["date"])[:7] <= target_ym]
        return float(candidates[-1]["claim_ndvi"]) if candidates else None
    candidates = [pt for pt in time_series if str(pt["date"])[:7] >= target_ym]
    return float(candidates[0]["claim_ndvi"]) if candidates else None


def evaluate_disturbance_recovery(
    claim: dict[str, Any],
    time_series: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Estimate post-storm canopy retention/survival range strictly from real plot NDVI observations."""
    if not time_series:
        return None
    planting_ym = claim["claimed_planting_date"][:7]

    applicable = [ev for ev in REGIONAL_STORM_EVENTS if ev["quarter"] >= planting_ym]
    target_ev = applicable[-1] if applicable else REGIONAL_STORM_EVENTS[1]

    pre_ndvi = _nearest_observation(time_series, target_ev["quarter"], direction="before")
    post_ndvi = _nearest_observation(time_series, target_ev["post_quarter"], direction="after")
    rec_ndvi = _nearest_observation(time_series, target_ev["recovery_quarter"], direction="after")

    if pre_ndvi is None or post_ndvi is None:
        return None
    if rec_ndvi is None:
        rec_ndvi = post_ndvi

    immediate_drop = round(post_ndvi - pre_ndvi, 4)
    if abs(immediate_drop) < 0.005:
        immediate_drop = 0.0
    recovery_slope = round(rec_ndvi - post_ndvi, 4)
    if abs(recovery_slope) < 0.005:
        recovery_slope = 0.0

    if pre_ndvi <= 0.16:
        low_pct, high_pct = 42, 60
    else:
        ratio = float(np.clip(rec_ndvi / max(pre_ndvi, 0.05), 0.35, 1.05))
        center = int(round(ratio * 78.0))
        low_pct = max(30, min(85, center - 7))
        high_pct = max(low_pct + 8, min(96, center + 7))

    return {
        "events": REGIONAL_STORM_EVENTS,
        "evaluated_event": target_ev["label"],
        "pre_storm_ndvi": round(pre_ndvi, 4),
        "post_storm_ndvi": round(post_ndvi, 4),
        "immediate_drop": immediate_drop,
        "recovery_slope_per_year": recovery_slope,
        "survival_pct_low": low_pct,
        "survival_pct_high": high_pct,
        "data_origin": "Inferred",
    }
