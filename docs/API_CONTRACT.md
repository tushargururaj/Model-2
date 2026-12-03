# TideProof API Contract

**Base URL:** `/api`  
**Content-Type:** `application/json`  
**Runtime Policy:** All endpoints read from the local SQLite database populated by `data_pipeline/`. No live satellite API calls are made during runtime.

---

## Canonical Enums

### `Verdict`
- `"CONSISTENT"` — Observed spectral/spatial evidence aligns with claimed restoration trajectory.
- `"CONTRADICTED"` — Evidence contradicts claim (e.g., pre-existing intact mangrove in GMW baseline, net vegetation loss, or persistent open-water/non-mangrove signature).
- `"NOT YET VERIFIABLE"` — Insufficient post-planting observation window, excessive cloud/tidal noise, or low evidence sufficiency score.
- `"DISPUTED"` — Overlapping spatial claim boundaries (`overlap_ids` non-empty) or conflicting multi-indicator signals requiring field audit.

---

## 1. `GET /api/claims`

Returns all restoration claims with their GeoJSON polygon geometries, verdicts, sufficiency scores, overlap flags, and audit priority scores.

### Query Parameters (Optional)
| Parameter | Type | Description |
|---|---|---|
| `verdict` | `string` | Filter by canonical `Verdict` value |
| `min_priority` | `number` | Minimum `priority_score` (`0.0`–`100.0`) |
| `has_overlap` | `boolean` | If `true`, return only claims with `overlap_ids.length > 0` |

### Response `200 OK`
```json
{
  "total": 2,
  "claims": [
    {
      "claim_id": "CLM-2024-001",
      "project_name": "Sundarbans Delta Plot A",
      "proponent": "Coastal Restoration Trust",
      "region": "Sundarbans East",
      "claimed_area_ha": 42.5,
      "planting_year": 2021,
      "verdict": "CONSISTENT",
      "evidence_sufficiency_score": 0.86,
      "overlap_ids": [],
      "priority_score": 28.4,
      "centroid": [89.8412, 22.0145],
      "geometry": {
        "type": "Polygon",
        "coordinates": [
          [
            [89.8390, 22.0120],
            [89.8435, 22.0120],
            [89.8435, 22.0170],
            [89.8390, 22.0170],
            [89.8390, 22.0120]
          ]
        ]
      }
    }
  ]
}
```

### Field Notes
- `evidence_sufficiency_score`: Float in `[0.0, 1.0]`.
- `priority_score`: Float in `[0.0, 100.0]` representing audit urgency (higher = higher risk / higher verification value).
- `overlap_ids`: Array of other `claim_id` strings whose geometries spatially intersect this claim.
- `centroid`: `[longitude, latitude]` in WGS84 (`EPSG:4326`).
- `geometry`: Standard GeoJSON `Polygon` or `MultiPolygon` in WGS84 (`EPSG:4326`).

---

## 2. `GET /api/claims/{claim_id}`

Returns the full evidentiary dossier for a single claim: historical NDVI/MNDWI time series for the claimed plot vs. matched control twins, statistical comparison, evidence-sufficiency factor breakdown, verdict explanation, and indicative carbon range with explicit assumptions and uncertainty bounds.

### Path Parameters
| Parameter | Type | Description |
|---|---|---|
| `claim_id` | `string` | Unique claim identifier (e.g., `CLM-2024-001`) |

### Response `200 OK`
```json
{
  "claim_id": "CLM-2024-001",
  "project_name": "Sundarbans Delta Plot A",
  "proponent": "Coastal Restoration Trust",
  "region": "Sundarbans East",
  "claimed_area_ha": 42.5,
  "planting_year": 2021,
  "verdict": "CONSISTENT",
  "evidence_sufficiency_score": 0.86,
  "overlap_ids": [],
  "priority_score": 28.4,
  "centroid": [89.8412, 22.0145],
  "geometry": {
    "type": "Polygon",
    "coordinates": [
      [
        [89.8390, 22.0120],
        [89.8435, 22.0120],
        [89.8435, 22.0170],
        [89.8390, 22.0170],
        [89.8390, 22.0120]
      ]
    ]
  },
  "time_series": [
    {
      "date": "2020-01",
      "claim_ndvi": 0.14,
      "control_ndvi_mean": 0.15,
      "control_ndvi_iqr": [0.12, 0.18],
      "claim_mndwi": 0.32,
      "control_mndwi_mean": 0.30,
      "valid_pixel_ratio": 0.91
    },
    {
      "date": "2024-01",
      "claim_ndvi": 0.52,
      "control_ndvi_mean": 0.21,
      "control_ndvi_iqr": [0.17, 0.25],
      "claim_mndwi": -0.11,
      "control_mndwi_mean": 0.22,
      "valid_pixel_ratio": 0.94
    }
  ],
  "statistical_comparison": {
    "matched_control_count": 3,
    "pre_planting_ndvi_delta": -0.01,
    "post_planting_ndvi_delta": 0.31,
    "ndvi_slope_per_year": 0.095,
    "control_slope_per_year": 0.015,
    "did_effect_size": 0.32,
    "p_value": 0.004,
    "gmw_baseline_overlap_pct": 4.2
  },
  "sufficiency_breakdown": {
    "temporal_coverage": 0.92,
    "cloud_free_observation_ratio": 0.88,
    "control_twin_match_quality": 0.84,
    "spatial_boundary_clarity": 0.80
  },
  "verdict_explanation": {
    "summary": "Claimed plot exhibits a statistically significant +0.32 Difference-in-Differences NDVI gain relative to 3 matched tidal control twins, with minimal pre-existing GMW baseline overlap (4.2%).",
    "key_signals": [
      "Pre-planting baseline (2019–2020) matches mudflat/degraded control twins (ΔNDVI = -0.01).",
      "Post-planting greening trajectory (+0.095 NDVI/yr) diverges sharply from controls (+0.015 NDVI/yr, p = 0.004).",
      "MNDWI shifted from +0.32 (tidal water/mudflat) to -0.11 (closed canopy emergence)."
    ],
    "caveats": [
      "Optical indices cannot directly measure below-ground soil organic carbon."
    ]
  },
  "indicative_carbon": {
    "estimate_tco2e_low": 4100,
    "estimate_tco2e_mid": 6250,
    "estimate_tco2e_high": 8900,
    "unit": "tCO2e",
    "assumptions": [
      "Indicative above-ground + soil sequestration factor of 96–209 tCO2e/ha over 4 years for tropical estuarine mangroves.",
      "Assumes survival rate >= 70% across the 42.5 ha polygon."
    ],
    "uncertainty_note": "Indicative range only; not a substitute for field-measured allometric plots or soil cores."
  }
}
```

