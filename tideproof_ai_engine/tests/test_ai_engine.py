"""Independent verification tests for tideproof_ai_engine.

Covers:
1. Invalid GeoJSON rejection & metric UTM grid / area calculation.
2. Scientific carbon separation (satellite obs vs predictions vs field core data).
3. Controlled cloud-obstruction & nodata masking (explicitly labelled synthetic array fixture).
4. Live Sentinel-2 L2A, Sentinel-1 RTC, ESA WorldCover retrieval & trained inference over real polygons.
5. Historical multi-date comparison, missing Sentinel-2 imagery handling, and FastAPI endpoints.
"""

from __future__ import annotations

import numpy as np
import pytest
from fastapi.testclient import TestClient

from tideproof_ai_engine.api.app import app
from tideproof_ai_engine.carbon.estimator import estimate_mangrove_carbon
from tideproof_ai_engine.evaluation.plot_evaluator import evaluate_plot
from tideproof_ai_engine.models.infer import load_trained_bundle, predict_mangrove_probabilities
from tideproof_ai_engine.satellite.features import build_feature_cube
from tideproof_ai_engine.satellite.preprocess import (
    build_target_grid,
    composite_sentinel2_scenes,
    parse_and_validate_aoi,
)
from tideproof_ai_engine.satellite.stac_client import (
    search_esa_worldcover,
    search_sentinel1_rtc,
    search_sentinel2_l2a,
)
from tideproof_ai_engine.schemas import FieldCarbonMeasurements, PlotEvaluationRequest


# Real verified Pichavaram dense mangrove polygon (~25 ha)
PICHAVARAM_MANGROVE_POLYGON = {
    "type": "Polygon",
    "coordinates": [
        [
            [79.7760, 11.4250],
            [79.7810, 11.4250],
            [79.7810, 11.4295],
            [79.7760, 11.4295],
            [79.7760, 11.4250],
        ]
    ],
}

# Real inland non-mangrove agricultural/settlement polygon west of Chidambaram (~25 ha)
INLAND_NON_MANGROVE_POLYGON = {
    "type": "Polygon",
    "coordinates": [
        [
            [79.6600, 11.4000],
            [79.6650, 11.4000],
            [79.6650, 11.4045],
            [79.6600, 11.4045],
            [79.6600, 11.4000],
        ]
    ],
}


def test_invalid_geojson_validation():
    with pytest.raises(ValueError):
        parse_and_validate_aoi({"type": "Point", "coordinates": [79.78, 11.43]})

    # Self-intersecting bowtie polygon
    bowtie = {
        "type": "Polygon",
        "coordinates": [[[0.0, 0.0], [1.0, 1.0], [1.0, 0.0], [0.0, 1.0], [0.0, 0.0]]],
    }
    with pytest.raises(ValueError):
        parse_and_validate_aoi(bowtie)

    # Out-of-range latitude
    bad_lat = {
        "type": "Polygon",
        "coordinates": [[[79.0, 95.0], [79.1, 95.0], [79.1, 95.1], [79.0, 95.1], [79.0, 95.0]]],
    }
    with pytest.raises(ValueError):
        parse_and_validate_aoi(bad_lat)


def test_polygon_grid_and_area_accuracy():
    geom = parse_and_validate_aoi(PICHAVARAM_MANGROVE_POLYGON)
    grid = build_target_grid(geom, resolution_m=10.0, pad_pixels=2)

    assert grid.epsg == 32644  # UTM Zone 44N for Tamil Nadu
    assert 20.0 <= (grid.polygon_area_m2 / 10000.0) <= 35.0
    raster_area_m2 = int(np.sum(grid.aoi_mask)) * grid.pixel_area_m2
    assert abs(raster_area_m2 - grid.polygon_area_m2) / grid.polygon_area_m2 < 0.05


def test_carbon_estimator_separation_and_tiers():
    # Tier-1 without field core measurements
    tier1 = estimate_mangrove_carbon(
        mangrove_area_ha=10.0,
        model_confidence=0.82,
        climate_zone="tropical_estuarine",
        mean_ndvi=0.68,
        field_measurements=None,
    )
    assert set(["satellite_observations", "model_predictions", "field_measurements", "estimated_carbon"]).issubset(
        tier1.keys()
    )
    assert tier1["satellite_observations"]["soil_carbon_directly_measured"] is False
    assert tier1["field_measurements"]["status"] == "not_provided"
    assert tier1["estimated_carbon"]["estimation_tier"] == "Tier_1_Indicative_No_Field_Sampling"
    assert "not_satellite_measured" in tier1["estimated_carbon"]["pool_provenance"]["soil_organic_carbon"]

    # Tier-3 with explicit field core + DBH measurements
    tier3 = estimate_mangrove_carbon(
        mangrove_area_ha=10.0,
        model_confidence=0.82,
        field_measurements=FieldCarbonMeasurements(
            measured_above_ground_biomass_mg_ha=120.0,
            measured_soil_organic_carbon_mg_c_ha=310.0,
            field_survival_pct=88.0,
            plot_age_years=6.0,
            measurement_date="2024-03-15",
        ),
    )
    assert tier3["estimated_carbon"]["estimation_tier"] == "Tier_3_Field_Calibrated"
    assert tier3["estimated_carbon"]["soil_organic_carbon_1m_mg_c_ha"] == 310.0
    assert tier3["estimated_carbon"]["combined_uncertainty_pct"] < tier1["estimated_carbon"]["combined_uncertainty_pct"]


