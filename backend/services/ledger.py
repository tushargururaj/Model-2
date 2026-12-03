"""Tamper-evident SHA-256 hash-chain audit ledger (local SQLite, non-blockchain)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.database import get_connection


def canonicalize_payload(payload: dict[str, Any] | str) -> str:
    """Return canonical sorted-key JSON string for deterministic hashing."""
    obj = json.loads(payload) if isinstance(payload, str) else payload
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def compute_block_hash(
    previous_hash: str,
    payload_json: str,
    timestamp: str,
    editor_role: str,
) -> str:
    """Compute SHA256(previous_hash + canonical_payload + timestamp + editor_role)."""
    canonical = canonicalize_payload(payload_json)
    raw = f"{previous_hash}{canonical}{timestamp}{editor_role}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_clean_ledger_rows(claims: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    """Build deterministic, valid SHA-256 hash-chain rows from claim records."""
    rows: list[tuple[Any, ...]] = []
    prev_hash = "0" * 64
    block_idx = 0

    for idx, claim in enumerate(claims):
        code = claim["claim_code"]
        ts = f"2025-01-{(idx % 28) + 1:02d}T09:{(idx * 7) % 60:02d}:00Z"
        role = ["Field Officer", "Forest Registry", "Verification Engine"][idx % 3]
        payload_obj = {
            "claim_id": code,
            "site_name": claim["site_name"],
            "area_hectares": round(float(claim["area_hectares"]), 2),
            "claimed_planting_date": claim["claimed_planting_date"],
            "gmw_pre_restoration_cover_pct": round(float(claim["gmw_pre_restoration_cover_pct"]), 2),
        }
        payload_str = canonicalize_payload(payload_obj)
        b_hash = compute_block_hash(prev_hash, payload_str, ts, role)
        rows.append((block_idx, code, ts, role, "CLAIM_REGISTERED", payload_str, prev_hash, b_hash))
        prev_hash = b_hash
        block_idx += 1

    # Add 4 synthetic verification/reconciliation audit events at the tail
    extra_events = [
        ("CLM-2024-001", "2025-03-10T11:15:00Z", "Verification Engine", "COUNTERFACTUAL_VERIFIED", {"claim_id": "CLM-2024-001", "verdict": "CONSISTENT", "did_ndvi": 0.19}),
        ("CLM-2024-009", "2025-03-11T14:20:00Z", "Forest Registry", "BASELINE_FLAGGED", {"claim_id": "CLM-2024-009", "gmw_cover_pct": 85.02, "status": "CONTRADICTED"}),
        ("CLM-2024-021", "2025-03-12T10:05:00Z", "Field Officer", "BOUNDARY_DISPUTE_LOGGED", {"claim_id": "CLM-2024-021", "overlap_with": "CLM-2024-022"}),
        ("CLM-2024-002", "2025-03-14T16:45:00Z", "Verification Engine", "SOURCE_RECONCILED", {"claim_id": "CLM-2024-002", "reconciled_area_ha": 9.81}),
    ]
    for code, ts, role, action, payload_obj in extra_events:
        payload_str = canonicalize_payload(payload_obj)
        b_hash = compute_block_hash(prev_hash, payload_str, ts, role)
        rows.append((block_idx, code, ts, role, action, payload_str, prev_hash, b_hash))
        prev_hash = b_hash
        block_idx += 1

    return rows


def verify_ledger(
    db_path: Path | None = None,
    anchored_hash: str | None = None,
) -> dict[str, Any]:
    """Recompute every SHA-256 hash sequentially from genesis and optionally verify against an anchored head hash."""
    with get_connection(db_path) as conn:
        blocks = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM audit_ledger ORDER BY block_index ASC"
            ).fetchall()
        ]

    expected_prev = "0" * 64
    broken_indices: list[int] = []
    tampered_indices: list[int] = []
    evaluated_blocks: list[dict[str, Any]] = []

    for blk in blocks:
        recomputed_from_expected_prev = compute_block_hash(
            expected_prev,
            blk["payload_json"],
            blk["timestamp"],
            blk["editor_role"],
        )
        recomputed_from_stored_prev = compute_block_hash(
            blk["previous_hash"],
            blk["payload_json"],
            blk["timestamp"],
            blk["editor_role"],
        )

        self_tampered = blk["block_hash"] != recomputed_from_stored_prev
        chain_broken = (
            blk["previous_hash"] != expected_prev
            or blk["block_hash"] != recomputed_from_expected_prev
        )
        is_valid = not (self_tampered or chain_broken)

        if self_tampered:
            tampered_indices.append(int(blk["block_index"]))
        if not is_valid:
            broken_indices.append(int(blk["block_index"]))

        evaluated_blocks.append(
            {
                "block_index": int(blk["block_index"]),
                "claim_id": blk["claim_id"],
                "timestamp": blk["timestamp"],
                "editor_role": blk["editor_role"],
                "action": blk["action"],
                "payload": json.loads(blk["payload_json"]),
                "previous_hash": blk["previous_hash"],
                "block_hash": blk["block_hash"],
                "expected_hash": recomputed_from_expected_prev,
                "is_valid": is_valid,
                "is_tampered_origin": self_tampered,
            }
        )
        expected_prev = recomputed_from_expected_prev

    latest_hash = evaluated_blocks[-1]["block_hash"] if evaluated_blocks else ("0" * 64)
    clean_anchor = anchored_hash.strip().lower() if anchored_hash and anchored_hash.strip() else None
    if clean_anchor is not None:
        anchor_matched = latest_hash.lower() == clean_anchor
        anchor_status = "matched" if anchor_matched else "mismatch"
    else:
        anchor_matched = True
        anchor_status = "unanchored"

    return {
        "valid": (len(broken_indices) == 0) and anchor_matched,
        "chain_valid": len(broken_indices) == 0,
        "anchor_status": anchor_status,
        "anchored_hash": clean_anchor,
        "total_blocks": len(evaluated_blocks),
        "broken_block_indices": broken_indices,
        "tampered_block_indices": tampered_indices,
        "latest_block_hash": latest_hash,
        "blocks": evaluated_blocks,
    }


def simulate_tamper(
    block_index: int | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Modify one historical payload directly in SQLite without re-signing."""
    with get_connection(db_path) as conn:
        if block_index is None:
            row = conn.execute(
                "SELECT block_index, payload_json FROM audit_ledger WHERE block_index >= 2 ORDER BY block_index ASC LIMIT 1"
            ).fetchone()
            target_idx = int(row["block_index"]) if row else 0
        else:
            target_idx = block_index

        row = conn.execute(
            "SELECT payload_json FROM audit_ledger WHERE block_index = ?",
            (target_idx,),
        ).fetchone()
        if row is None:
            raise ValueError(f"Block index {target_idx} not found")

        payload = json.loads(row["payload_json"])
        if "area_hectares" in payload:
            payload["area_hectares"] = round(float(payload["area_hectares"]) + 25.0, 2)
        else:
            payload["tampered_note"] = "unauthorized_silent_edit"

        conn.execute(
            "UPDATE audit_ledger SET payload_json = ? WHERE block_index = ?",
            (canonicalize_payload(payload), target_idx),
        )
        conn.commit()

    result = verify_ledger(db_path=db_path)
    result["simulated_tamper_block"] = target_idx
    return result


