"""Authentication endpoints: two-portal login, community registration, password recovery, profile."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from backend.database import get_connection
from backend.services.auth import (
    _load_user_by_id,
    authenticate_user,
    change_user_password,
    create_access_token,
    create_password_reset_token,
    get_current_user,
    register_community_user,
    reset_password_with_token,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, description="Username or email address")
    password: str = Field(..., min_length=1)
    portal: Literal["community", "verifier_admin"] | None = None


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    display_name: str = Field(..., min_length=2, max_length=100)
    organization: str = Field(..., min_length=2, max_length=120)


class ForgotPasswordRequest(BaseModel):
    identifier: str = Field(..., min_length=1, description="Username or email address")


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=8)
    new_password: str = Field(..., min_length=8, max_length=128)


class ProfileUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=100)
    email: str | None = Field(default=None, min_length=5, max_length=120)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8, max_length=128)


@router.post("/login")
def login(payload: LoginRequest) -> dict[str, Any]:
    """Authenticate against SQLite users and return a signed HS256 JWT."""
    user = authenticate_user(payload.username, payload.password, portal=payload.portal)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password",
        )
    token = create_access_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user,
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest) -> dict[str, Any]:
    """Register a new community user account (strictly limited to community_lead role)."""
    if "@" not in payload.email or "." not in payload.email.split("@")[-1]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Please provide a valid email address.",
        )
    user = register_community_user(
        username=payload.username,
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
        organization=payload.organization,
    )
    token = create_access_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user,
    }


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest) -> dict[str, Any]:
    """Initiate backend password recovery workflow."""
    return create_password_reset_token(payload.identifier)


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest) -> dict[str, Any]:
    """Complete password reset using a valid recovery token."""
    return reset_password_with_token(payload.token, payload.new_password)


@router.get("/me")
def read_current_user(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    """Return the currently authenticated user's profile."""
    return {"user": user}


@router.patch("/profile")
def update_own_profile(
    payload: ProfileUpdateRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Update the authenticated user's display name or email."""
    updates: list[str] = []
    params: list[Any] = []

    if payload.display_name is not None:
        updates.append("display_name = ?")
        params.append(payload.display_name.strip())

    if payload.email is not None:
        clean_email = payload.email.strip().lower()
        if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
            raise HTTPException(status_code=422, detail="Invalid email format")
        with get_connection() as conn:
            dup = conn.execute(
                "SELECT id FROM users WHERE LOWER(COALESCE(email, '')) = LOWER(?) AND id != ?",
                (clean_email, user["id"]),
            ).fetchone()
            if dup is not None:
                raise HTTPException(status_code=409, detail="Email is already in use")
        updates.append("email = ?")
        params.append(clean_email)

    if updates:
        params.append(user["id"])
        with get_connection() as conn:
            conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", params)
            conn.commit()

    updated = _load_user_by_id(user["id"])
    return {"user": updated}


@router.post("/change-password")
def change_password_route(
    payload: ChangePasswordRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Rotate the authenticated user's password."""
    return change_user_password(user["id"], payload.current_password, payload.new_password)
