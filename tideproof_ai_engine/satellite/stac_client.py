"""Public STAC search and Planetary Computer SAS token client (zero paid API keys)."""

from __future__ import annotations

import time
from typing import Any

import requests

from tideproof_ai_engine.config import (
    DEFAULT_API_TIMEOUT_SEC,
    EARTHSEARCH_STAC_URL,
    PLANETARY_COMPUTER_SAS_URL,
    PLANETARY_COMPUTER_STAC_URL,
)

_SAS_CACHE: dict[str, tuple[str, float]] = {}


def get_planetary_computer_sas_token(collection: str) -> str:
    """Fetch and cache short-lived public SAS query token for Planetary Computer COGs."""
    now = time.time()
    cached = _SAS_CACHE.get(collection)
    if cached and cached[1] > now + 60:
        return cached[0]

    resp = requests.get(
        f"{PLANETARY_COMPUTER_SAS_URL}/{collection}",
        timeout=DEFAULT_API_TIMEOUT_SEC,
    )
    resp.raise_for_status()
    data = resp.json()
    token = str(data["token"])
    _SAS_CACHE[collection] = (token, now + 1800)
    return token


def sign_pc_href(href: str, collection: str) -> str:
    """Append SAS query token to a Planetary Computer blob asset URL."""
    token = get_planetary_computer_sas_token(collection)
    sep = "&" if "?" in href else "?"
    return f"{href}{sep}{token}"


def search_sentinel2_l2a(
    geometry: dict[str, Any],
    start_date: str,
    end_date: str,
    max_cloud_cover_pct: float = 35.0,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Query Element84 EarthSearch STAC for Sentinel-2 L2A items intersecting geometry."""
    payload = {
        "collections": ["sentinel-2-l2a"],
        "intersects": geometry,
        "datetime": f"{start_date}T00:00:00Z/{end_date}T23:59:59Z",
        "query": {
            "eo:cloud_cover": {"lte": float(max_cloud_cover_pct)},
        },
        "limit": int(limit),
    }
    resp = requests.post(
        f"{EARTHSEARCH_STAC_URL}/search",
        json=payload,
        timeout=DEFAULT_API_TIMEOUT_SEC,
    )
    resp.raise_for_status()
    features = resp.json().get("features", [])
    # Sort lowest cloud cover first, then most recent acquisition
    features.sort(
        key=lambda f: (
            float(f.get("properties", {}).get("eo:cloud_cover", 100.0)),
            f.get("properties", {}).get("datetime", ""),
        )
    )
    return features


def search_sentinel1_rtc(
    geometry: dict[str, Any],
    start_date: str,
    end_date: str,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """Query Microsoft Planetary Computer STAC for Sentinel-1 RTC SAR scenes."""
    payload = {
        "collections": ["sentinel-1-rtc"],
        "intersects": geometry,
        "datetime": f"{start_date}T00:00:00Z/{end_date}T23:59:59Z",
        "limit": int(limit),
    }
    resp = requests.post(
        f"{PLANETARY_COMPUTER_STAC_URL}/search",
        json=payload,
        timeout=DEFAULT_API_TIMEOUT_SEC,
    )
    resp.raise_for_status()
    features = resp.json().get("features", [])
    # Prefer scenes with both vv and vh assets, sorted newest first
    valid = [
        f for f in features
        if "vv" in f.get("assets", {}) and "vh" in f.get("assets", {})
    ]
    valid.sort(key=lambda f: f.get("properties", {}).get("datetime", ""), reverse=True)
    return valid


def search_esa_worldcover(
    geometry: dict[str, Any],
    year: int = 2021,
) -> list[dict[str, Any]]:
    """Query Microsoft Planetary Computer STAC for ESA WorldCover 10m map tiles."""
    payload = {
        "collections": ["esa-worldcover"],
        "intersects": geometry,
        "limit": 10,
    }
    resp = requests.post(
        f"{PLANETARY_COMPUTER_STAC_URL}/search",
        json=payload,
        timeout=DEFAULT_API_TIMEOUT_SEC,
    )
    resp.raise_for_status()
    features = resp.json().get("features", [])
    # Prefer requested year (2021 v200 or 2020 v100)
    year_str = str(year)
    matching = [f for f in features if year_str in f.get("id", "")]
    return matching or features
