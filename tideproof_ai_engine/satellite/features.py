"""Spectral index calculation and multi-sensor feature tensor construction."""

from __future__ import annotations

from typing import Any

import numpy as np

from tideproof_ai_engine.config import FEATURE_NAMES


def safe_normalized_diff(a: np.ndarray, b: np.ndarray, clip: tuple[float, float] = (-1.0, 1.0)) -> np.ndarray:
    """Compute (a - b) / (a + b) safely, returning NaN where invalid or zero-sum."""
    num = a.astype(np.float32) - b.astype(np.float32)
    den = a.astype(np.float32) + b.astype(np.float32)
    valid = np.isfinite(a) & np.isfinite(b) & (np.abs(den) > 1e-6)
    out = np.full(a.shape, np.nan, dtype=np.float32)
    out[valid] = np.clip(num[valid] / den[valid], clip[0], clip[1]).astype(np.float32)
    return out


def compute_spectral_indices(bands: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Compute NDVI, MNDWI, NDWI (McFeeters), and EVI from Sentinel-2 BOA reflectance."""
    blue = bands["blue"]
    green = bands["green"]
    red = bands["red"]
    nir = bands["nir"]
    swir16 = bands["swir16"]

    ndvi = safe_normalized_diff(nir, red)
    mndwi = safe_normalized_diff(green, swir16)
    ndwi = safe_normalized_diff(green, nir)

    # EVI = 2.5 * (NIR - Red) / (NIR + 6*Red - 7.5*Blue + 1)
    evi_den = nir + 6.0 * red - 7.5 * blue + 1.0
    evi_valid = np.isfinite(nir) & np.isfinite(red) & np.isfinite(blue) & (np.abs(evi_den) > 1e-4)
    evi = np.full(nir.shape, np.nan, dtype=np.float32)
    evi[evi_valid] = np.clip(
        2.5 * (nir[evi_valid] - red[evi_valid]) / evi_den[evi_valid],
        -1.0,
        2.0,
    ).astype(np.float32)

    return {
        "ndvi": ndvi,
        "mndwi": mndwi,
        "ndwi": ndwi,
        "evi": evi,
    }


def build_feature_cube(
    s2_composite: dict[str, Any],
    s1_composite: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the 15-channel (C, H, W) feature cube ordered by config.FEATURE_NAMES."""
    bands = s2_composite["bands"]
    indices = compute_spectral_indices(bands)
    h, w = bands["red"].shape

    if s1_composite is not None:
        vv_db = s1_composite["vv_db"]
        vh_db = s1_composite["vh_db"]
        vh_vv = s1_composite["vh_vv_ratio_db"]
        sar_valid = s1_composite["valid_mask"]
    else:
        vv_db = np.full((h, w), np.nan, dtype=np.float32)
        vh_db = np.full((h, w), np.nan, dtype=np.float32)
        vh_vv = np.full((h, w), np.nan, dtype=np.float32)
        sar_valid = np.zeros((h, w), dtype=bool)

    channel_map: dict[str, np.ndarray] = {
        "blue": bands["blue"],
        "green": bands["green"],
        "red": bands["red"],
        "rededge1": bands["rededge1"],
        "rededge2": bands["rededge2"],
        "nir": bands["nir"],
        "swir16": bands["swir16"],
        "swir22": bands["swir22"],
        "ndvi": indices["ndvi"],
        "mndwi": indices["mndwi"],
        "ndwi": indices["ndwi"],
        "evi": indices["evi"],
        "s1_vv_db": vv_db,
        "s1_vh_db": vh_db,
        "s1_vh_vv_ratio": vh_vv,
    }

    cube = np.stack([channel_map[name] for name in FEATURE_NAMES], axis=0).astype(np.float32)
    optical_valid = s2_composite["clear_mask"] & np.all(np.isfinite(cube[:12]), axis=0)

    return {
        "cube": cube,  # (15, H, W)
        "feature_names": list(FEATURE_NAMES),
        "indices": indices,
        "optical_valid_mask": optical_valid,
        "sar_valid_mask": sar_valid,
    }


def summarize_feature_stats(arr: np.ndarray, mask: np.ndarray) -> dict[str, float | None]:
    """Compute summary statistics over valid pixels inside mask."""
    valid = mask & np.isfinite(arr)
    if not np.any(valid):
        return {"mean": None, "median": None, "std": None, "p10": None, "p90": None}
    vals = arr[valid]
    return {
        "mean": round(float(np.mean(vals)), 4),
        "median": round(float(np.median(vals)), 4),
        "std": round(float(np.std(vals)), 4),
        "p10": round(float(np.percentile(vals, 10)), 4),
        "p90": round(float(np.percentile(vals, 90)), 4),
    }


def summarize_plot_observations(
    feature_bundle: dict[str, Any],
    aoi_mask: np.ndarray,
) -> dict[str, Any]:
    """Summarize optical indices and radar backscatter strictly within clear AOI pixels."""
    opt_mask = aoi_mask & feature_bundle["optical_valid_mask"]
    sar_mask = aoi_mask & feature_bundle["sar_valid_mask"]
    cube = feature_bundle["cube"]
    idx = {name: i for i, name in enumerate(FEATURE_NAMES)}

    return {
        "optical_clear_pixels_in_aoi": int(np.sum(opt_mask)),
        "sar_valid_pixels_in_aoi": int(np.sum(sar_mask)),
        "ndvi": summarize_feature_stats(cube[idx["ndvi"]], opt_mask),
        "mndwi": summarize_feature_stats(cube[idx["mndwi"]], opt_mask),
        "ndwi": summarize_feature_stats(cube[idx["ndwi"]], opt_mask),
        "evi": summarize_feature_stats(cube[idx["evi"]], opt_mask),
        "s1_vv_db": summarize_feature_stats(cube[idx["s1_vv_db"]], sar_mask),
        "s1_vh_db": summarize_feature_stats(cube[idx["s1_vh_db"]], sar_mask),
        "s1_vh_vv_ratio_db": summarize_feature_stats(cube[idx["s1_vh_vv_ratio"]], sar_mask),
    }
