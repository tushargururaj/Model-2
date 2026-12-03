"""Synthetic validation stress-test endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from backend.services.auth import get_optional_user
from backend.services.validation import get_cached_validation_summary, run_validation_suite

router = APIRouter(prefix="/api/validation", tags=["validation"])


def _forbid_community(user: dict[str, Any] | None) -> None:
    if user is not None and user["role"] == "community_lead":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Validation suite is restricted to verifiers, buyers, and administrators.",
        )


@router.get("/summary")
def get_validation_summary(
    user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    """Return cached synthetic stress-test metrics and confusion matrix."""
    _forbid_community(user)
    return get_cached_validation_summary()


@router.post("/run")
def post_run_validation(
    user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    """Re-run TideProof's Python detectors against the synthetic ground-truth suite."""
    _forbid_community(user)
    return run_validation_suite()
