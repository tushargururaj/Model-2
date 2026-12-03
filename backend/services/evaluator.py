"""End-to-end claim evaluation pipeline reading from SQLite."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from backend.database import get_connection
from backend.services.audit import compute_audit_priority
from backend.services.counterfactual import run_counterfactual_analysis
from backend.services.disturbance import evaluate_disturbance_recovery
from backend.services.reconciliation import reconcile_sources
from backend.services.spatial import detect_overlaps, evaluate_gmw_baseline, get_centroid

# Verified public STAC metadata retrieved from Element84 EarthSearch for Pichavaram (sentinel-2-l2a)
_REAL_STAC_SAMPLES: dict[str, dict[str, Any]] = {
    "CLM-2024-001": {
        "data_origin": "real_sentinel2_stac_metadata",
        "stac_collection": "sentinel-2-l2a",
        "scene_id": "S2C_44PLT_20261130_0_L2A",
        "acquisition_date": "2026-11-30T05:15:44Z",
        "scene_cloud_cover_pct": 8.38,
        "gmw_citation": "Global Mangrove Watch v3.0 (2020)",
    },
    "CLM-2024-002": {
        "data_origin": "real_sentinel2_stac_metadata",
        "stac_collection": "sentinel-2-l2a",
        "scene_id": "S2B_44PLT_20260926_0_L2A",
        "acquisition_date": "2026-09-26T05:15:44Z",
        "scene_cloud_cover_pct": 3.10,
        "gmw_citation": "Global Mangrove Watch v3.0 (2020)",
    },
}
from backend.services.sufficiency import evaluate_sufficiency
from backend.services.verdict import evaluate_verdict


_CACHE: dict[str, Any] = {
    "claims": None,
    "by_id": None,
    "gmw_features": None,
}


def warm_cache(db_path: Path | None = None) -> None:
    """Precompute and cache all evaluated claims, overlaps, counterfactuals, and GMW features."""
    evaluated = evaluate_all_claims(db_path=db_path)
    with get_connection(db_path) as conn:
        gmw_rows = conn.execute(
            "SELECT gmw_id, baseline_year, area_ha, geometry_geojson FROM gmw_baseline ORDER BY id"
        ).fetchall()

    _CACHE["claims"] = evaluated
    _CACHE["by_id"] = {item["claim_id"]: item for item in evaluated}
    _CACHE["gmw_features"] = [
        {
            "type": "Feature",
            "properties": {
                "gmw_id": row["gmw_id"],
                "baseline_year": row["baseline_year"],
                "area_ha": row["area_ha"],
            },
            "geometry": json.loads(row["geometry_geojson"]),
        }
        for row in gmw_rows
    ]


def get_cached_claims(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Return precomputed claim evaluations from memory (<1ms)."""
    if _CACHE["claims"] is None:
        warm_cache(db_path=db_path)
    return _CACHE["claims"]


