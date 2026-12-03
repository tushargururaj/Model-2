"""Tests for TideProof spatial, sufficiency, counterfactual, verdict, audit, and API layers."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.main import app  # noqa: E402
from backend.services.evaluator import evaluate_all_claims  # noqa: E402

client = TestClient(app)


def test_all_four_verdicts_present() -> None:
    evaluated = evaluate_all_claims()
    assert len(evaluated) == 24
    verdicts = {c["verdict"] for c in evaluated}
    assert verdicts == {"CONSISTENT", "CONTRADICTED", "NOT YET VERIFIABLE", "DISPUTED"}

    by_id = {c["claim_id"]: c for c in evaluated}
    assert by_id["CLM-2024-001"]["verdict"] == "CONSISTENT"
    assert by_id["CLM-2024-009"]["verdict"] == "CONTRADICTED"
    assert by_id["CLM-2024-012"]["verdict"] == "CONTRADICTED"
    assert by_id["CLM-2024-015"]["verdict"] == "NOT YET VERIFIABLE"
    assert by_id["CLM-2024-017"]["verdict"] == "NOT YET VERIFIABLE"
    assert by_id["CLM-2024-019"]["verdict"] == "NOT YET VERIFIABLE"
    assert by_id["CLM-2024-021"]["verdict"] == "DISPUTED"
    assert by_id["CLM-2024-023"]["verdict"] == "DISPUTED"


def test_spatial_overlap_detection() -> None:
    evaluated = evaluate_all_claims()
    by_id = {c["claim_id"]: c for c in evaluated}
    assert by_id["CLM-2024-021"]["overlap_ids"] == ["CLM-2024-022"]
    assert by_id["CLM-2024-022"]["overlap_ids"] == ["CLM-2024-021"]
    assert by_id["CLM-2024-023"]["overlap_ids"] == ["CLM-2024-024"]
    assert by_id["CLM-2024-024"]["overlap_ids"] == ["CLM-2024-023"]
    assert by_id["CLM-2024-001"]["overlap_ids"] == []


def test_counterfactual_matching_and_sufficiency() -> None:
    evaluated = evaluate_all_claims()
    by_id = {c["claim_id"]: c for c in evaluated}

    consistent = by_id["CLM-2024-001"]
    stats = consistent["statistical_comparison"]
    assert stats["matched_control_count"] == 5
    assert stats["did_effect_size"] >= 0.15
    assert stats["z_score"] >= 1.5
    assert 0.0 <= stats["percentile_rank"] <= 100.0
    assert consistent["sufficiency_breakdown"]["score_0_100"] >= 55.0

    # Unverifiable cases must fail sufficiency (< 55)
    for uid in ("CLM-2024-015", "CLM-2024-017", "CLM-2024-019"):
        assert by_id[uid]["sufficiency_breakdown"]["score_0_100"] < 55.0


def test_verdict_explanations_and_carbon_bounds() -> None:
    evaluated = evaluate_all_claims()
    for claim in evaluated:
        exp = claim["verdict_explanation"]
        assert len(exp["evidence_supports"]) >= 1
        assert len(exp["evidence_cannot_establish"]) >= 1
        carbon = claim["indicative_carbon"]
        assert carbon["unit"] == "tCO2e"
        if claim["verdict"] == "CONSISTENT":
            assert carbon["status"] == "indicative"
            assert carbon["estimate_tco2e_low"] <= carbon["estimate_tco2e_mid"] <= carbon["estimate_tco2e_high"]
        else:
            assert carbon["status"] == "withheld"
            assert carbon["estimate_tco2e_low"] is None
            assert carbon["withheld_reason"]
        assert "disturbance_recovery" in claim
        assert claim["disturbance_recovery"]["survival_pct_low"] < claim["disturbance_recovery"]["survival_pct_high"]


def test_api_claims_and_detail_endpoints() -> None:
    resp = client.get("/api/claims")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 24
    assert len(body["claims"]) == 24
    sample = body["claims"][0]
    for key in (
        "claim_id",
        "project_name",
        "proponent",
        "region",
        "claimed_area_ha",
        "planting_year",
        "verdict",
        "evidence_sufficiency_score",
        "overlap_ids",
        "priority_score",
        "centroid",
        "geometry",
    ):
        assert key in sample

    detail_resp = client.get("/api/claims/CLM-2024-001")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["time_series"]) == 32
    assert "statistical_comparison" in detail
    assert "sufficiency_breakdown" in detail
    assert "verdict_explanation" in detail
    assert "indicative_carbon" in detail

    missing_resp = client.get("/api/claims/CLM-999")
    assert missing_resp.status_code == 404


def test_api_gmw_layer_endpoint() -> None:
    resp = client.get("/api/layers/gmw")
    assert resp.status_code == 200
    body = resp.json()
    assert body["type"] == "FeatureCollection"
    assert len(body["features"]) == 8
    assert body["metadata"]["crs"] == "EPSG:4326"


def test_api_audit_prioritize_endpoint() -> None:
    resp = client.post(
        "/api/audit/prioritize",
        json={
            "budget_count": 5,
            "filters": {
                "verdicts": ["CONTRADICTED", "DISPUTED", "NOT YET VERIFIABLE"],
                "regions": [],
                "min_area_ha": 1.0,
                "include_overlaps_only": False,
            },
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["budget_count"] == 5
    assert len(body["ranked_claims"]) == 5
    scores = [c["priority_score"] for c in body["ranked_claims"]]
    assert scores == sorted(scores, reverse=True)
    assert body["verification_value_summary"]["area_coverage_pct"] > 0.0

    bad_resp = client.post("/api/audit/prioritize", json={"budget_count": 0})
    assert bad_resp.status_code == 422

    # Ensure budget_count > 10 is honored without silent capping
    resp_13 = client.post("/api/audit/prioritize", json={"budget_count": 13})
    assert resp_13.status_code == 200
    assert len(resp_13.json()["ranked_claims"]) == 13


def test_source_reconciliation_discrepancies() -> None:
    detail_resp = client.get("/api/claims/CLM-2024-002")
    assert detail_resp.status_code == 200
    rec = detail_resp.json()["source_reconciliation"]
    assert len(rec["sources"]) == 3
    assert rec["has_any_discrepancy"] is True
    assert rec["discrepancies"]["area"] is True
    assert rec["discrepancies"]["sapling_count"] is True
    assert len(rec["rationale"]) == 3


def _auditor_headers() -> dict[str, str]:
    res = client.post("/api/auth/login", json={"username": "auditor", "password": "tideproof123"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_sha256_ledger_tamper_and_reset() -> None:
    headers = _auditor_headers()
    clean = client.get("/api/ledger")
    assert clean.status_code == 200
    assert clean.json()["valid"] is True
    assert clean.json()["total_blocks"] >= 28
    head_hash = clean.json()["latest_block_hash"]

    # Anchored hash verification (matching vs mismatched)
    anchor_ok = client.post("/api/ledger/verify", json={"anchored_hash": head_hash})
    assert anchor_ok.status_code == 200
    assert anchor_ok.json()["valid"] is True
    assert anchor_ok.json()["anchor_status"] == "matched"

    anchor_bad = client.post("/api/ledger/verify", json={"anchored_hash": "deadbeef" * 8})
    assert anchor_bad.status_code == 200
    assert anchor_bad.json()["valid"] is False
    assert anchor_bad.json()["anchor_status"] == "mismatch"

    tampered = client.post("/api/ledger/simulate-tamper", json={"block_index": 3}, headers=headers)
    assert tampered.status_code == 200
    body = tampered.json()
    assert body["valid"] is False
    assert 3 in body["tampered_block_indices"]
    assert 3 in body["broken_block_indices"]
    assert len(body["broken_block_indices"]) > 1

    verified = client.post("/api/ledger/verify")
    assert verified.status_code == 200
    assert verified.json()["valid"] is False

    restored = client.post("/api/ledger/reset", headers=headers)
    assert restored.status_code == 200
    assert restored.json()["valid"] is True
    assert restored.json()["broken_block_indices"] == []


def test_validation_stress_suite_confusion_matrix() -> None:
    resp = client.post("/api/validation/run")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_cases"] == 160
    assert body["tamper_tests"] == 15
    metrics = body["metrics"]
    assert metrics["precision"] >= 0.85
    assert metrics["recall"] >= 0.85
    assert len(metrics["precision_ci_95"]) == 2
    assert len(metrics["recall_ci_95"]) == 2
    assert len(metrics["f1_ci_95"]) == 2
    assert metrics["tamper_detection_rate_pct"] == 100.0
    assert metrics["overlap_detection_rate_pct"] == 100.0
    assert len(body["known_failure_modes"]) >= 2
    cm = body["confusion_matrix"]
    assert cm["DISPUTED"]["DISPUTED"] == 40
