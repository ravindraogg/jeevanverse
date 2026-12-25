from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import Actor, Role, require_roles
from app.db.session import get_db
from app.models.claims import PolicyChunk
from app.services.policies.loader import ensure_policies_loaded

router = APIRouter(prefix="/api", tags=["policies"])


@router.get("/policies")
def list_policies(
    actor: Actor = Depends(
        require_roles(Role.OFFICER, Role.SENIOR_REVIEWER, Role.OPS_MANAGER, Role.AUDITOR)
    ),
    db: Session = Depends(get_db),
) -> list[dict]:
    _ = actor
    ensure_policies_loaded(db)
    chunks = db.query(PolicyChunk).order_by(PolicyChunk.plan_code, PolicyChunk.clause_id).all()
    return [
        {
            "id": c.id,
            "plan_code": c.plan_code,
            "policy_name": c.policy_name,
            "uin": c.uin,
            "version": c.version,
            "page_number": c.page_number,
            "clause_id": c.clause_id,
            "section_heading": c.section_heading,
            "text": c.text,
        }
        for c in chunks
    ]
