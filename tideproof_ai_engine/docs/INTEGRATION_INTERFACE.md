# TideProof AI Engine — Future Integration Interface Specification

This document specifies how the existing TideProof platform (`backend/`) can integrate with the isolated `tideproof_ai_engine` microservice in a future phase without modifying any existing platform code today.

## 1. Deployment Topology (Future Sidecar)

Run `tideproof_ai_engine` as an independent HTTP microservice (default suggested port `8021`, leaving TideProof backend on `8000`/`8011` untouched):

```powershell
uvicorn tideproof_ai_engine.api.app:app --host 127.0.0.1 --port 8021
```

## 2. Endpoints

### `GET /health`
Returns liveness status and whether trained model artifacts (`mangrove_unet.pt`, `metrics.json`) are loaded.

### `GET /api/v1/model-info`
Returns training configuration, dataset splits, per-model thresholds, and geographically independent test scores (`precision`, `recall`, `f1_score`, `iou`).

### `POST /api/v1/evaluate-plot`

#### Input GeoJSON & Monitoring Parameters
Accepts any valid WGS84 (`EPSG:4326`) `GeoJSON Polygon`, `MultiPolygon`, or single `Feature` wrapping one:

```json
{
  "geometry": {
    "type": "Polygon",
    "coordinates": [[
      [79.776, 11.425],
      [79.782, 11.425],
      [79.782, 11.430],
      [79.776, 11.430],
      [79.776, 11.425]
    ]]
  },
  "baseline_window": {
    "start_date": "2022-01-01",
    "end_date": "2022-05-31"
  },
  "monitoring_window": {
    "start_date": "2024-01-01",
    "end_date": "2024-05-31"
  },
  "max_cloud_cover_pct": 35.0,
  "include_sar": true,
  "include_reference_layer": true,
  "model_name": "auto"
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `geometry` | GeoJSON object | Yes | Valid closed WGS84 Polygon/MultiPolygon or Feature (`< ~100 km2`). |
| `baseline_window` | `{start_date, end_date}` | No | Historical comparison window (`YYYY-MM-DD`). |
| `monitoring_window` | `{start_date, end_date}` | Yes | Target evaluation window (`YYYY-MM-DD`). |
| `max_cloud_cover_pct` | float (`0..100`) | No (default `35.0`) | STAC tile pre-filter cloud cover threshold. |
| `include_sar` | bool | No (default `true`) | Query Microsoft Planetary Computer `sentinel-1-rtc` VV/VH COGs. |
| `include_reference_layer` | bool | No (default `true`) | Query ESA WorldCover 2021 class `95` baseline inside exact AOI. |
| `model_name` | string | No (default `"auto"`) | `"auto"`, `"unet"`, `"random_forest"`, `"hist_gbdt"`, or `"ensemble"`. |

#### Response Format (Key Fields)
- `plot_geometry_info`: Exact supplied polygon area (`ha`, `m2`), auto-selected UTM EPSG zone, raster grid shape, centroid.
- `classification`: `{label, model_confidence, estimated_mangrove_area_ha, estimated_mangrove_area_m2, mangrove_coverage_pct_of_observed_aoi}` (`MANGROVE_DOMINANT`, `MIXED_MANGROVE_FRINGE`, `SPARSE_OR_JUVENILE_MANGROVE`, `NON_MANGROVE`, or `INDETERMINATE_NO_IMAGERY` / `INDETERMINATE_CLOUD_OBSCURED`).
- `data_quality`: Clear optical fraction inside AOI (`0.0..1.0`), monitoring/baseline statuses, `"synthetic_data_used": false`.
- `monitoring_epoch` / `baseline_epoch`: Acquisition dates, STAC item IDs, spectral stats (`ndvi`, `mndwi`, `ndwi`, `evi`), and SAR backscatter stats (`s1_vv_db`, `s1_vh_db`, `s1_vh_vv_ratio_db`).
- `historical_change`: Jointly cloud-free pixel gain/loss (`ha`), net area change, and mean NDVI delta.
- `reference_layer`: ESA WorldCover 2021 mangrove overlap (`ha`).
- `carbon_estimation_support`: Strictly scoped Tier-1/2/3 breakdown distinguishing satellite observations vs field measurements vs modeled carbon.
- `limitations`: Actionable uncertainty notes (e.g., seedling resolution floor, tidal stage, missing SAR, cloud gaps).

#### HTTP Error Semantics
- `422 Unprocessable Entity`: Invalid GeoJSON (self-intersecting, unclosed, wrong geometry type, out-of-range lat/lon, zero area, oversized grid).
- `503 Service Unavailable`: Trained model weights missing from `artifacts/`.

### `POST /api/v1/carbon-estimate`
Standalone calculator converting mapped mangrove area (`ha`) + optional `field_measurements` (`measured_above_ground_biomass_mg_ha`, `measured_soil_organic_carbon_mg_c_ha`, `field_survival_pct`, `plot_age_years`) into IPCC 2013 Wetlands Supplement biomass & soil carbon ranges.

## 3. Mapping Existing TideProof Data to This Service
In existing TideProof (`backend/services/evaluator.py`), plots store `geometry` as an EPSG:4326 GeoJSON Polygon (`coordinates`) and `area_ha`. When connecting in the future:
1. Forward the stored GeoJSON directly in `geometry` (never substitute a cached/generic coordinate).
2. Map `claimed_area_ha` vs returned `classification.estimated_mangrove_area_ha` and `historical_change.net_area_change_ha`.
3. Keep `carbon_estimation_support.estimated_carbon` marked as indicative unless field core data is attached in `field_measurements`.
