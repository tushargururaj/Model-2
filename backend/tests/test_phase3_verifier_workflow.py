"""Phase 3 tests: verifier notes, official human decisions, evidence requests, and inspection scheduling."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import backend.database as db_mod  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services.evaluator import warm_cache  # noqa: E402


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    src_db = ROOT_DIR / "backend" / "tideproof.db"
    test_db = tmp_path / "tideproof_phase3.db"
    shutil.copy2(src_db, test_db)
    monkeypatch.setattr(db_mod, "DB_PATH", test_db)
    db_mod.run_migrations(test_db)
    warm_cache(test_db)
    yield TestClient(app)
    warm_cache(src_db)


def _login_headers(client: TestClient, username: str, portal: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"username": username, "password": "tideproof123", "portal": portal})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_human_decisions_evidence_requests_and_inspections(isolated_client: TestClient) -> None:
    aud_headers = _login_headers(isolated_client, "auditor", "verifier_admin")
    comm_headers = _login_headers(isolated_client, "shg_lead", "community")
    buyer_headers = _login_headers(isolated_client, "buyer", "verifier_admin")

    # 1. Automated recommendation stays distinct from human verification decision
    note_resp = isolated_client.post(
        "/api/claims/CLM-2024-015/decisions",
        json={"entry_kind": "NOTE", "note": "Reviewed initial planting logbook."},
        headers=aud_headers,
    )
    assert note_resp.status_code == 200
    assert note_resp.json()["claim_detail"]["official_human_decision"] is None

    dec_resp = isolated_client.post(
        "/api/claims/CLM-2024-015/decisions",
        json={
            "entry_kind": "DECISION",
            "official_decision": "NEEDS_ADDITIONAL_EVIDENCE",
            "note": "Plot too young for optical certainty; awaiting 14-month canopy check.",
        },
        headers=aud_headers,
    )
    assert dec_resp.status_code == 200
    detail = dec_resp.json()["claim_detail"]
    assert detail["automated_recommendation"] == "NOT YET VERIFIABLE"
    assert detail["official_human_decision"]["official_decision"] == "NEEDS_ADDITIONAL_EVIDENCE"

    # Community & Buyer cannot record verifier decisions
    assert (
        isolated_client.post(
            "/api/claims/CLM-2024-015/decisions",
            json={"entry_kind": "DECISION", "official_decision": "APPROVED_CONSISTENT", "note": "Self approve"},
            headers=comm_headers,
        ).status_code
        == 403
    )
    assert (
        isolated_client.post(
            "/api/claims/CLM-2024-015/decisions",
            json={"entry_kind": "NOTE", "note": "Buyer note"},
            headers=buyer_headers,
        ).status_code
        == 403
    )

    # 2. Additional evidence request lifecycle
    req_resp = isolated_client.post(
        "/api/claims/CLM-2024-015/evidence-requests",
        json={"request_note": "Upload GPS-stamped north canal transect photos."},
        headers=aud_headers,
    )
    assert req_resp.status_code == 200
    req_id = req_resp.json()["claim_detail"]["evidence_requests"][0]["id"]
    assert req_resp.json()["claim_detail"]["evidence_requests"][0]["status"] == "OPEN"

    # Community responds -> SUBMITTED
    sub_resp = isolated_client.patch(
        f"/api/claims/CLM-2024-015/evidence-requests/{req_id}",
        json={"status": "SUBMITTED"},
        headers=comm_headers,
    )
    assert sub_resp.status_code == 200
    assert sub_resp.json()["claim_detail"]["evidence_requests"][0]["status"] == "SUBMITTED"

    # Community cannot mark RESOLVED
    assert (
        isolated_client.patch(
            f"/api/claims/CLM-2024-015/evidence-requests/{req_id}",
            json={"status": "RESOLVED"},
            headers=comm_headers,
        ).status_code
        == 403
    )

    # Verifier marks RESOLVED
    res_resp = isolated_client.patch(
        f"/api/claims/CLM-2024-015/evidence-requests/{req_id}",
        json={"status": "RESOLVED"},
        headers=aud_headers,
    )
    assert res_resp.status_code == 200
    assert res_resp.json()["claim_detail"]["evidence_requests"][0]["status"] == "RESOLVED"

    # 3. Inspection scheduling & status updates
    sched_resp = isolated_client.post(
        "/api/claims/CLM-2024-021/inspections",
        json={
            "scheduled_date": "2026-12-20",
            "assigned_inspector": "R. Nair",
            "priority_note": "Adjudicate overlapping boundary with CLM-2024-022",
        },
        headers=aud_headers,
    )
    assert sched_resp.status_code == 200
    insp_id = sched_resp.json()["claim_detail"]["inspection_schedules"][0]["id"]

    upd_resp = isolated_client.patch(
        f"/api/claims/CLM-2024-021/inspections/{insp_id}",
        json={
            "status": "COMPLETED",
            "observed_survival_pct": 79.0,
            "inspection_notes": "Confirmed boundary pegs along western creek.",
        },
        headers=aud_headers,
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["claim_detail"]["inspection_schedules"][0]["status"] == "COMPLETED"
    assert upd_resp.json()["claim_detail"]["workflow_state"]["last_inspection_survival_pct"] == 79.0

    list_insp = isolated_client.get("/api/audit/inspections", headers=aud_headers)
    assert list_insp.status_code == 200
    assert list_insp.json()["total"] >= 1
