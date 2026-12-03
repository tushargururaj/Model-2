"""Administrator-only endpoints for user/verifier management, RBAC permissions, audit records, and app config."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from backend.database import get_connection
from backend.services.auth import _serialize_user_row, hash_password, require_roles
from backend.services.ledger import append_ledger_block, verify_ledger

router = APIRouter(prefix="/api/admin", tags=["admin"])

RoleType = Literal["community_lead", "field_auditor", "carbon_buyer", "admin"]


class AdminCreateUserRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    display_name: str = Field(..., min_length=2, max_length=100)
    organization: str = Field(..., min_length=2, max_length=120)
    authorized_organizations: str | None = Field(default=None, max_length=500)
    role: RoleType


class AdminUpdateUserRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=100)
    email: str | None = Field(default=None, min_length=5, max_length=120)
    organization: str | None = Field(default=None, min_length=2, max_length=120)
    authorized_organizations: str | None = Field(default=None, max_length=500)
    role: RoleType | None = None
    is_active: bool | None = None


class AdminConfigUpdateRequest(BaseModel):
    configs: dict[str, str] = Field(..., min_length=1)


@router.get("/users")
def list_users(
    _admin: dict[str, Any] = Depends(require_roles(["admin"])),
) -> dict[str, Any]:
    """List all user and verifier accounts (admin only)."""
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
    users = [_serialize_user_row(dict(r)) for r in rows]
    return {"total": len(users), "users": users}


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: AdminCreateUserRequest,
    admin: dict[str, Any] = Depends(require_roles(["admin"])),
) -> dict[str, Any]:
    """Create a user, verifier, buyer, or administrator account (admin only)."""
    clean_username = payload.username.strip()
    clean_email = payload.email.strip().lower()
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise HTTPException(status_code=422, detail="Invalid email address")

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    auth_orgs = (payload.authorized_organizations or payload.organization).strip()

    with get_connection() as conn:
        dup = conn.execute(
            """
            SELECT id FROM users
            WHERE LOWER(username) = LOWER(?) OR LOWER(COALESCE(email, '')) = LOWER(?)
            LIMIT 1
            """,
            (clean_username, clean_email),
        ).fetchone()
        if dup is not None:
            raise HTTPException(status_code=409, detail="Username or email already exists")

        cur = conn.execute(
            """
            INSERT INTO users (
                username, email, display_name, organization,
                authorized_organizations, role, password_hash, is_active, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                clean_username,
                clean_email,
                payload.display_name.strip(),
                payload.organization.strip(),
                auth_orgs,
                payload.role,
                hash_password(payload.password),
                now_iso,
            ),
        )
        conn.commit()
        created = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()

    append_ledger_block(
        claim_id="SYSTEM-ADMIN",
        editor_role=f"{admin['display_name']} (admin)",
        action="ADMIN_USER_CREATED",
        payload={
            "target_username": clean_username,
            "assigned_role": payload.role,
            "organization": payload.organization.strip(),
            "created_by": admin["username"],
        },
    )
    return {"user": _serialize_user_row(dict(created))}


