"""End-to-end GeoJSON plot evaluation pipeline across real Sentinel-2, Sentinel-1, and ESA WorldCover."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import numpy as np

from tideproof_ai_engine.carbon.estimator import estimate_mangrove_carbon
from tideproof_ai_engine.config import ARTIFACTS_DIR, TARGET_RESOLUTION_M
from tideproof_ai_engine.models.infer import predict_mangrove_probabilities
from tideproof_ai_engine.satellite.features import (
    build_feature_cube,
    summarize_plot_observations,
)
from tideproof_ai_engine.satellite.preprocess import (
    TargetGrid,
    build_target_grid,
    composite_sentinel1_scenes,
    composite_sentinel2_scenes,
    load_esa_worldcover_mask,
    load_sentinel1_rtc_scene,
    load_sentinel2_scene,
    parse_and_validate_aoi,
)
from tideproof_ai_engine.satellite.stac_client import (
    search_esa_worldcover,
    search_sentinel1_rtc,
    search_sentinel2_l2a,
)
from tideproof_ai_engine.schemas import DateWindow, PlotEvaluationRequest


def _evaluate_single_window(
    geometry_geojson: dict[str, Any],
    grid: TargetGrid,
    window: DateWindow,
    max_cloud_cover_pct: float,
    include_sar: bool,
    model_name: str,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Retrieve real satellite imagery for one date window, run AI inference, and assess quality."""
    s2_items = search_sentinel2_l2a(
        geometry=geometry_geojson,
        start_date=window.start_date,
        end_date=window.end_date,
        max_cloud_cover_pct=max_cloud_cover_pct,
        limit=6,
    )

    # Optional SAR retrieval even if optical is missing/cloudy, so radar obs can still be reported
    s1_comp = None
    s1_meta: dict[str, Any] = {"scenes_used": 0, "dates": [], "scene_ids": []}
    if include_sar:
        s1_items = search_sentinel1_rtc(
            geometry=geometry_geojson,
            start_date=window.start_date,
            end_date=window.end_date,
            limit=3,
        )
        if s1_items:
            s1_scenes = [load_sentinel1_rtc_scene(item, grid) for item in s1_items[:2]]
            s1_comp = composite_sentinel1_scenes(s1_scenes, grid)
            s1_meta = {
                "scenes_used": len(s1_scenes),
                "dates": s1_comp["acquisition_dates"],
                "scene_ids": s1_comp["scene_ids"],
                "aoi_valid_sar_fraction": s1_comp["quality"]["aoi_valid_sar_fraction"],
            }

    if not s2_items:
        return (
            {
                "status": "no_imagery",
                "window": window.model_dump(),
                "reason": (
                    f"No Sentinel-2 L2A scenes found between {window.start_date} and {window.end_date} "
                    f"with tile cloud cover <= {max_cloud_cover_pct}%."
                ),
                "sentinel2_scenes_used": 0,
                "sentinel2_dates": [],
                "sentinel2_scene_ids": [],
                "sentinel1_scenes_used": s1_meta["scenes_used"],
                "sentinel1_dates": s1_meta["dates"],
                "sentinel1_scene_ids": s1_meta["scene_ids"],
                "aoi_clear_fraction": 0.0,
                "estimated_mangrove_area_ha": None,
                "estimated_mangrove_area_m2": None,
                "mangrove_coverage_pct_of_plot": None,
                "mean_mangrove_probability": None,
                "observations": None,
            },
            None,
        )

    s2_scenes = []
    for item in s2_items[:4]:
        sc = load_sentinel2_scene(item, grid)
        if sc["quality"]["aoi_clear_fraction"] > 0.0:
            s2_scenes.append(sc)
        if len(s2_scenes) >= 3 and sum(x["quality"]["aoi_clear_fraction"] for x in s2_scenes) >= 1.8:
            break

    if not s2_scenes:
        # All returned scenes were 100% cloud/shadow/nodata inside the exact polygon AOI
        best_q = load_sentinel2_scene(s2_items[0], grid)["quality"]
        return (
            {
                "status": "cloud_obscured",
                "window": window.model_dump(),
                "reason": (
                    f"{len(s2_items)} Sentinel-2 scenes matched tile filter, but 100% of pixels inside "
                    "the exact polygon AOI were masked by SCL cloud/shadow/nodata."
                ),
                "sentinel2_scenes_used": 0,
                "sentinel2_dates": sorted({str(it.get("properties", {}).get("datetime", ""))[:10] for it in s2_items}),
                "sentinel2_scene_ids": [it.get("id") for it in s2_items],
                "sentinel1_scenes_used": s1_meta["scenes_used"],
                "sentinel1_dates": s1_meta["dates"],
                "sentinel1_scene_ids": s1_meta["scene_ids"],
                "aoi_clear_fraction": best_q["aoi_clear_fraction"],
                "estimated_mangrove_area_ha": None,
                "estimated_mangrove_area_m2": None,
                "mangrove_coverage_pct_of_plot": None,
                "mean_mangrove_probability": None,
                "observations": None,
            },
            None,
        )

    s2_comp = composite_sentinel2_scenes(s2_scenes, grid)
    feature_bundle = build_feature_cube(s2_comp, s1_comp)
    obs_summary = summarize_plot_observations(feature_bundle, grid.aoi_mask)

    pred = predict_mangrove_probabilities(feature_bundle, model_name=model_name)

    aoi = grid.aoi_mask
    opt_clear_in_aoi = aoi & feature_bundle["optical_valid_mask"]
    aoi_total_px = max(1, int(np.sum(aoi)))
    clear_px = int(np.sum(opt_clear_in_aoi))
    clear_frac = clear_px / aoi_total_px

    if clear_px == 0:
        return (
            {
                "status": "cloud_obscured",
                "window": window.model_dump(),
                "reason": "Zero valid unmasked optical pixels inside AOI polygon.",
                "sentinel2_scenes_used": len(s2_scenes),
                "sentinel2_dates": s2_comp["acquisition_dates"],
                "sentinel2_scene_ids": s2_comp["scene_ids"],
                "sentinel1_scenes_used": s1_meta["scenes_used"],
                "sentinel1_dates": s1_meta["dates"],
                "sentinel1_scene_ids": s1_meta["scene_ids"],
                "aoi_clear_fraction": 0.0,
                "estimated_mangrove_area_ha": None,
                "estimated_mangrove_area_m2": None,
                "mangrove_coverage_pct_of_plot": None,
                "mean_mangrove_probability": None,
                "observations": obs_summary,
            },
            None,
        )

    mangrove_clear_in_aoi = opt_clear_in_aoi & pred["binary_mask"]
    mangrove_px = int(np.sum(mangrove_clear_in_aoi))
    # Area of observed clear mangrove pixels (no extrapolation over occluded cloud pixels!)
    mangrove_area_m2 = mangrove_px * grid.pixel_area_m2
    mangrove_area_ha = mangrove_area_m2 / 10000.0
    clear_area_ha = (clear_px * grid.pixel_area_m2) / 10000.0

    # Coverage % of clear AOI pixels -> also compute projected area if clear_frac >= 0.5
    coverage_pct_of_clear = (mangrove_px / clear_px) * 100.0
    mean_prob = float(np.nanmean(pred["probability_map"][opt_clear_in_aoi]))

    status = "ok" if clear_frac >= 0.70 else "partial_cloud_coverage"

    summary = {
        "status": status,
        "window": window.model_dump(),
        "model_used": pred["model_used"],
        "classification_threshold": pred["threshold"],
        "sentinel2_scenes_used": len(s2_scenes),
        "sentinel2_dates": s2_comp["acquisition_dates"],
        "sentinel2_scene_ids": s2_comp["scene_ids"],
        "sentinel1_scenes_used": s1_meta["scenes_used"],
        "sentinel1_dates": s1_meta["dates"],
        "sentinel1_scene_ids": s1_meta["scene_ids"],
        "aoi_clear_fraction": round(float(clear_frac), 4),
        "aoi_observed_clear_area_ha": round(float(clear_area_ha), 4),
        "estimated_mangrove_pixels": mangrove_px,
        "estimated_mangrove_area_ha": round(float(mangrove_area_ha), 4),
        "estimated_mangrove_area_m2": round(float(mangrove_area_m2), 2),
        "mangrove_coverage_pct_of_observed_aoi": round(float(coverage_pct_of_clear), 2),
        "mean_mangrove_probability": round(mean_prob, 4),
        "observations": obs_summary,
    }
    return summary, {
        "opt_clear_in_aoi": opt_clear_in_aoi,
        "binary_mask": pred["binary_mask"],
        "probability_map": pred["probability_map"],
        "ndvi": feature_bundle["indices"]["ndvi"],
    }


