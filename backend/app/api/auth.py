from fastapi import APIRouter, Depends

from app.core.security import Actor, Role, get_current_actor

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
    Role.OPS_MANAGER: ["claims:read", "claims:create", "metrics:read", "audit:read", "policies:read"],
    Role.INTEGRATION_ADMIN: ["soap:read", "soap:retry", "metrics:read"],
    Role.AUDITOR: ["claims:read", "audit:read", "policies:read", "metrics:read"],
}


@router.get("/me")
def get_me(actor: Actor = Depends(get_current_actor)) -> dict:
    return {
        "user_id": actor.user_id,
        "username": actor.username,
        "role": actor.role.value,
        "tenant_id": actor.tenant_id,
        "permissions": ROLE_PERMISSIONS.get(actor.role, []),
    }
