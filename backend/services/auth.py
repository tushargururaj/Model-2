"""Local & production JWT authentication, RBAC guards, registration, and password recovery."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.database import get_connection

_DEFAULT_DEV_JWT_SECRET = "tideproof-offline-demo-signing-key-2026"
JWT_EXPIRY_SECONDS = int(os.getenv("TIDEPROOF_JWT_EXPIRY_SECONDS", str(60 * 60 * 12)))
PBKDF2_ITERATIONS = 120_000
VALID_ROLES = ("community_lead", "field_auditor", "carbon_buyer", "admin")

_bearer_scheme = HTTPBearer(auto_error=False)


def is_production_env() -> bool:
    """Return True when running with TIDEPROOF_ENV=production."""
    return os.getenv("TIDEPROOF_ENV", "development").strip().lower() == "production"


def get_jwt_secret() -> str:
    """Return JWT signing secret from environment, enforcing strong secret in production."""
    secret = os.getenv("TIDEPROOF_JWT_SECRET", "").strip()
    if is_production_env():
        if not secret or secret == _DEFAULT_DEV_JWT_SECRET or len(secret) < 32:
            raise RuntimeError(
                "TIDEPROOF_JWT_SECRET must be set to a strong secret (>= 32 chars) in production."
            )
        return secret
    return secret or _DEFAULT_DEV_JWT_SECRET


def hash_password(password: str) -> str:
    """Hash a password using salted PBKDF2-HMAC-SHA256."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        scheme, iter_str, salt, hex_digest = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        )
        return hmac.compare_digest(dk.hex(), hex_digest)
    except (ValueError, TypeError):
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def _serialize_user_row(user: dict[str, Any]) -> dict[str, Any]:
    raw_orgs = user.get("authorized_organizations") or user.get("organization") or ""
    auth_orgs = [o.strip() for o in str(raw_orgs).split(",") if o.strip()]
    if user.get("organization") and user["organization"] not in auth_orgs:
        auth_orgs.insert(0, user["organization"])
    return {
        "id": int(user["id"]),
        "username": user["username"],
        "email": user.get("email"),
        "display_name": user["display_name"],
        "organization": user["organization"],
        "authorized_organizations": auth_orgs,
        "role": user["role"],
        "is_active": bool(user.get("is_active", 1)),
        "created_at": user.get("created_at"),
    }


def create_access_token(user: dict[str, Any]) -> str:
    """Issue a standard HS256 JWT token containing user identity and role."""
    now = int(time.time())
    secret = get_jwt_secret()
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user["username"],
        "user_id": user["id"],
        "username": user["username"],
        "display_name": user["display_name"],
        "organization": user["organization"],
        "role": user["role"],
        "iat": now,
        "exp": now + JWT_EXPIRY_SECONDS,
    }
    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify HS256 JWT signature and expiration, returning payload claims."""
    try:
        secret = get_jwt_secret()
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Malformed JWT")
        h_b64, p_b64, s_b64 = parts
        signing_input = f"{h_b64}.{p_b64}".encode("ascii")
        expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        actual_sig = _b64url_decode(s_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            raise ValueError("Invalid JWT signature")
        payload = json.loads(_b64url_decode(p_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expired")
        return payload
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def authenticate_user(
    username_or_email: str,
    password: str,
    portal: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Validate username or email & password against SQLite users table and portal rules."""
    ident = username_or_email.strip()
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM users
            WHERE LOWER(username) = LOWER(?) OR LOWER(COALESCE(email, '')) = LOWER(?)
            LIMIT 1
            """,
            (ident, ident),
        ).fetchone()
    if row is None:
        return None
    user = dict(row)
    if not verify_password(password, user["password_hash"]):
        return None
    if (
        is_production_env()
        and os.getenv("TIDEPROOF_ALLOW_DEMO_PASSWORDS", "false").strip().lower() != "true"
        and password in ("tideproof123", "tideproof-admin-2026")
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Shared demo passwords are disabled in production. Rotate your password via an administrator or password recovery.",
        )
    if not int(user.get("is_active", 1)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Contact an administrator.",
        )

    role = user["role"]
    if portal == "community" and role != "community_lead":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Verifier, Buyer, and Administrator accounts must sign in via the Verifier / Administrator Portal.",
        )
    if portal == "verifier_admin" and role == "community_lead":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Community accounts must sign in via the Community / User Portal.",
        )

    return _serialize_user_row(user)


def register_community_user(
    username: str,
    email: str,
    password: str,
    display_name: str,
    organization: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Register a new community user; always enforces community_lead role."""
    clean_username = username.strip()
    clean_email = email.strip().lower()
    clean_display = display_name.strip()
    clean_org = organization.strip()
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    with get_connection(db_path) as conn:
        cfg = conn.execute(
            "SELECT value FROM app_config WHERE key = 'allow_community_registration'"
        ).fetchone()
        if cfg and str(cfg["value"]).lower() != "true":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Community self-registration is currently disabled by administrator policy.",
            )

        dup = conn.execute(
            """
            SELECT username, email FROM users
            WHERE LOWER(username) = LOWER(?) OR LOWER(COALESCE(email, '')) = LOWER(?)
            LIMIT 1
            """,
            (clean_username, clean_email),
        ).fetchone()
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Username or email is already registered.",
            )

        pw_hash = hash_password(password)
        cur = conn.execute(
            """
            INSERT INTO users (
                username, email, display_name, organization,
                authorized_organizations, role, password_hash, is_active, created_at
            )
            VALUES (?, ?, ?, ?, ?, 'community_lead', ?, 1, ?)
            """,
            (
                clean_username,
                clean_email,
                clean_display,
                clean_org,
                clean_org,
                pw_hash,
                now_iso,
            ),
        )
        conn.commit()
        created = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _serialize_user_row(dict(created))