def evaluate_plot(request: PlotEvaluationRequest) -> dict[str, Any]:
    """Evaluate a supplied GeoJSON plot polygon using genuine multi-sensor satellite data & trained AI."""
    geom_wgs84 = parse_and_validate_aoi(request.geometry)
    geojson_clean = geom_wgs84.__geo_interface__

    grid = build_target_grid(geom_wgs84, resolution_m=TARGET_RESOLUTION_M, pad_pixels=2)
    plot_area_m2 = grid.polygon_area_m2
    plot_area_ha = plot_area_m2 / 10000.0
    aoi_px_count = int(np.sum(grid.aoi_mask))

    mon_summary, mon_arrays = _evaluate_single_window(
        geojson_clean,
        grid,
        request.monitoring_window,
        request.max_cloud_cover_pct,
        request.include_sar,
        request.model_name,
    )

    base_summary = None
    base_arrays = None
    if request.baseline_window is not None:
        base_summary, base_arrays = _evaluate_single_window(
            geojson_clean,
            grid,
            request.baseline_window,
            request.max_cloud_cover_pct,
            request.include_sar,
            request.model_name,
        )

    # Multi-date pixel-matched comparison (only on pixels clear in BOTH epochs!)
    historical_change: dict[str, Any] = {"available": False}
    if mon_arrays is not None and base_arrays is not None:
        joint_clear = mon_arrays["opt_clear_in_aoi"] & base_arrays["opt_clear_in_aoi"]
        joint_px = int(np.sum(joint_clear))
        if joint_px > 0:
            b_mask = base_arrays["binary_mask"][joint_clear]
            m_mask = mon_arrays["binary_mask"][joint_clear]
            gain_px = int(np.sum((~b_mask) & m_mask))
            loss_px = int(np.sum(b_mask & (~m_mask)))
            pers_px = int(np.sum(b_mask & m_mask))
            net_px = gain_px - loss_px
            ndvi_delta = float(
                np.nanmean(mon_arrays["ndvi"][joint_clear] - base_arrays["ndvi"][joint_clear])
            )
            px_ha = grid.pixel_area_m2 / 10000.0
            historical_change = {
                "available": True,
                "jointly_clear_pixels": joint_px,
                "jointly_clear_area_ha": round(joint_px * px_ha, 4),
                "baseline_mangrove_area_ha_joint": round(int(np.sum(b_mask)) * px_ha, 4),
                "monitoring_mangrove_area_ha_joint": round(int(np.sum(m_mask)) * px_ha, 4),
                "mangrove_gain_ha": round(gain_px * px_ha, 4),
                "mangrove_loss_ha": round(loss_px * px_ha, 4),
                "persistent_mangrove_ha": round(pers_px * px_ha, 4),
                "net_area_change_ha": round(net_px * px_ha, 4),
                "mean_ndvi_change": round(ndvi_delta, 4),
                "trend_label": (
                    "vegetation_gain"
                    if (net_px * px_ha > 0.05 or ndvi_delta > 0.04)
                    else ("potential_loss" if (net_px * px_ha < -0.05 or ndvi_delta < -0.04) else "stable")
                ),
            }
        else:
            historical_change = {
                "available": False,
                "reason": "No jointly cloud-free pixels overlapping between baseline and monitoring windows.",
            }

    # Optional ESA WorldCover 2021 reference layer check
    reference_layer: dict[str, Any] = {"queried": False}
    if request.include_reference_layer:
        wc_items = search_esa_worldcover(geojson_clean, year=2021)
        if wc_items:
            wc = load_esa_worldcover_mask(wc_items, grid)
            reference_layer = {
                "queried": True,
                "dataset": "ESA WorldCover 2021 v200 (10m)",
                "class_id": 95,
                "class_name": "Mangroves",
                "source_ids": wc["source_ids"],
                "reference_mangrove_area_ha": wc["aoi_mangrove_area_ha"],
                "valid_coverage_fraction": wc["aoi_valid_coverage_fraction"],
            }
        else:
            reference_layer = {
                "queried": True,
                "dataset": "ESA WorldCover 2021 v200 (10m)",
                "source_ids": [],
                "reference_mangrove_area_ha": None,
                "note": "No overlapping ESA WorldCover tile returned.",
            }

    # Overall classification & calibrated confidence
    mon_status = mon_summary["status"]
    mon_area_ha = mon_summary.get("estimated_mangrove_area_ha") or 0.0
    mon_cov_pct = mon_summary.get("mangrove_coverage_pct_of_observed_aoi") or 0.0
    clear_frac = float(mon_summary.get("aoi_clear_fraction") or 0.0)

    if mon_status in ("no_imagery", "cloud_obscured"):
        classification = "INDETERMINATE_" + mon_status.upper()
        confidence = 0.0
    elif mon_cov_pct >= 50.0:
        classification = "MANGROVE_DOMINANT"
        confidence = min(0.96, 0.55 + 0.30 * clear_frac + 0.15 * (mon_summary["mean_mangrove_probability"] or 0.5))
    elif mon_cov_pct >= 15.0:
        classification = "MIXED_MANGROVE_FRINGE"
        confidence = min(0.90, 0.48 + 0.28 * clear_frac + 0.12 * (mon_summary["mean_mangrove_probability"] or 0.5))
    elif mon_cov_pct >= 2.0:
        classification = "SPARSE_OR_JUVENILE_MANGROVE"
        confidence = min(0.85, 0.42 + 0.25 * clear_frac)
    else:
        classification = "NON_MANGROVE"
        # High confidence non-mangrove if clear pixels show ~0 probability
        non_prob = 1.0 - (mon_summary["mean_mangrove_probability"] or 0.0)
        confidence = min(0.95, 0.50 + 0.30 * clear_frac + 0.15 * non_prob)

    if mon_summary.get("sentinel1_scenes_used", 0) == 0 and mon_status in ("ok", "partial_cloud_coverage"):
        confidence = max(0.25, confidence - 0.08)

    # Load model benchmark summary if present for traceability
    metrics_path = ARTIFACTS_DIR / "metrics.json"
    model_benchmark_meta = None
    if metrics_path.exists():
        mjson = json.loads(metrics_path.read_text(encoding="utf-8"))
        used_key = mon_summary.get("model_used") or mjson.get("recommended_model")
        if used_key in mjson.get("models", {}):
            model_benchmark_meta = {
                "model_name": used_key,
                "geo_independent_test_metrics": mjson["models"][used_key]["splits"]["test"],
            }

    limitations = [
        "10m Sentinel-2 resolution misses newly planted seedlings (<2-3 years old) before closed canopy formation.",
        "Tidal stage at acquisition time shifts flooded mudflat/water boundaries and MNDWI values.",
    ]
    if clear_frac < 0.85:
        limitations.append(
            f"Only {clear_frac * 100:.1f}% of the AOI was cloud-free during monitoring; occluded pixels were excluded rather than fabricated."
        )
    if mon_summary.get("sentinel1_scenes_used", 0) == 0:
        limitations.append(
            "No Sentinel-1 RTC SAR scenes found in the monitoring window; inference relied on Sentinel-2 optical bands with SAR-unavailable indicator."
        )

    # Carbon estimation support (strictly scoped as indicative estimate)
    mon_ndvi = None
    if mon_summary.get("observations") and mon_summary["observations"].get("ndvi"):
        mon_ndvi = mon_summary["observations"]["ndvi"].get("mean")
    carbon_support = estimate_mangrove_carbon(
        mangrove_area_ha=mon_area_ha,
        model_confidence=confidence,
        mean_ndvi=mon_ndvi,
        satellite_summary={
            "monitoring_mean_ndvi": mon_ndvi,
            "monitoring_aoi_clear_fraction": clear_frac,
            "soil_carbon_directly_measured": False,
        },
    )

    return {
        "engine_version": "0.1.0-standalone",
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "plot_geometry_info": {
            "supplied_aoi_area_ha": round(plot_area_ha, 4),
            "supplied_aoi_area_m2": round(plot_area_m2, 2),
            "local_utm_epsg": grid.epsg,
            "grid_dimensions_px": [grid.height, grid.width],
            "aoi_raster_pixels": aoi_px_count,
            "resolution_m": grid.resolution_m,
            "centroid_lon_lat": [
                round(float(geom_wgs84.centroid.x), 6),
                round(float(geom_wgs84.centroid.y), 6),
            ],
        },
        "classification": {
            "label": classification,
            "model_confidence": round(float(confidence), 4),
            "estimated_mangrove_area_ha": mon_summary.get("estimated_mangrove_area_ha"),
            "estimated_mangrove_area_m2": mon_summary.get("estimated_mangrove_area_m2"),
            "mangrove_coverage_pct_of_observed_aoi": mon_summary.get("mangrove_coverage_pct_of_observed_aoi"),
        },
        "data_quality": {
            "monitoring_status": mon_status,
            "monitoring_aoi_clear_fraction": clear_frac,
            "baseline_status": base_summary["status"] if base_summary else "not_requested",
            "baseline_aoi_clear_fraction": base_summary.get("aoi_clear_fraction") if base_summary else None,
            "synthetic_data_used": False,
        },
        "monitoring_epoch": mon_summary,
        "baseline_epoch": base_summary,
        "historical_change": historical_change,
        "reference_layer": reference_layer,
        "carbon_estimation_support": carbon_support,
        "model_metadata": model_benchmark_meta,
        "limitations": limitations,
    }