def reset_ledger(db_path: Path | None = None) -> dict[str, Any]:
    """Restore the clean, valid SHA-256 hash chain from current claims."""
    with get_connection(db_path) as conn:
        claims = [dict(r) for r in conn.execute("SELECT * FROM claims ORDER BY id ASC").fetchall()]
        rows = build_clean_ledger_rows(claims)
        conn.execute("DELETE FROM audit_ledger")
        conn.executemany(
            """
            INSERT INTO audit_ledger (
                block_index, claim_id, timestamp, editor_role, action,
                payload_json, previous_hash, block_hash
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()
    return verify_ledger(db_path=db_path)


def append_ledger_block(
    claim_id: str,
    editor_role: str,
    action: str,
    payload: dict[str, Any],
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Append a new cryptographically chained SHA-256 block to audit_ledger."""
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    payload_str = canonicalize_payload(payload)

    with get_connection(db_path) as conn:
        tail = conn.execute(
            "SELECT block_index, block_hash FROM audit_ledger ORDER BY block_index DESC LIMIT 1"
        ).fetchone()
        if tail is None:
            next_idx = 0
            prev_hash = "0" * 64
        else:
            next_idx = int(tail["block_index"]) + 1
            prev_hash = str(tail["block_hash"])

        b_hash = compute_block_hash(prev_hash, payload_str, ts, editor_role)
        conn.execute(
            """
            INSERT INTO audit_ledger (
                block_index, claim_id, timestamp, editor_role, action,
                payload_json, previous_hash, block_hash
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (next_idx, claim_id, ts, editor_role, action, payload_str, prev_hash, b_hash),
        )
        conn.commit()

    return {
        "block_index": next_idx,
        "claim_id": claim_id,
        "timestamp": ts,
        "editor_role": editor_role,
        "action": action,
        "previous_hash": prev_hash,
        "block_hash": b_hash,
        "payload": json.loads(payload_str),
    }