def create_password_reset_token(
    identifier: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Create a 30-minute single-use password reset token for an active user."""
    ident = identifier.strip()
    now = datetime.now(timezone.utc)
    now_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    expires_iso = (now + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")

    with get_connection(db_path) as conn:
        user_row = conn.execute(
            """
            SELECT id, username, email, is_active FROM users
            WHERE LOWER(username) = LOWER(?) OR LOWER(COALESCE(email, '')) = LOWER(?)
            LIMIT 1
            """,
            (ident, ident),
        ).fetchone()
        if user_row is None or not int(user_row["is_active"]):
            # Do not reveal account existence in response
            return {
                "status": "ok",
                "message": "If an active account matches that username or email, a password recovery token has been issued.",
                "expires_in_minutes": 30,
            }

        raw_token = secrets.token_urlsafe(24)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        conn.execute(
            """
            INSERT INTO password_reset_tokens (user_id, token_hash, expires_at, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (user_row["id"], token_hash, expires_iso, now_iso),
        )
        conn.commit()

    resp: dict[str, Any] = {
        "status": "ok",
        "message": "If an active account matches that username or email, a password recovery token has been issued.",
        "expires_in_minutes": 30,
    }
    # In local/offline demo mode without an SMTP server, return recovery token for verification
    if not is_production_env():
        resp["local_recovery_token"] = raw_token
    return resp


def reset_password_with_token(
    token: str,
    new_password: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Validate reset token and update password hash."""
    token_hash = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT prt.id AS reset_id, prt.user_id, prt.expires_at, prt.used_at, u.is_active
            FROM password_reset_tokens prt
            JOIN users u ON u.id = prt.user_id
            WHERE prt.token_hash = ?
            LIMIT 1
            """,
            (token_hash,),
        ).fetchone()
        if row is None or row["used_at"] is not None or str(row["expires_at"]) < now_iso:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired password recovery token.",
            )
        if not int(row["is_active"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account is deactivated.",
            )

        new_hash = hash_password(new_password)
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, row["user_id"]))
        conn.execute("UPDATE password_reset_tokens SET used_at = ? WHERE id = ?", (now_iso, row["reset_id"]))
        conn.commit()

    return {
        "status": "ok",
        "message": "Password updated successfully. You may now sign in with your new password.",
    }


def change_user_password(
    user_id: int,
    current_password: str,
    new_password: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Allow an authenticated user to rotate their own password."""
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None or not verify_password(current_password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Current password is incorrect.")
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(new_password), user_id),
        )
        conn.commit()
    return {"status": "ok", "message": "Password changed successfully."}


def _load_user_by_id(user_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        return None
    return _serialize_user_row(dict(row))


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict[str, Any]:
    """FastAPI dependency returning the authenticated active user from Bearer JWT."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(credentials.credentials)
    user = _load_user_by_id(int(payload["user_id"]))
    if user is None or not user["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or deactivated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict[str, Any] | None:
    """FastAPI dependency returning authenticated user if Bearer token is present, else None (or 401 in production)."""
    if credentials is None:
        if is_production_env():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return None
    if credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization scheme",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(credentials.credentials)
    user = _load_user_by_id(int(payload["user_id"]))
    if user is None or not user["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or deactivated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_roles(allowed_roles: list[str]) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """FastAPI dependency factory enforcing RBAC role membership."""

    def _guard(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user["role"] not in allowed_roles:
            allowed_str = ", ".join(allowed_roles)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user['role']}' is not authorized for this action (requires: {allowed_str}).",
            )
        return user

    return _guard


def claim_belongs_to_user(claim: dict[str, Any], user: dict[str, Any]) -> bool:
    """Check whether a claim is owned by or belongs to the user's authorized organization."""
    if user["role"] in ("field_auditor", "admin", "carbon_buyer"):
        return True
    if claim.get("submitted_by_username") and claim["submitted_by_username"] == user["username"]:
        return True
    allowed_orgs = {
        org.strip().lower()
        for org in user.get("authorized_organizations", [])
        if org and org.strip()
    }
    if user.get("organization"):
        allowed_orgs.add(str(user["organization"]).strip().lower())
    proponent = str(claim.get("proponent") or claim.get("organization_name") or "").strip().lower()
    community = str(claim.get("community_name") or "").strip().lower()
    return proponent in allowed_orgs or community in allowed_orgs
