"""Phase 4 tests: secure community photograph uploads, validation, storage, and access control."""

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

VALID_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"


@pytest.fixture()
def isolated_upload_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    src_db = ROOT_DIR / "backend" / "tideproof.db"
    test_db = tmp_path / "tideproof_phase4.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_db, test_db)
    monkeypatch.setattr(db_mod, "DB_PATH", test_db)
    monkeypatch.setenv("TIDEPROOF_UPLOAD_DIR", str(upload_dir))
    db_mod.run_migrations(test_db)
    warm_cache(test_db)
    yield TestClient(app), upload_dir
    warm_cache(src_db)


def test_secure_photo_upload_and_authorization(isolated_upload_client: tuple[TestClient, Path]) -> None:
    client, upload_dir = isolated_upload_client

    comm_headers = {
        "Authorization": f"Bearer {client.post('/api/auth/login', json={'username': 'shg_lead', 'password': 'tideproof123', 'portal': 'community'}).json()['access_token']}"
    }
    aud_headers = {
        "Authorization": f"Bearer {client.post('/api/auth/login', json={'username': 'auditor', 'password': 'tideproof123', 'portal': 'verifier_admin'}).json()['access_token']}"
    }
    buyer_headers = {
        "Authorization": f"Bearer {client.post('/api/auth/login', json={'username': 'buyer', 'password': 'tideproof123', 'portal': 'verifier_admin'}).json()['access_token']}"
    }
    other_reg = client.post(
        "/api/auth/register",
        json={
            "username": "other_org_user",
            "email": "other@coastal.org",
            "password": "Password123!",
            "display_name": "Other User",
            "organization": "Unrelated Org",
        },
    ).json()
    other_headers = {"Authorization": f"Bearer {other_reg['access_token']}"}

    # 1. Reject non-image disguised as jpg
    bad_file = client.post(
        "/api/claims/CLM-2024-015/evidence-uploads",
        files=[("files", ("payload.jpg", b"<script>alert(1)</script>", "image/jpeg"))],
        data={"caption": "Fake image"},
        headers=comm_headers,
    )
    assert bad_file.status_code == 400

    # 2. Reject community user uploading to another org's claim
    unauth_claim = client.post(
        "/api/claims/CLM-2024-001/evidence-uploads",
        files=[("files", ("plot.png", VALID_PNG, "image/png"))],
        data={"caption": "Wrong org"},
        headers=comm_headers,
    )
    assert unauth_claim.status_code == 403

    # 3. Valid upload with traversal-like filename is safely stored under UUID
    ok_upload = client.post(
        "/api/claims/CLM-2024-015/evidence-uploads",
        files=[("files", ("../../canal_bank.png", VALID_PNG, "image/png"))],
        data={"caption": "Canal bank saplings GPS checkpoint"},
        headers=comm_headers,
    )
    assert ok_upload.status_code == 200
    body = ok_upload.json()
    assert body["ledger_block"]["action"] == "COMMUNITY_PHOTO_UPLOADED"
    uploads = body["claim_detail"]["evidence_uploads"]
    assert len(uploads) == 1
    assert uploads[0]["uploaded_by_username"] == "shg_lead"
    file_url = uploads[0]["file_url"]
    assert any(p.is_file() for p in upload_dir.iterdir())

    # 4. File access permissions: unauthenticated=401, other_org=403, buyer=403, owner=200, auditor=200
    assert client.get(file_url).status_code == 401
    assert client.get(file_url, headers=other_headers).status_code == 403
    assert client.get(file_url, headers=buyer_headers).status_code == 403

    owner_get = client.get(file_url, headers=comm_headers)
    assert owner_get.status_code == 200
    assert owner_get.content == VALID_PNG

    auditor_get = client.get(file_url, headers=aud_headers)
    assert auditor_get.status_code == 200
    assert auditor_get.content == VALID_PNG
