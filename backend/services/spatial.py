"""Spatial overlap detection and Global Mangrove Watch (GMW) baseline evaluation."""

from __future__ import annotations

import json
import math
from typing import Any

from shapely import transform as shapely_transform
from shapely.geometry import Polygon, shape

REF_LAT_RAD = math.radians(11.43)
METERS_PER_DEG_LON = 111_320.0 * math.cos(REF_LAT_RAD)
METERS_PER_DEG_LAT = 110_574.0

HIGH_GMW_BASELINE_THRESHOLD_PCT = 40.0


def _to_local_meters(geom: Polygon) -> Polygon:
    """Project a WGS84 geometry to local tangent-plane meters for area calculations."""
    return shapely_transform(
        geom,
        lambda coords: coords * [METERS_PER_DEG_LON, METERS_PER_DEG_LAT],
    )


def get_centroid(geometry_geojson: str | dict[str, Any]) -> list[float]:
    """Return [longitude, latitude] centroid of a GeoJSON polygon."""
    geom_dict = json.loads(geometry_geojson) if isinstance(geometry_geojson, str) else geometry_geojson
    poly = shape(geom_dict)
    c = poly.centroid
    return [round(float(c.x), 4), round(float(c.y), 4)]


def detect_overlaps(claims: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Detect geometric intersections across all claims using Shapely.

    Returns:
        Mapping keyed by `claim_code` with `overlap_ids`, `total_overlap_ha`, and `overlap_details`.
    """
    parsed: list[tuple[str, str, Any, Any]] = []
    results: dict[str, dict[str, Any]] = {}

    for claim in claims:
        code = claim["claim_code"]
        geom_dict = (
            json.loads(claim["geometry_geojson"])
            if isinstance(claim["geometry_geojson"], str)
            else claim["geometry_geojson"]
        )
        poly = shape(geom_dict)
        poly_m = _to_local_meters(poly)
        parsed.append((code, claim["organization_name"], poly, poly_m))
        results[code] = {
            "overlap_ids": [],
            "total_overlap_ha": 0.0,
            "overlap_details": [],
        }

    for i in range(len(parsed)):
        code_a, org_a, poly_a, poly_a_m = parsed[i]
        for j in range(i + 1, len(parsed)):
            code_b, org_b, poly_b, poly_b_m = parsed[j]
            if not poly_a.intersects(poly_b):
                continue
            inter_m = poly_a_m.intersection(poly_b_m)
            overlap_ha = round(float(inter_m.area) / 10_000.0, 4)
            if overlap_ha <= 0.0:
                continue

            results[code_a]["overlap_ids"].append(code_b)
            results[code_a]["total_overlap_ha"] = round(results[code_a]["total_overlap_ha"] + overlap_ha, 4)
            results[code_a]["overlap_details"].append(
                {
                    "conflicting_claim_id": code_b,
                    "conflicting_organization": org_b,
                    "overlap_area_ha": overlap_ha,
                }
            )

            results[code_b]["overlap_ids"].append(code_a)
            results[code_b]["total_overlap_ha"] = round(results[code_b]["total_overlap_ha"] + overlap_ha, 4)
            results[code_b]["overlap_details"].append(
                {
                    "conflicting_claim_id": code_a,
                    "conflicting_organization": org_a,
                    "overlap_area_ha": overlap_ha,
                }
            )

    return results


def evaluate_gmw_baseline(
    claim: dict[str, Any],
    gmw_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate pre-restoration Global Mangrove Watch coverage against planting date.

    Always binds to the single source of truth `gmw_pre_restoration_cover_pct` stored on the claim
    (falling back to geometric intersection only if that field is absent).
    """
    if "gmw_pre_restoration_cover_pct" in claim and claim["gmw_pre_restoration_cover_pct"] is not None:
        cover_pct = round(float(claim["gmw_pre_restoration_cover_pct"]), 2)
    elif gmw_rows:
        geom_dict = (
            json.loads(claim["geometry_geojson"])
            if isinstance(claim["geometry_geojson"], str)
            else claim["geometry_geojson"]
        )
        claim_m = _to_local_meters(shape(geom_dict))
        if claim_m.area > 0:
            overlap_area = 0.0
            for row in gmw_rows:
                g_dict = (
                    json.loads(row["geometry_geojson"])
                    if isinstance(row["geometry_geojson"], str)
                    else row["geometry_geojson"]
                )
                overlap_area += claim_m.intersection(_to_local_meters(shape(g_dict))).area
            cover_pct = round(min(max((overlap_area / claim_m.area) * 100.0, 0.0), 100.0), 2)
        else:
            cover_pct = 0.0
    else:
        cover_pct = 0.0

    if abs(cover_pct) < 0.005:
        cover_pct = 0.0

    has_preexisting = cover_pct >= HIGH_GMW_BASELINE_THRESHOLD_PCT
    planting_date = claim.get("claimed_planting_date", "unknown")

    if has_preexisting:
        note = (
            f"{cover_pct:.1f}% of the claimed polygon already overlapped intact Global Mangrove Watch "
            f"canopy prior to the claimed {planting_date} planting date."
        )
    else:
        note = (
            f"Low pre-restoration GMW canopy overlap ({cover_pct:.1f}%) prior to {planting_date}, "
            f"consistent with non-intact/degraded tidal baseline."
        )

    return {
        "gmw_baseline_overlap_pct": cover_pct,
        "has_high_preexisting_cover": has_preexisting,
        "assessment": note,
    }