### Error `404 Not Found`
```json
{
  "detail": "Claim 'CLM-999' not found"
}
```

---

## 3. `GET /api/layers/gmw`

Returns the cached historical Global Mangrove Watch (GMW) baseline layer as a GeoJSON `FeatureCollection` for map overlay rendering.

### Query Parameters (Optional)
| Parameter | Type | Description |
|---|---|---|
| `bbox` | `string` | Optional bounding box `minLon,minLat,maxLon,maxLat` to clip/filter features |

### Response `200 OK`
```json
{
  "type": "FeatureCollection",
  "metadata": {
    "source": "Global Mangrove Watch (Cached Baseline)",
    "baseline_year": 2020,
    "crs": "EPSG:4326"
  },
  "features": [
    {
      "type": "Feature",
      "properties": {
        "gmw_id": "GMW-2020-001",
        "baseline_year": 2020,
        "area_ha": 118.4
      },
      "geometry": {
        "type": "Polygon",
        "coordinates": [
          [
            [89.8300, 22.0050],
            [89.8380, 22.0050],
            [89.8380, 22.0110],
            [89.8300, 22.0110],
            [89.8300, 22.0050]
          ]
        ]
      }
    }
  ]
}
```

---

## 4. `POST /api/audit/prioritize`

Accepts an auditor's inspection budget (`budget_count`) and optional filters, and returns a ranked queue of claims to inspect alongside a verification value summary.

### Request Body
```json
{
  "budget_count": 5,
  "filters": {
    "verdicts": ["CONTRADICTED", "DISPUTED", "NOT YET VERIFIABLE"],
    "regions": [],
    "min_area_ha": 10.0,
    "include_overlaps_only": false
  }
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `budget_count` | `integer` | Yes | Number of field/desk audits available (`>= 1`) |
| `filters.verdicts` | `string[]` | No | Restrict ranking to specific `Verdict` values |
| `filters.regions` | `string[]` | No | Restrict ranking to specific `region` names |
| `filters.min_area_ha` | `number` | No | Minimum `claimed_area_ha` threshold |
| `filters.include_overlaps_only` | `boolean` | No | If `true`, consider only claims with spatial overlaps |

### Response `200 OK`
```json
{
  "budget_count": 5,
  "total_eligible_claims": 14,
  "ranked_claims": [
    {
      "rank": 1,
      "claim_id": "CLM-2024-007",
      "project_name": "Mahanadi Estuary Plot C",
      "region": "Mahanadi Delta",
      "verdict": "CONTRADICTED",
      "priority_score": 94.2,
      "evidence_sufficiency_score": 0.91,
      "claimed_area_ha": 68.0,
      "overlap_ids": ["CLM-2024-008"],
      "primary_audit_reason": "High claimed area with 78% pre-existing GMW baseline overlap and negative post-planting NDVI trend."
    }
  ],
  "verification_value_summary": {
    "total_eligible_area_ha": 540.0,
    "selected_area_ha": 245.5,
    "area_coverage_pct": 45.5,
    "high_risk_claims_captured": 4,
    "estimated_at_risk_tco2e_mid": 36200,
    "summary_note": "Inspecting top 5 claims covers 45.5% of eligible area and captures 4 of 5 contradicted/disputed high-risk plots."
  }
}
```

### Error `422 Unprocessable Entity`
Returned when `budget_count < 1` or filter values fail Pydantic validation.
