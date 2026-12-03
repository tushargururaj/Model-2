"""Audit prioritization and inspection schedule endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from backend.database import get_connection
from backend.models.schemas import AuditPrioritizeRequest
from backend.services.audit import prioritize_audits
from backend.services.auth import get_optional_user, require_roles
from backend.services.evaluator import get_cached_claims

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.post("/prioritize")
def prioritize_audit_queue(
    payload: AuditPrioritizeRequest,
    user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    """Rank eligible claims under an auditor's inspection budget."""
    if user is not None and user["role"] == "community_lead":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Community accounts cannot access verifier audit prioritization.",
        )
    evaluated = get_cached_claims()
    filters_dict = payload.filters.model_dump() if payload.filters else None
    return prioritize_audits(
        evaluated_claims=evaluated,
        budget_count=payload.budget_count,
        filters=filters_dict,
    )


@router.get("/inspections")
def list_inspection_schedules(
    _user: dict[str, Any] = Depends(require_roles(["field_auditor", "admin", "carbon_buyer"])),
) -> dict[str, Any]:
    """Return all scheduled and completed field inspections."""
    with get_connection() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT s.*, c.site_name AS project_name, c.region
                FROM inspection_schedules s
                LEFT JOIN claims c ON c.claim_code = s.claim_code
                ORDER BY s.scheduled_date ASC, s.id DESC
                """
            ).fetchall()
        ]
    return {"total": len(rows), "inspections": rows}
