import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from enum import StrEnum
from typing import Annotated

from fastapi import Cookie, Depends, Header, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import get_settings


class Role(StrEnum):
    OFFICER = "officer"
    SENIOR_REVIEWER = "senior_reviewer"
    OPS_MANAGER = "ops_manager"
    INTEGRATION_ADMIN = "integration_admin"
    AUDITOR = "auditor"


class Actor(BaseModel):
    user_id: str
    username: str
    role: Role
    tenant_id: str = "starr-default"


_PBKDF2_ITERATIONS = 390_000
_MIN_SECRET_LENGTH = 32


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def hash_password(password: str) -> str:
    if not password:
        raise ValueError("Password must not be empty")
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${_b64url_encode(salt)}${_b64url_encode(digest)}"


def verify_password(password: str, encoded: str | None) -> bool:
    if not password or not encoded:
        return False
    try:
        algorithm, iterations_raw, salt_raw, digest_raw = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_raw)
        salt = _b64url_decode(salt_raw)
        expected = _b64url_decode(digest_raw)
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def validate_password_strength(password: str) -> None:
    if len(password) < 12 or password.lower() == password or password.upper() == password:
        raise ValueError("Password must be at least 12 characters with mixed case")


def _signing_secret() -> bytes:
    secret = get_settings().secret_key
    if not secret or len(secret) < _MIN_SECRET_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication signing key is not configured",
        )
    return secret.encode("utf-8")


def create_session_token(actor: Actor) -> tuple[str, int]:
    settings = get_settings()
    now = int(time.time())
    ttl = max(300, int(settings.session_ttl_seconds))
    payload = {
        "sub": actor.user_id,
        "username": actor.username,
        "role": actor.role.value,
        "tenant": actor.tenant_id,
        "iat": now,
        "exp": now + ttl,
        "jti": secrets.token_urlsafe(12),
    }
    body = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signature = hmac.new(_signing_secret(), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64url_encode(signature)}", ttl


def decode_session_token(token: str) -> Actor:
    try:
        body, signature_raw = token.split(".", 1)
        expected = hmac.new(_signing_secret(), body.encode("ascii"), hashlib.sha256).digest()
        actual = _b64url_decode(signature_raw)
        if not hmac.compare_digest(expected, actual):
            raise ValueError("bad signature")
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("expired token")
        return Actor(
            user_id=str(payload["sub"]),
            username=str(payload["username"]),
            role=Role(str(payload["role"])),
            tenant_id=str(payload["tenant"]),
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def get_current_actor(
    authorization: Annotated[str | None, Header()] = None,
    jv_session: Annotated[str | None, Cookie()] = None,
) -> Actor:
    token = _extract_bearer(authorization) or jv_session
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return decode_session_token(token)


def require_roles(*roles: Role):
    allowed = set(roles)

    def _dependency(actor: Actor = Depends(get_current_actor)) -> Actor:
        if actor.role not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return actor

    return _dependency


BOOTSTRAP_USERS: list[tuple[str, str, Role, str]] = [
    ("usr-officer-1", "claims.officer", Role.OFFICER, "starr-default"),
    ("usr-senior-1", "senior.reviewer", Role.SENIOR_REVIEWER, "starr-default"),
    ("usr-ops-1", "ops.manager", Role.OPS_MANAGER, "starr-default"),
    ("usr-admin-1", "integration.admin", Role.INTEGRATION_ADMIN, "starr-default"),
    ("usr-auditor-1", "compliance.auditor", Role.AUDITOR, "starr-default"),
]


def bootstrap_users(db: Session) -> None:
    """Create demo users only when BOOTSTRAP_USER_PASSWORD is configured.

    The password is supplied through deployment configuration; no default
    password is embedded in source code.
    """
    from app.models.claims import User

    password = get_settings().bootstrap_user_password
    if not password:
        return
    validate_password_strength(password)
    created = 0
    for user_id, username, role, tenant_id in BOOTSTRAP_USERS:
        existing = db.query(User).filter(User.username == username).first()
        if existing:
            continue
        db.add(
            User(
                id=user_id,
                tenant_id=tenant_id,
                username=username,
                password_hash=hash_password(password),
                role=role.value,
                active=True,
            )
        )
        created += 1
    if created:
        db.commit()
