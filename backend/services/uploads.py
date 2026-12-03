"""Secure local image evidence storage with magic-byte validation and path-traversal protection."""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, status

ALLOWED_IMAGE_TYPES: dict[str, tuple[str, ...]] = {
    "image/jpeg": (".jpg", ".jpeg"),
    "image/png": (".png",),
    "image/webp": (".webp",),
}


def get_upload_dir() -> Path:
    """Return upload root directory from TIDEPROOF_UPLOAD_DIR or default backend/uploads."""
    default_dir = Path(__file__).resolve().parent.parent / "uploads"
    target = Path(os.getenv("TIDEPROOF_UPLOAD_DIR", str(default_dir))).resolve()
    target.mkdir(parents=True, exist_ok=True)
    return target


def sanitize_filename(filename: str | None) -> str:
    """Strip directory components and unsafe characters from an uploaded filename."""
    base = Path(filename or "evidence.jpg").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._")
    return cleaned[:120] or "evidence_photo.jpg"


def detect_verified_image_type(data: bytes) -> tuple[str, str]:
    """Verify image binary signature via magic bytes and return (content_type, canonical_ext)."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", ".png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Unsupported or corrupted image file. Only valid JPEG, PNG, and WebP images are permitted.",
    )


def save_validated_image(
    claim_code: str,
    raw_bytes: bytes,
    original_filename: str | None,
    declared_content_type: str | None,
    max_bytes: int,
) -> dict[str, object]:
    """Validate size, MIME/magic signature, and store image under an unguessable UUID filename."""
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image file is empty.")
    if len(raw_bytes) > max_bytes:
        max_mb = round(max_bytes / (1024 * 1024), 1)
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {max_mb} MB.",
        )

    verified_mime, ext = detect_verified_image_type(raw_bytes)
    if declared_content_type and declared_content_type.lower() not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported content type '{declared_content_type}'. Allowed: JPEG, PNG, WebP.",
        )

    safe_orig = sanitize_filename(original_filename)
    stored_name = f"{claim_code}_{uuid.uuid4().hex}{ext}"
    upload_dir = get_upload_dir()
    dest = (upload_dir / stored_name).resolve()
    if dest.parent != upload_dir:
        raise HTTPException(status_code=400, detail="Invalid file storage path.")

    dest.write_bytes(raw_bytes)
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()

    return {
        "original_filename": safe_orig,
        "stored_filename": stored_name,
        "content_type": verified_mime,
        "file_size_bytes": len(raw_bytes),
        "sha256_hash": sha256_hex,
    }


def resolve_stored_upload_path(stored_filename: str) -> Path:
    """Safely resolve a stored upload file path strictly within UPLOAD_DIR."""
    upload_dir = get_upload_dir()
    safe_name = Path(stored_filename).name
    candidate = (upload_dir / safe_name).resolve()
    if candidate.parent != upload_dir or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Evidence file not found on disk.")
    return candidate