@router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    payload: AdminUpdateUserRequest,
    admin: dict[str, Any] = Depends(require_roles(["admin"])),
) -> dict[str, Any]:
    """Update a user's role, active state, or organization permissions (admin only)."""
    with get_connection() as conn:
        existing_row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if existing_row is None:
            raise HTTPException(status_code=404, detail="User not found")
        existing = dict(existing_row)

        if user_id == admin["id"]:
            if payload.is_active is False:
                raise HTTPException(status_code=400, detail="Administrators cannot deactivate their own account.")
            if payload.role is not None and payload.role != "admin":
                raise HTTPException(status_code=400, detail="Administrators cannot demote their own role.")

        updates: list[str] = []
        params: list[Any] = []
        changed_fields: dict[str, Any] = {}

        if payload.display_name is not None:
            updates.append("display_name = ?")
            params.append(payload.display_name.strip())
            changed_fields["display_name"] = payload.display_name.strip()
        if payload.email is not None:
            clean_email = payload.email.strip().lower()
            if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
                raise HTTPException(status_code=422, detail="Invalid email address")
            dup = conn.execute(
                "SELECT id FROM users WHERE LOWER(COALESCE(email, '')) = LOWER(?) AND id != ?",
                (clean_email, user_id),
            ).fetchone()
            if dup is not None:
                raise HTTPException(status_code=409, detail="Email is already in use")
            updates.append("email = ?")
            params.append(clean_email)
            changed_fields["email"] = clean_email
        if payload.organization is not None:
            updates.append("organization = ?")
            params.append(payload.organization.strip())
            changed_fields["organization"] = payload.organization.strip()
        if payload.authorized_organizations is not None:
            updates.append("authorized_organizations = ?")
            params.append(payload.authorized_organizations.strip())
            changed_fields["authorized_organizations"] = payload.authorized_organizations.strip()
        if payload.role is not None:
            updates.append("role = ?")
            params.append(payload.role)
            changed_fields["role"] = payload.role
        if payload.is_active is not None:
            updates.append("is_active = ?")
            params.append(1 if payload.is_active else 0)
            changed_fields["is_active"] = payload.is_active

        if updates:
            params.append(user_id)
            conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", params)
            conn.commit()

        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    if changed_fields:
        append_ledger_block(
            claim_id="SYSTEM-ADMIN",
            editor_role=f"{admin['display_name']} (admin)",
            action="ADMIN_USER_UPDATED",
            payload={
                "target_user_id": user_id,
                "target_username": existing["username"],
                "changes": changed_fields,
                "updated_by": admin["username"],
            },
        )

    return {"user": _serialize_user_row(dict(updated))}


@router.get("/audit-records")
def get_admin_audit_records(
    _admin: dict[str, Any] = Depends(require_roles(["admin"])),
) -> dict[str, Any]:
    """Return ledger blocks, verification decisions, evidence requests, and inspection schedules (admin only)."""
    ledger = verify_ledger()
    with get_connection() as conn:
        decisions = [
            dict(r)
            for r in conn.execute("SELECT * FROM verification_decisions ORDER BY id DESC LIMIT 100").fetchall()
        ]
        evidence_requests = [
            dict(r)
            for r in conn.execute("SELECT * FROM evidence_requests ORDER BY id DESC LIMIT 100").fetchall()
        ]
        inspections = [
            dict(r)
            for r in conn.execute("SELECT * FROM inspection_schedules ORDER BY id DESC LIMIT 100").fetchall()
        ]
    return {
        "ledger_valid": ledger["valid"],
        "total_blocks": ledger["total_blocks"],
        "recent_blocks": list(reversed(ledger["blocks"][-50:])),
        "verification_decisions": decisions,
        "evidence_requests": evidence_requests,
        "inspection_schedules": inspections,
    }


@router.get("/config")
def get_app_config(
    _admin: dict[str, Any] = Depends(require_roles(["admin"])),
) -> dict[str, Any]:
    """Return application configuration keys (admin only)."""
    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM app_config ORDER BY key ASC").fetchall()]
    return {"configs": rows}


@router.put("/config")
def update_app_config(
    payload: AdminConfigUpdateRequest,
    admin: dict[str, Any] = Depends(require_roles(["admin"])),
) -> dict[str, Any]:
    """Update application configuration values and sign audit block (admin only)."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    updated_keys: dict[str, str] = {}

    with get_connection() as conn:
        for key, value in payload.configs.items():
            clean_key = key.strip()
            clean_val = str(value).strip()
            existing = conn.execute("SELECT key FROM app_config WHERE key = ?", (clean_key,)).fetchone()
            if existing is None:
                raise HTTPException(status_code=404, detail=f"Unknown config key: '{clean_key}'")
            conn.execute(
                """
                UPDATE app_config
                SET value = ?, updated_by = ?, updated_at = ?
                WHERE key = ?
                """,
                (clean_val, admin["username"], now_iso, clean_key),
            )
            updated_keys[clean_key] = clean_val
        conn.commit()
        rows = [dict(r) for r in conn.execute("SELECT * FROM app_config ORDER BY key ASC").fetchall()]

    append_ledger_block(
        claim_id="SYSTEM-ADMIN",
        editor_role=f"{admin['display_name']} (admin)",
        action="ADMIN_CONFIG_UPDATED",
        payload={
            "updated_configs": updated_keys,
            "updated_by": admin["username"],
        },
    )
    return {"status": "ok", "configs": rows}
