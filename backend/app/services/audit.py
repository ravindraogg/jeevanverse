from sqlalchemy.orm import Session

from app.core.logging import correlation_id_ctx
from app.models.claims import AuditEvent


def record_audit_event(
    db: Session,
    *,
    event_type: str,
    actor_id: str,
    actor_role: str,
    claim_id: str | None = None,
    tenant_id: str = "starr-default",
    payload: dict | None = None,
) -> AuditEvent:
    event = AuditEvent(
        claim_id=claim_id,
        tenant_id=tenant_id,
        actor_id=actor_id,
        actor_role=actor_role,
        event_type=event_type,
        correlation_id=correlation_id_ctx.get(),
        payload_json=payload or {},
    )
    db.add(event)
    db.flush()
    return event