def get_cached_claim_detail(claim_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    """Return O(1) precomputed claim dossier by ID."""
    if _CACHE["by_id"] is None:
        warm_cache(db_path=db_path)
    return _CACHE["by_id"].get(claim_id)


def get_cached_gmw_features(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Return pre-parsed GMW GeoJSON features from memory."""
    if _CACHE["gmw_features"] is None:
        warm_cache(db_path=db_path)
    return _CACHE["gmw_features"]


def evaluate_all_claims(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Load claims, time series, and GMW baseline from SQLite and evaluate every claim."""
    with get_connection(db_path) as conn:
        claim_rows = [dict(r) for r in conn.execute("SELECT * FROM claims ORDER BY id").fetchall()]
        ts_all = [dict(r) for r in conn.execute("SELECT * FROM time_series ORDER BY claim_id, date").fetchall()]
        gmw_rows = [dict(r) for r in conn.execute("SELECT * FROM gmw_baseline ORDER BY id").fetchall()]
        src_all = [dict(r) for r in conn.execute("SELECT * FROM source_records ORDER BY claim_id, id").fetchall()]
        wf_all = [dict(r) for r in conn.execute("SELECT * FROM claim_workflow_state").fetchall()]
        ev_req_all = [dict(r) for r in conn.execute("SELECT * FROM evidence_requests ORDER BY id DESC").fetchall()]
        dec_all = [dict(r) for r in conn.execute("SELECT * FROM verification_decisions ORDER BY id DESC").fetchall()]
        insp_all = [dict(r) for r in conn.execute("SELECT * FROM inspection_schedules ORDER BY id DESC").fetchall()]
        up_all = [dict(r) for r in conn.execute("SELECT * FROM evidence_uploads ORDER BY id DESC").fetchall()]

    ts_by_claim: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in ts_all:
        ts_by_claim[int(row["claim_id"])].append(row)

    sources_by_claim: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in src_all:
        sources_by_claim[int(row["claim_id"])].append(row)

    wf_by_code: dict[str, dict[str, Any]] = {
        str(row["claim_code"]): row for row in wf_all
    }
    ev_req_by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in ev_req_all:
        ev_req_by_code[str(row["claim_code"])].append(row)

    dec_by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in dec_all:
        dec_by_code[str(row["claim_code"])].append(row)

    insp_by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in insp_all:
        insp_by_code[str(row["claim_code"])].append(row)

    uploads_by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in up_all:
        uploads_by_code[str(row["claim_code"])].append(
            {
                "id": int(row["id"]),
                "claim_code": row["claim_code"],
                "original_filename": row["original_filename"],
                "content_type": row["content_type"],
                "file_size_bytes": int(row["file_size_bytes"]),
                "sha256_hash": row["sha256_hash"],
                "caption": row["caption"],
                "uploaded_by_username": row["uploaded_by_username"],
                "uploaded_by_display_name": row["uploaded_by_display_name"],
                "uploaded_by_org": row["uploaded_by_org"],
                "uploaded_at": row["uploaded_at"],
                "file_url": f"/api/claims/{row['claim_code']}/evidence-uploads/{row['id']}/file",
            }
        )

    overlap_map = detect_overlaps(claim_rows)
    evaluated: list[dict[str, Any]] = []

    for claim in claim_rows:
        code = claim["claim_code"]
        overlap_info = overlap_map[code]
        gmw_eval = evaluate_gmw_baseline(claim, gmw_rows=gmw_rows)
        sufficiency = evaluate_sufficiency(claim)
        counterfactual = run_counterfactual_analysis(claim, ts_by_claim[int(claim["id"])])
        verdict_info = evaluate_verdict(claim, overlap_info, gmw_eval, sufficiency, counterfactual)
        reconciliation = reconcile_sources(claim, sources_by_claim[int(claim["id"])])
        disturbance = (
            evaluate_disturbance_recovery(claim, counterfactual["time_series"])
            if counterfactual["time_series"]
            else None
        )
        stac_sample = _REAL_STAC_SAMPLES.get(code)
        priority_score, audit_reason = compute_audit_priority(
            claim,
            verdict_info["verdict"],
            sufficiency,
            overlap_info,
            gmw_eval,
            counterfactual,
        )

        planting_year = int(claim["claimed_planting_date"][:4])
        geometry = json.loads(claim["geometry_geojson"])
        centroid = get_centroid(geometry)

        decisions_for_claim = dec_by_code.get(code, [])
        official_decision = next(
            (d for d in decisions_for_claim if d.get("entry_kind") == "DECISION"),
            None,
        )

        obs_count = int(claim["observation_count"])
        if stac_sample:
            data_origin = stac_sample["data_origin"]
        elif obs_count == 0 or int(claim.get("is_user_submitted") or 0) == 1:
            data_origin = "pending_satellite_observations"
        else:
            data_origin = "synthetic_demo"

        ts_dates = [pt["date"] for pt in counterfactual["time_series"]]
        mean_valid_pixel_ratio = (
            round(
                sum(float(pt["valid_pixel_ratio"]) for pt in counterfactual["time_series"])
                / len(counterfactual["time_series"]),
                3,
            )
            if counterfactual["time_series"]
            else None
        )
        latest_pt = counterfactual["time_series"][-1] if counterfactual["time_series"] else None
        earliest_pt = counterfactual["time_series"][0] if counterfactual["time_series"] else None
        satellite_provenance = {
            "data_origin": data_origin,
            "is_synthetic_time_series": len(ts_dates) > 0,
            "has_real_stac_scene_metadata": stac_sample is not None,
            "actual_satellite_observations": (
                {
                    "available": True,
                    "source": stac_sample["stac_collection"],
                    "scene_id": stac_sample["scene_id"],
                    "acquisition_date": stac_sample["acquisition_date"],
                    "cloud_cover_pct": stac_sample["scene_cloud_cover_pct"],
                }
                if stac_sample
                else {
                    "available": False,
                    "source": None,
                    "scene_id": None,
                    "acquisition_date": None,
                    "cloud_cover_pct": None,
                }
            ),
            "synthetic_demonstration_observations": {
                "present": len(ts_dates) > 0,
                "epoch_count": len(ts_dates),
                "window_start": ts_dates[0] if ts_dates else None,
                "window_end": ts_dates[-1] if ts_dates else None,
                "mean_valid_pixel_ratio": mean_valid_pixel_ratio,
            },
            "historical_gmw_baseline": {
                "source": "Global Mangrove Watch v3.0 (2020 Cached Baseline)",
                "baseline_year": 2020,
                "pre_restoration_cover_pct": gmw_eval["gmw_baseline_overlap_pct"],
            },
            "derived_vegetation_indices": {
                "indices": ["NDVI", "MNDWI"] if ts_dates else [],
                "earliest_ndvi": earliest_pt["claim_ndvi"] if earliest_pt else None,
                "latest_ndvi": latest_pt["claim_ndvi"] if latest_pt else None,
                "earliest_mndwi": earliest_pt["claim_mndwi"] if earliest_pt else None,
                "latest_mndwi": latest_pt["claim_mndwi"] if latest_pt else None,
            },
            "observation_count": obs_count,
            "cloud_cover_pct": round(float(claim["cloud_cover_pct"]), 1),
            "observation_window_start": ts_dates[0] if ts_dates else None,
            "observation_window_end": ts_dates[-1] if ts_dates else None,
            "gmw_baseline_source": "Global Mangrove Watch v3.0 (2020 Cached Baseline)",
            "derived_indices": ["NDVI", "MNDWI"] if ts_dates else [],
            "provenance_note": (
                f"Verified Sentinel-2 L2A STAC scene metadata ({stac_sample['scene_id']}, {stac_sample['acquisition_date']}, {stac_sample['scene_cloud_cover_pct']}% cloud cover) paired with pre-cached synthetic quarterly NDVI/MNDWI demonstration series."
                if stac_sample
                else (
                    "Newly submitted claim awaiting Sentinel-2 satellite acquisition and control-twin matching. No synthetic satellite values generated."
                    if data_origin == "pending_satellite_observations"
                    else "Pre-cached synthetic demonstration NDVI/MNDWI series generated for Pichavaram corridor testing (not live satellite measurements); paired with cached GMW 2020 baseline."
                )
            ),
        }

        evaluated.append(
            {
                "claim_id": code,
                "project_name": claim["site_name"],
                "proponent": claim["organization_name"],
                "community_name": claim["community_name"],
                "region": claim["region"],
                "claimed_area_ha": round(float(claim["area_hectares"]), 2),
                "planting_year": planting_year,
                "claimed_planting_date": claim["claimed_planting_date"],
                "community_notes": claim.get("community_notes", ""),
                "species": claim.get("species"),
                "planting_method": claim.get("planting_method"),
                "submitted_by_username": claim.get("submitted_by_username"),
                "is_user_submitted": bool(claim.get("is_user_submitted") or 0),
                "created_at": claim.get("created_at"),
                "verdict": verdict_info["verdict"],
                "automated_recommendation": verdict_info["verdict"],
                "official_human_decision": official_decision,
                "evidence_sufficiency_score": sufficiency["evidence_sufficiency_score"],
                "evidence_sufficiency_score_100": sufficiency["score_0_100"],
                "overlap_ids": overlap_info["overlap_ids"],
                "priority_score": priority_score,
                "primary_audit_reason": audit_reason,
                "centroid": centroid,
                "geometry": geometry,
                "time_series": counterfactual["time_series"],
                "statistical_comparison": {
                    "matched_control_count": counterfactual["matched_control_count"],
                    "pre_planting_ndvi_delta": counterfactual["pre_planting_ndvi_delta"],
                    "post_planting_ndvi_delta": counterfactual["post_planting_ndvi_delta"],
                    "ndvi_slope_per_year": counterfactual["ndvi_slope_per_year"],
                    "control_slope_per_year": counterfactual["control_slope_per_year"],
                    "did_effect_size": counterfactual["did_effect_size"],
                    "delta_claim": counterfactual["delta_claim"],
                    "delta_controls_mean": counterfactual["delta_controls_mean"],
                    "delta_controls_std": counterfactual["delta_controls_std"],
                    "z_score": counterfactual["z_score"],
                    "percentile_rank": counterfactual["percentile_rank"],
                    "p_value": counterfactual["p_value"],
                    "gmw_baseline_overlap_pct": gmw_eval["gmw_baseline_overlap_pct"],
                },
                "sufficiency_breakdown": {
                    **sufficiency["breakdown"],
                    "score_0_100": sufficiency["score_0_100"],
                    "explanations": sufficiency["explanations"],
                },
                "verdict_explanation": verdict_info["verdict_explanation"],
                "indicative_carbon": verdict_info["indicative_carbon"],
                "source_reconciliation": reconciliation,
                "disturbance_recovery": disturbance,
                "data_origin": data_origin,
                "stac_metadata": stac_sample,
                "satellite_provenance": satellite_provenance,
                "evidence_requests": ev_req_by_code.get(code, []),
                "verification_decisions": decisions_for_claim,
                "inspection_schedules": insp_by_code.get(code, []),
                "evidence_uploads": uploads_by_code.get(code, []),
                "workflow_state": wf_by_code.get(
                    code,
                    {
                        "claim_code": code,
                        "community_photo_count": 0,
                        "community_survival_notes": None,
                        "community_submitted_by": None,
                        "community_submitted_at": None,
                        "reconciliation_signed_off": 0,
                        "reconciliation_signed_off_by": None,
                        "reconciliation_signed_off_at": None,
                        "reconciliation_signoff_note": None,
                        "last_inspection_by": None,
                        "last_inspection_at": None,
                        "last_inspection_notes": None,
                        "last_inspection_survival_pct": None,
                    },
                ),
            }
        )

    return evaluated
