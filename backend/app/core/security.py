from enum import StrEnum
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from pydantic import BaseModel


class Role(StrEnum):
    OFFICER = "officer"
    SENIOR_REVIEWER = "senior_reviewer"
    OPS_MANAGER = "ops_manager"
    INTEGRATION_ADMIN = "integration_admin"
    AUDITOR = "auditor"


class Actor(BaseModel):
    user_id: str = "officer-1"
    username: str = "demo.officer"
    role: Role = Role.OFFICER
    tenant_id: str = "starr-default"


_DEMO_USERS: dict[str, Actor] = {
    "officer": Actor(user_id="usr-officer-1", username="claims.officer", role=Role.OFFICER),
    "senior": Actor(user_id="usr-senior-1", username="senior.reviewer", role=Role.SENIOR_REVIEWER),
    "ops": Actor(user_id="usr-ops-1", username="ops.manager", role=Role.OPS_MANAGER),
    "admin": Actor(user_id="usr-admin-1", username="integration.admin", role=Role.INTEGRATION_ADMIN),
    "auditor": Actor(user_id="usr-auditor-1", username="compliance.auditor", role=Role.AUDITOR),
}


def get_current_actor(
    x_demo_role: Annotated[str | None, Header()] = None,
    x_tenant_id: Annotated[str | None, Header()] = None,
) -> Actor:
    """Resolve authenticated actor from request headers (dev/demo RBAC)."""
    if x_demo_role and x_demo_role in _DEMO_USERS:
        actor = _DEMO_USERS[x_demo_role].model_copy()
    elif x_demo_role:
        try:
            role = Role(x_demo_role)
            actor = Actor(user_id=f"usr-{role}", username=f"user.{role}", role=role)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid role credential",
            ) from exc
    else:
        actor = _DEMO_USERS["officer"].model_copy()

    if x_tenant_id:
        actor.tenant_id = x_tenant_id
    return actor


def require_roles(*allowed: Role):
    def _dep(actor: Annotated[Actor, Depends(get_current_actor)]) -> Actor:
        if actor.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{actor.role}' is not authorized for this action.",
            )
        return actor

    return _dep
