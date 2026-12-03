"""Phase 5 tests: satellite data provenance transparency and historical comparisons."""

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
    test_db = tmp_path / "tideproof_phase5.db"
    shutil.copy2(src_db, test_db)
    monkeypatch.setattr(db_mod, "DB_PATH", test_db)
    db_mod.run_migrations(test_db)
    warm_cache(test_db)
    yield TestClient(app)
    warm_cache(src_db)


def test_satellite_provenance_distinguishes_real_stac_synthetic_and_pending(isolated_client: TestClient) -> None:
    c1 = isolated_client.get("/api/claims/CLM-2024-001").json()
    p1 = c1["satellite_provenance"]
    assert p1["has_real_stac_scene_metadata"] is True
    assert p1["actual_satellite_observations"]["available"] is True
    assert p1["actual_satellite_observations"]["scene_id"] == "S2C_44PLT_20261130_0_L2A"
    assert p1["actual_satellite_observations"]["cloud_cover_pct"] == 8.38
    assert p1["synthetic_demonstration_observations"]["present"] is True
    assert p1["historical_gmw_baseline"]["baseline_year"] == 2020
    assert p1["derived_vegetation_indices"]["indices"] == ["NDVI", "MNDWI"]

    c3 = isolated_client.get("/api/claims/CLM-2024-003").json()
    p3 = c3["satellite_provenance"]
    assert p3["data_origin"] == "synthetic_demo"
    assert p3["actual_satellite_observations"]["available"] is False
    assert p3["synthetic_demonstration_observations"]["present"] is True

    comm_headers = {
        "Authorization": f"Bearer {isolated_client.post('/api/auth/login', json={'username': 'shg_lead', 'password': 'tideproof123', 'portal': 'community'}).json()['access_token']}"
    }
    created = isolated_client.post(
        "/api/claims",
        json={
            "site_name": "Pending Satellite Site",
            "community_name": "Pichavaram Women's SHG",
            "region": "Pichavaram Estuary",
            "claimed_planting_date": "2026-08-01",
            "area_hectares": 2.4,
            "sapling_count": 3200,
            "community_notes": "New coastal planting awaiting first cloud-free pass.",
            "center_lon": 79.781,
            "center_lat": 11.421,
        },
        headers=comm_headers,
    )
    assert created.status_code == 201
    p_new = created.json()["claim_detail"]["satellite_provenance"]
    assert p_new["data_origin"] == "pending_satellite_observations"
    assert p_new["actual_satellite_observations"]["available"] is False
    assert p_new["synthetic_demonstration_observations"]["present"] is False
    assert p_new["derived_vegetation_indices"]["indices"] == []
