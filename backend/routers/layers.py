"""Geospatial layer endpoints (cached Global Mangrove Watch baseline)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from shapely.geometry import box, shape

from backend.services.auth import get_optional_user
from backend.services.evaluator import get_cached_gmw_features

router = APIRouter(prefix="/api/layers", tags=["layers"])


@router.get("/gmw")
def get_gmw_baseline(
    bbox: str | None = Query(default=None),
    _user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    """Return cached historical Global Mangrove Watch baseline as GeoJSON FeatureCollection."""
    bbox_poly = None
    if bbox:
        try:
            min_lon, min_lat, max_lon, max_lat = map(float, bbox.split(","))
            bbox_poly = box(min_lon, min_lat, max_lon, max_lat)
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail="bbox must be formatted as 'minLon,minLat,maxLon,maxLat'",
            ) from exc

    cached_features = get_cached_gmw_features()
    if bbox_poly is None:
        features = cached_features
    else:
        features = [
            f for f in cached_features if shape(f["geometry"]).intersects(bbox_poly)
        ]

    return {
        "type": "FeatureCollection",
        "metadata": {
            "source": "Global Mangrove Watch (Cached Baseline)",
            "baseline_year": 2020,
            "crs": "EPSG:4326",
        },
        "features": features,
    }
