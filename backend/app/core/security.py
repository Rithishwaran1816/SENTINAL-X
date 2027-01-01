"""Password hashing (Argon2id), JWT issuance/verification, and RBAC roles."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID

import jwt
from pwdlib import PasswordHash

from backend.app.core.config import Settings
from backend.app.core.errors import AuthenticationError

_password_hasher = PasswordHash.recommended()


class Role(StrEnum):
    """Application RBAC roles (least privilege, deny by default)."""

    ANALYST = "analyst"
    INVESTIGATOR = "investigator"
    FORENSICS_ENGINEER = "forensics_engineer"
    AUDITOR = "auditor"
    ADMIN = "admin"


# Explicit permission mapping (no wildcard/implicit escalation)
ROLE_PERMISSIONS: dict[Role, frozenset[str]] = {
    Role.ANALYST: frozenset({"evidence:read", "case:read"}),
    Role.INVESTIGATOR: frozenset(
        {
            "evidence:read",
            "evidence:upload",
            "retention:read",
            "case:create",
            "case:read",
            "case:update",
            "case:assign",
            "case:associate_evidence",
            "custody:read",
        }
    ),
    Role.FORENSICS_ENGINEER: frozenset(
        {
            "evidence:read",
            "evidence:upload",
            "retention:read",
            "integrity:read",
            "case:read",
            "case:associate_evidence",
            "custody:read",
        }
    ),
    Role.AUDITOR: frozenset(
        {
            "evidence:read",
            "retention:read",
            "integrity:read",
            "audit:read",
            "case:read",
            "custody:read",
        }
    ),
    Role.ADMIN: frozenset(
        {
            "evidence:read",
            "evidence:upload",
            "retention:read",
            "integrity:read",
            "audit:read",
            "case:create",
            "case:read",
            "case:update",
            "case:assign",
            "case:associate_evidence",
            "custody:read",
        }
    ),
}


def has_permission(role: str | Role, permission: str) -> bool:
    try:
        r = role if isinstance(role, Role) else Role(role)
    except ValueError:
        return False
    return permission in ROLE_PERMISSIONS.get(r, frozenset())


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(plain_password, password_hash)
    except ValueError:
        return False


def create_access_token(
    *,
    user_id: UUID,
    username: str,
    role: Role,
    settings: Settings,
    expires_delta: timedelta | None = None,
) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    ttl = (
        expires_delta
        if expires_delta is not None
        else timedelta(seconds=settings.session_ttl_seconds)
    )
    exp = now + ttl
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "username": username,
        "role": role.value,
        "iss": settings.auth_issuer,
        "aud": settings.auth_audience,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(
        payload,
        settings.auth_secret.get_secret_value(),
        algorithm=settings.auth_algorithm,
    )
    return token, exp


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    if not token:
        raise AuthenticationError("Missing access token.")
    try:
        payload = jwt.decode(
            token,
            settings.auth_secret.get_secret_value(),
            algorithms=[settings.auth_algorithm],
            issuer=settings.auth_issuer,
            audience=settings.auth_audience,
            options={
                "require": ["sub", "username", "role", "iss", "aud", "exp", "iat"]
            },
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Access token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid access token.") from exc

    return payload
