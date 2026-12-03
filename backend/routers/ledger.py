"""Tamper-evident SHA-256 audit ledger endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from backend.services.auth import get_optional_user, require_roles
from backend.services.ledger import reset_ledger, simulate_tamper, verify_ledger

router = APIRouter(prefix="/api/ledger", tags=["ledger"])


class TamperRequest(BaseModel):
    block_index: int | None = None


class VerifyLedgerRequest(BaseModel):
    anchored_hash: str | None = None


def _forbid_community(user: dict[str, Any] | None) -> None:
    if user is not None and user["role"] == "community_lead":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Community accounts cannot access the global verifier audit ledger.",
        )


@router.get("")
def get_ledger(
    user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    """Return all hash-chain blocks and current integrity status."""
    _forbid_community(user)
    return verify_ledger()


@router.post("/verify")
def post_verify_ledger(
    payload: VerifyLedgerRequest | None = None,
    user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    """Recompute every SHA-256 hash sequentially from genesis block and check optional anchored hash."""
    _forbid_community(user)
    anchored = payload.anchored_hash if payload else None
    return verify_ledger(anchored_hash=anchored)


@router.post("/simulate-tamper")
def post_simulate_tamper(
    payload: TamperRequest | None = None,
    _user: dict[str, Any] = Depends(require_roles(["field_auditor", "admin"])),
) -> dict[str, Any]:
    """Modify one historical payload directly in SQLite without re-signing (Field Auditor / Admin only)."""
    try:
        idx = payload.block_index if payload else None
        return simulate_tamper(block_index=idx)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/reset")
def post_reset_ledger(
    _user: dict[str, Any] = Depends(require_roles(["field_auditor", "admin"])),
) -> dict[str, Any]:
    """Restore the clean, valid SHA-256 hash chain (Field Auditor / Admin only)."""
    return reset_ledger()
