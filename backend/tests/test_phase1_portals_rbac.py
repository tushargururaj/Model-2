"""Phase 1 tests: two-portal auth, registration, password reset, strict RBAC, and admin APIs."""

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
    """Run tests against an isolated copy of tideproof.db so live records stay untouched."""
    src_db = ROOT_DIR / "backend" / "tideproof.db"
    test_db = tmp_path / "tideproof_test.db"
    shutil.copy2(src_db, test_db)
    monkeypatch.setattr(db_mod, "DB_PATH", test_db)
    db_mod.run_migrations(test_db)
    warm_cache(test_db)
    yield TestClient(app)
    # Restore evaluator cache against original DB after test
    warm_cache(src_db)


def test_portal_separation_and_email_login(isolated_client: TestClient) -> None:
    # Community portal rejects auditor & admin
    r_aud_comm = isolated_client.post(
        "/api/auth/login",
        json={"username": "auditor", "password": "tideproof123", "portal": "community"},
    )
    assert r_aud_comm.status_code == 403

    r_adm_comm = isolated_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "tideproof-admin-2026", "portal": "community"},
    )
    assert r_adm_comm.status_code == 403

    # Verifier/Admin portal rejects community user
    r_comm_ver = isolated_client.post(
        "/api/auth/login",
        json={"username": "shg_lead", "password": "tideproof123", "portal": "verifier_admin"},
    )
    assert r_comm_ver.status_code == 403

    # Email login works in matching portal
    r_email_ok = isolated_client.post(
        "/api/auth/login",
        json={"username": "auditor@tideproof.local", "password": "tideproof123", "portal": "verifier_admin"},
    )
    assert r_email_ok.status_code == 200
    assert r_email_ok.json()["user"]["role"] == "field_auditor"


def test_registration_password_reset_and_community_scoping(isolated_client: TestClient) -> None:
    # 1. Register new community user
    reg_resp = isolated_client.post(
        "/api/auth/register",
        json={
            "username": "vellar_youth",
            "email": "vellar@coastal.org",
            "password": "StrongPassword123!",
            "display_name": "Priya S.",
            "organization": "Vellar Youth Mangrove Collective",
        },
    )
    assert reg_resp.status_code == 201
    reg_data = reg_resp.json()
    assert reg_data["user"]["role"] == "community_lead"
    headers = {"Authorization": f"Bearer {reg_data['access_token']}"}

    # 2. Community user sees 0 claims initially (cannot see other orgs' 24 claims)
    list_before = isolated_client.get("/api/claims", headers=headers)
    assert list_before.status_code == 200
    assert list_before.json()["total"] == 0

    # Cannot inspect another org's claim
    other_claim = isolated_client.get("/api/claims/CLM-2024-001", headers=headers)
    assert other_claim.status_code == 403

    # Cannot access verifier/admin endpoints
    assert isolated_client.post("/api/audit/prioritize", json={"budget_count": 3}, headers=headers).status_code == 403
    assert isolated_client.get("/api/ledger", headers=headers).status_code == 403
    assert isolated_client.get("/api/validation/summary", headers=headers).status_code == 403
    assert isolated_client.get("/api/admin/users", headers=headers).status_code == 403

    # 3. Submit new plantation claim
    create_resp = isolated_client.post(
        "/api/claims",
        json={
            "site_name": "Vellar Creek South Nursery",
            "community_name": "Vellar Youth Mangrove Collective",
            "region": "Pichavaram Estuary",
            "claimed_planting_date": "2026-07-01",
            "area_hectares": 3.5,
            "sapling_count": 5200,
            "species": "Rhizophora mucronata",
            "planting_method": "Intertidal trench planting",
            "community_notes": "Planted along degraded mudflat east of main channel.",
            "center_lon": 79.785,
            "center_lat": 11.422,
        },
        headers=headers,
    )
    assert create_resp.status_code == 201
    new_claim_id = create_resp.json()["claim_id"]
    assert create_resp.json()["claim_detail"]["verdict"] == "NOT YET VERIFIABLE"

    # Community user now sees ONLY their 1 claim
    list_after = isolated_client.get("/api/claims", headers=headers)
    assert list_after.status_code == 200
    assert list_after.json()["total"] == 1
    assert list_after.json()["claims"][0]["claim_id"] == new_claim_id

    # 4. Forgot password -> reset password workflow
    forgot_resp = isolated_client.post("/api/auth/forgot-password", json={"identifier": "vellar@coastal.org"})
    assert forgot_resp.status_code == 200
    token = forgot_resp.json()["local_recovery_token"]
    assert token

    reset_resp = isolated_client.post(
        "/api/auth/reset-password",
        json={"token": token, "new_password": "UpdatedPassword456!"},
    )
    assert reset_resp.status_code == 200

    # Old password fails, new password succeeds
    old_login = isolated_client.post(
        "/api/auth/login",
        json={"username": "vellar_youth", "password": "StrongPassword123!", "portal": "community"},
    )
    assert old_login.status_code == 401
    new_login = isolated_client.post(
        "/api/auth/login",
        json={"username": "vellar_youth", "password": "UpdatedPassword456!", "portal": "community"},
    )
    assert new_login.status_code == 200


def test_admin_permissions_enforced_separately_from_verifier(isolated_client: TestClient) -> None:
    aud_res = isolated_client.post(
        "/api/auth/login",
        json={"username": "auditor", "password": "tideproof123", "portal": "verifier_admin"},
    )
    assert aud_res.status_code == 200
    aud_headers = {"Authorization": f"Bearer {aud_res.json()['access_token']}"}

    # Verifier must NOT receive admin privileges
    assert isolated_client.get("/api/admin/users", headers=aud_headers).status_code == 403
    assert isolated_client.get("/api/admin/config", headers=aud_headers).status_code == 403
    assert isolated_client.get("/api/admin/audit-records", headers=aud_headers).status_code == 403

    # Admin login succeeds & manages users/config
    adm_res = isolated_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "tideproof-admin-2026", "portal": "verifier_admin"},
    )
    assert adm_res.status_code == 200
    adm_headers = {"Authorization": f"Bearer {adm_res.json()['access_token']}"}

    users_resp = isolated_client.get("/api/admin/users", headers=adm_headers)
    assert users_resp.status_code == 200
    assert users_resp.json()["total"] >= 4

    created_ver = isolated_client.post(
        "/api/admin/users",
        json={
            "username": "verifier_2",
            "email": "verifier2@tideproof.local",
            "password": "VerifierPass123!",
            "display_name": "K. Menon",
            "organization": "Coastal Audit Council",
            "role": "field_auditor",
        },
        headers=adm_headers,
    )
    assert created_ver.status_code == 201
    assert created_ver.json()["user"]["role"] == "field_auditor"

    cfg_resp = isolated_client.put(
        "/api/admin/config",
        json={"configs": {"min_sufficiency_threshold": "58.0"}},
        headers=adm_headers,
    )
    assert cfg_resp.status_code == 200
    assert any(c["key"] == "min_sufficiency_threshold" and c["value"] == "58.0" for c in cfg_resp.json()["configs"])
