"""Tests for offline JWT authentication, RBAC role enforcement, and ledger-signed actions."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.main import app  # noqa: E402

client = TestClient(app)


def _login(username: str, password: str = "tideproof123") -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_login_valid_and_invalid_credentials() -> None:
    bad = client.post("/api/auth/login", json={"username": "auditor", "password": "wrong"})
    assert bad.status_code == 401

    unauth = client.get("/api/auth/me")
    assert unauth.status_code == 401

    for username, expected_role in (
        ("shg_lead", "community_lead"),
        ("auditor", "field_auditor"),
        ("buyer", "carbon_buyer"),
    ):
        headers = _login(username)
        me = client.get("/api/auth/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["user"]["role"] == expected_role


def test_rbac_role_enforcement() -> None:
    buyer_headers = _login("buyer")
    lead_headers = _login("shg_lead")
    auditor_headers = _login("auditor")

    # Carbon buyer cannot sign off reconciliation or simulate tampering
    r_signoff_buyer = client.post(
        "/api/claims/CLM-2024-002/reconcile-signoff",
        json={"audit_note": "Buyer attempt"},
        headers=buyer_headers,
    )
    assert r_signoff_buyer.status_code == 403

    r_tamper_buyer = client.post("/api/ledger/simulate-tamper", headers=buyer_headers)
    assert r_tamper_buyer.status_code == 403

    # Community lead also cannot sign off reconciliation
    r_signoff_lead = client.post(
        "/api/claims/CLM-2024-002/reconcile-signoff",
        json={"audit_note": "Lead attempt"},
        headers=lead_headers,
    )
    assert r_signoff_lead.status_code == 403

    # Field auditor succeeds on reconciliation sign-off & field inspection
    r_signoff_aud = client.post(
        "/api/claims/CLM-2024-002/reconcile-signoff",
        json={"audit_note": "Verified by field auditor"},
        headers=auditor_headers,
    )
    assert r_signoff_aud.status_code == 200
    assert r_signoff_aud.json()["ledger_block"]["action"] == "RECONCILIATION_APPROVED"

    r_insp_aud = client.post(
        "/api/claims/CLM-2024-002/field-inspection",
        json={"inspection_notes": "Canal banks intact", "observed_survival_pct": 81.5},
        headers=auditor_headers,
    )
    assert r_insp_aud.status_code == 200
    assert r_insp_aud.json()["ledger_block"]["action"] == "FIELD_INSPECTION_LOGGED"


def test_community_evidence_appends_valid_sha256_block() -> None:
    lead_headers = _login("shg_lead")
    auditor_headers = _login("auditor")

    resp = client.post(
        "/api/claims/CLM-2024-015/community-evidence",
        json={
            "photo_count": 6,
            "sapling_count": 13400,
            "survival_notes": "Geotagged canal-bank photos logged by SHG",
        },
        headers=lead_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ledger_block"]["action"] == "COMMUNITY_EVIDENCE_SUBMITTED"
    assert body["claim_detail"]["workflow_state"]["community_photo_count"] == 6

    # Chain must verify cleanly after appending new signed block
    verify_resp = client.post("/api/ledger/verify", json={})
    assert verify_resp.status_code == 200
    assert verify_resp.json()["valid"] is True
    assert verify_resp.json()["broken_block_indices"] == []

    # Reset demo ledger cleanly
    reset_resp = client.post("/api/ledger/reset", headers=auditor_headers)
    assert reset_resp.status_code == 200
    assert reset_resp.json()["valid"] is True
