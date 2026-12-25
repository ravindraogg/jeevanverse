from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    Actor,
    Role,
    create_session_token,
    get_current_actor,
    verify_password,
)
from app.db.session import get_db
from app.models.claims import User

router = APIRouter(prefix="/api/auth", tags=["auth"])

ROLE_PERMISSIONS: dict[Role, list[str]] = {
    Role.OFFICER: ["claims:read", "claims:create", "claims:decide", "fraud:review", "policies:read"],
    Role.SENIOR_REVIEWER: [
        "claims:read",
        "claims:create",
        "claims:decide",
        "claims:override",
        "fraud:review",
        "audit:read",
        "policies:read",
    ],
    Role.OPS_MANAGER: [
        "claims:read",
        "claims:create",
        "metrics:read",
        "audit:read",
        "policies:read",
        "soap:read",
    ],
    Role.INTEGRATION_ADMIN: ["soap:read", "soap:retry", "metrics:read"],
    Role.AUDITOR: ["claims:read", "audit:read", "policies:read", "metrics:read", "soap:read"],
}


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


@router.post("/login")
def login(body: LoginRequest, response: Response, db: Session = Depends(get_db)) -> dict:
    user = (
        db.query(User)
        .filter(User.username == body.username.strip(), User.active.is_(True))
        .first()
    )
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        role = Role(user.role)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid role assignment") from exc
    actor = Actor(
        user_id=user.id,
        username=user.username,
        role=role,
        tenant_id=user.tenant_id,
    )
    token, ttl = create_session_token(actor)
    settings = get_settings()
    response.set_cookie(
        key="jv_session",
        value=token,
        max_age=ttl,
        httponly=True,
        secure=bool(settings.cookie_secure),
        samesite="lax",
        path="/",
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": ttl,
        "user_id": actor.user_id,
        "username": actor.username,
        "role": actor.role.value,
        "tenant_id": actor.tenant_id,
        "permissions": ROLE_PERMISSIONS.get(actor.role, []),
    }


@router.post("/logout")
def logout(response: Response) -> dict:
    response.delete_cookie("jv_session", path="/")
    return {"status": "logged_out"}


@router.get("/me")
def get_me(actor: Actor = Depends(get_current_actor)) -> dict:
    return {
        "user_id": actor.user_id,
        "username": actor.username,
        "role": actor.role.value,
        "tenant_id": actor.tenant_id,
        "permissions": ROLE_PERMISSIONS.get(actor.role, []),
    }
