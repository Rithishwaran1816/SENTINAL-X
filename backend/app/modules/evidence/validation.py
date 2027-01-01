"""Filename sanitization, path-traversal prevention, and upload policy validation."""

from __future__ import annotations

import os
import re
from pathlib import PurePosixPath

from backend.app.core.config import Settings
from backend.app.core.errors import ValidationError

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(raw_filename: str | None) -> tuple[str, str]:
    """Return `(original_clean, safe_display_filename)` or reject traversal attempts."""
    if not raw_filename or not raw_filename.strip():
        raise ValidationError("Evidence filename is required.")

    raw = raw_filename.strip()
    if "\x00" in raw:
        raise ValidationError("Invalid characters in filename.")

    # Reject explicit path traversal segments before normalization
    normalized = raw.replace("\\", "/")
    parts = PurePosixPath(normalized).parts
    if ".." in parts or normalized.startswith(("/", "\\")):
        raise ValidationError(
            "Filename must not contain path traversal or absolute paths."
        )

    base = os.path.basename(normalized)
    if not base or base in (".", ".."):
        raise ValidationError("Invalid filename.")

    original_clean = base[:255]
    display = _SAFE_NAME_RE.sub("_", original_clean).strip("._") or "evidence.bin"
    return original_clean, display[:255]


def validate_mime_type(mime_type: str | None, settings: Settings) -> str:
    candidate = (
        (mime_type or "application/octet-stream").split(";", 1)[0].strip().lower()
    )
    if candidate not in {m.lower() for m in settings.evidence_allowed_mime_types}:
        raise ValidationError(f"Unsupported evidence MIME type: {candidate!r}.")
    return candidate
