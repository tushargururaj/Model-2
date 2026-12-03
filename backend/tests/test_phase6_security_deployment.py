"""Phase 6 tests: production JWT enforcement, demo password blocking, password rotation, and DB preservation."""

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
from backend.services.auth import get_jwt_secret  # noqa: E402
from backend.services.evaluator import warm_cache  # noqa: E402


@pytest.fixture()
def isolated_prod_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    src_db = ROOT_DIR / "backend" / "tideproof.db"
    test_db = tmp_path / "persistent" / "tideproof.db"
    monkeypatch.setattr(db_mod, "DB_PATH", test_db)
    # Verify safe bootstrap when persistent DB path does not yet exist
    db_mod.run_migrations(test_db)
    warm_cache(test_db)
    yield TestClient(app), test_db
    warm_cache(src_db)


def test_production_security_controls_and_db_preservation(
    isolated_prod_client: tuple[TestClient, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, test_db = isolated_prod_client

    # 1. Production requires strong JWT secret
    monkeypatch.setenv("TIDEPROOF_ENV", "production")
    monkeypatch.delenv("TIDEPROOF_JWT_SECRET", raising=False)
    with pytest.raises(RuntimeError):
        get_jwt_secret()

    monkeypatch.setenv("TIDEPROOF_JWT_SECRET", "prod-secret-at-least-thirty-two-characters-long-2026")
    assert len(get_jwt_secret()) >= 32

    # 2. Production blocks unauthenticated reads & shared demo passwords
    assert client.get("/api/claims").status_code == 401
    assert client.get("/api/ledger").status_code == 401
    assert client.get("/health").status_code == 200

    blocked_demo = client.post(
        "/api/auth/login",
        json={"username": "auditor", "password": "tideproof123", "portal": "verifier_admin"},
    )
    assert blocked_demo.status_code == 403

    # 3. Newly registered community user works in production and can rotate password
    reg = client.post(
        "/api/auth/register",
        json={
            "username": "prod_comm_user",
            "email": "prod@mangrove.org",
            "password": "ProdPassword#2026",
            "display_name": "Meenakshi T.",
            "organization": "Prod Mangrove Trust",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Rotate password
    rot = client.post(
        "/api/auth/change-password",
        json={"current_password": "ProdPassword#2026", "new_password": "RotatedPassword#2026"},
        headers=headers,
    )
    assert rot.status_code == 200

    # Verify new password works and old fails
    assert (
        client.post(
            "/api/auth/login",
            json={"username": "prod_comm_user", "password": "ProdPassword#2026", "portal": "community"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/login",
            json={"username": "prod_comm_user", "password": "RotatedPassword#2026", "portal": "community"},
        ).status_code
        == 200
    )

    # 4. Re-running run_migrations() on existing DB preserves all 24 claims + user
    db_mod.run_migrations(test_db)
    with db_mod.get_connection(test_db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0] == 24
        assert conn.execute("SELECT 1 FROM users WHERE username = 'prod_comm_user'").fetchone() is not None
