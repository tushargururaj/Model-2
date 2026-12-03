"""Phase 2 tests: /health endpoint, CORS allowlist configuration, and core API connectivity."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.main import app, get_allowed_cors_origins  # noqa: E402

client = TestClient(app)


def test_health_and_core_endpoints() -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["service"] == "tideproof-backend"

    claims = client.get("/api/claims")
    assert claims.status_code == 200
    assert claims.json()["total"] >= 24

    gmw = client.get("/api/layers/gmw")
    assert gmw.status_code == 200
    assert len(gmw.json()["features"]) == 8

    ledger = client.get("/api/ledger")
    assert ledger.status_code == 200
    assert ledger.json()["valid"] is True

    val = client.get("/api/validation/summary")
    assert val.status_code == 200
    assert val.json()["total_cases"] == 160


def test_cors_headers_and_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    resp = client.options(
        "/api/claims",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"

    monkeypatch.setenv("TIDEPROOF_ENV", "production")
    monkeypatch.setenv("TIDEPROOF_CORS_ORIGINS", "https://tideproof.example.com, https://app.tideproof.org/")
    prod_origins = get_allowed_cors_origins()
    assert prod_origins == ["https://tideproof.example.com", "https://app.tideproof.org"]
    assert "*" not in prod_origins
    assert "http://localhost:5173" not in prod_origins