def test_synthetic_cloud_obstruction_handling():
    """SYNTHETIC_CLOUD_FIXTURE: Verify 100% cloud-masked SCL blocks predictions instead of fabricating."""
    load_trained_bundle()
    geom = parse_and_validate_aoi(PICHAVARAM_MANGROVE_POLYGON)
    grid = build_target_grid(geom, resolution_m=10.0, pad_pixels=1)
    h, w = grid.height, grid.width

    zero_bands = {
        b: np.full((h, w), np.nan, dtype=np.float32)
        for b in ("blue", "green", "red", "rededge1", "rededge2", "nir", "swir16", "swir22")
    }
    cloudy_scene = {
        "item_id": "SYNTHETIC_CLOUD_FIXTURE_SCENE",
        "datetime": "2024-07-15T05:00:00Z",
        "scene_cloud_cover_pct": 100.0,
        "bands": zero_bands,
        "scl": np.full((h, w), 9, dtype=np.uint8),  # SCL 9 = Cloud High Probability
        "clear_mask": np.zeros((h, w), dtype=bool),
        "quality": {
            "aoi_pixels": int(np.sum(grid.aoi_mask)),
            "aoi_clear_pixels": 0,
            "aoi_clear_fraction": 0.0,
            "aoi_cloud_shadow_fraction": 1.0,
            "aoi_nodata_fraction": 0.0,
        },
    }
    comp = composite_sentinel2_scenes([cloudy_scene], grid)
    assert comp["quality"]["aoi_clear_pixels"] == 0
    fc = build_feature_cube(comp, s1_composite=None)
    pred = predict_mangrove_probabilities(fc)
    assert int(np.sum(pred["binary_mask"])) == 0
    assert np.all(np.isnan(pred["probability_map"]))


def test_live_stac_retrieval_and_plot_evaluation():
    """Real satellite test: STAC retrieval, mangrove vs non-mangrove discrimination, historical change, & missing dates."""
    s2 = search_sentinel2_l2a(PICHAVARAM_MANGROVE_POLYGON, "2024-01-01", "2024-05-31", max_cloud_cover_pct=30.0, limit=3)
    s1 = search_sentinel1_rtc(PICHAVARAM_MANGROVE_POLYGON, "2024-01-01", "2024-05-31", limit=2)
    wc = search_esa_worldcover(PICHAVARAM_MANGROVE_POLYGON, year=2021)
    assert len(s2) >= 1
    assert len(s1) >= 1
    assert len(wc) >= 1

    # 1. Real Mangrove Plot + Historical Comparison (2021 vs 2024)
    res_mangrove = evaluate_plot(
        PlotEvaluationRequest(
            geometry=PICHAVARAM_MANGROVE_POLYGON,
            baseline_window={"start_date": "2021-02-01", "end_date": "2021-04-30"},
            monitoring_window={"start_date": "2024-02-01", "end_date": "2024-04-30"},
            max_cloud_cover_pct=30.0,
            include_sar=True,
            include_reference_layer=True,
        )
    )
    assert res_mangrove["data_quality"]["synthetic_data_used"] is False
    assert res_mangrove["data_quality"]["monitoring_status"] in ("ok", "partial_cloud_coverage")
    assert res_mangrove["classification"]["estimated_mangrove_area_ha"] > 5.0
    assert res_mangrove["historical_change"]["available"] is True
    assert len(res_mangrove["monitoring_epoch"]["sentinel2_dates"]) >= 1
    assert res_mangrove["reference_layer"]["reference_mangrove_area_ha"] > 5.0

    # 2. Real Inland Non-Mangrove Plot (contrast check)
    res_inland = evaluate_plot(
        PlotEvaluationRequest(
            geometry=INLAND_NON_MANGROVE_POLYGON,
            monitoring_window={"start_date": "2024-02-01", "end_date": "2024-04-30"},
            max_cloud_cover_pct=30.0,
            include_sar=False,
            include_reference_layer=False,
        )
    )
    assert res_inland["data_quality"]["monitoring_status"] in ("ok", "partial_cloud_coverage")
    assert res_inland["classification"]["estimated_mangrove_area_ha"] < res_mangrove["classification"]["estimated_mangrove_area_ha"]

    # 3. Missing Imagery Window (pre-Sentinel-2 era 2010 -> must return no_imagery, never fake values)
    res_missing = evaluate_plot(
        PlotEvaluationRequest(
            geometry=PICHAVARAM_MANGROVE_POLYGON,
            monitoring_window={"start_date": "2010-01-01", "end_date": "2010-03-01"},
            max_cloud_cover_pct=30.0,
            include_sar=False,
            include_reference_layer=False,
        )
    )
    assert res_missing["data_quality"]["monitoring_status"] == "no_imagery"
    assert res_missing["classification"]["estimated_mangrove_area_ha"] is None
    assert res_missing["classification"]["label"] == "INDETERMINATE_NO_IMAGERY"


def test_fastapi_service_endpoints():
    client = TestClient(app)
    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["artifacts_ready"] is True

    r_info = client.get("/api/v1/model-info")
    assert r_info.status_code == 200
    assert "models" in r_info.json()

    r_carbon = client.post(
        "/api/v1/carbon-estimate",
        json={"mangrove_area_ha": 5.0, "model_confidence": 0.8},
    )
    assert r_carbon.status_code == 200
    assert r_carbon.json()["satellite_observations"]["soil_carbon_directly_measured"] is False

    # Invalid polygon -> HTTP 422
    r_bad = client.post(
        "/api/v1/evaluate-plot",
        json={
            "geometry": {"type": "Point", "coordinates": [79.78, 11.43]},
            "monitoring_window": {"start_date": "2024-02-01", "end_date": "2024-04-30"},
        },
    )
    assert r_bad.status_code == 422
