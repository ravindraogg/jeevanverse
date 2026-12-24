from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import Actor, Role, get_current_actor, require_roles
from app.db.session import get_db
from app.models.claims import AuditEvent, Claim, FraudSignal, SoapDelivery
from app.services.audit import record_audit_event
from app.services.classification.v2_classifier import get_model_status
from app.services.core_adapter.soap_client import StarrSoapClient

router = APIRouter(prefix="/api", tags=["metrics"])


class FraudReviewRequest(BaseModel):
    status: str = Field(pattern="^(reviewed|false_positive|escalated)$")
    reason: str = Field(min_length=3, max_length=1000)


@router.get("/metrics/model")
def get_classifier_model_status() -> dict:
    return get_model_status()


@router.get("/metrics/operations")
def get_operations_metrics(
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict:
    status_rows = (
        db.query(Claim.status, func.count(Claim.id))
        .filter(Claim.tenant_id == actor.tenant_id)
        .group_by(Claim.status)
        .all()
    )
    decision_rows = (
        db.query(Claim.proposed_decision, func.count(Claim.id))
        .filter(Claim.tenant_id == actor.tenant_id, Claim.proposed_decision.isnot(None))
        .group_by(Claim.proposed_decision)
        .all()
    )
    fraud_rows = (
        db.query(FraudSignal.signal_type, func.count(FraudSignal.id))
        .join(Claim, FraudSignal.claim_id == Claim.id)
        .filter(Claim.tenant_id == actor.tenant_id)
        .group_by(FraudSignal.signal_type)
        .all()
    )
    return {
        "total_claims": sum(c for _, c in status_rows),
        "by_status": {s: c for s, c in status_rows},
        "by_decision": {d: c for d, c in decision_rows},
        "by_fraud_signal": {f: c for f, c in fraud_rows},
    }


@router.get("/audit")
def list_global_audit(
    event_type: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    actor: Actor = Depends(
        require_roles(Role.AUDITOR, Role.OPS_MANAGER, Role.SENIOR_REVIEWER)
    ),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = db.query(AuditEvent).filter(AuditEvent.tenant_id == actor.tenant_id)
    if event_type:
        q = q.filter(AuditEvent.event_type == event_type)
    events = q.order_by(AuditEvent.created_at.desc()).limit(limit).all()
    return [
        {
            "id": e.id,
            "claim_id": e.claim_id,
            "event_type": e.event_type,
            "actor_id": e.actor_id,
            "actor_role": e.actor_role,
            "correlation_id": e.correlation_id,
            "payload": e.payload_json,
            "created_at": e.created_at.isoformat(),
        }
        for e in events
    ]


@router.post("/claims/{claim_id}/fraud/{signal_id}/review")
def review_fraud_signal(
    claim_id: str,
    signal_id: str,
    body: FraudReviewRequest,
    actor: Actor = Depends(require_roles(Role.OFFICER, Role.SENIOR_REVIEWER)),
    db: Session = Depends(get_db),
) -> dict:
    sig = (
        db.query(FraudSignal)
        .join(Claim, FraudSignal.claim_id == Claim.id)
        .filter(
            FraudSignal.id == signal_id,
            FraudSignal.claim_id == claim_id,
            Claim.tenant_id == actor.tenant_id,
        )
        .first()
    )
    if not sig:
        raise HTTPException(status_code=404, detail="Fraud signal not found")
    sig.status = body.status
    sig.review_reason = body.reason
    sig.reviewed_by = actor.user_id
    record_audit_event(
        db,
        event_type="fraud_signal_reviewed",
        actor_id=actor.user_id,
        actor_role=actor.role,
        claim_id=claim_id,
        tenant_id=actor.tenant_id,
        payload={"signal_id": signal_id, "status": body.status, "reason": body.reason},
    )
    db.commit()
    return {"id": sig.id, "status": sig.status, "review_reason": sig.review_reason}


@router.get("/integrations/soap/health")
async def soap_health(db: Session = Depends(get_db)) -> dict:
    client = StarrSoapClient()
    last_delivery = db.query(SoapDelivery).order_by(SoapDelivery.updated_at.desc()).first()
    try:
        await client._ensure_session(force_refresh=True)
        return {
            "status": "Connected",
            "endpoint": client.endpoint_url,
            "last_delivery_status": last_delivery.status if last_delivery else None,
        }
    except Exception as exc:
        return {
            "status": "Disconnected",
            "endpoint": client.endpoint_url,
            "error": str(exc),
            "last_delivery_status": last_delivery.status if last_delivery else None,
        }


@router.get("/integrations/soap/deliveries")
def list_soap_deliveries(
    actor: Actor = Depends(require_roles(Role.INTEGRATION_ADMIN, Role.OPS_MANAGER, Role.AUDITOR)),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = (
        db.query(SoapDelivery)
        .join(Claim, SoapDelivery.claim_id == Claim.id)
        .filter(Claim.tenant_id == actor.tenant_id)
        .order_by(SoapDelivery.updated_at.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": d.id,
            "claim_id": d.claim_id,
            "request_id": d.request_id,
            "decision": d.decision,
            "payable_amount": float(d.payable_amount),
            "status": d.status,
            "reference_number": d.reference_number,
            "attempts": d.attempts,
            "last_error": d.last_error,
            "updated_at": d.updated_at.isoformat(),
        }
        for d in rows
    ]


@router.post("/integrations/soap/deliveries/{delivery_id}/retry")
async def retry_soap_delivery(
    delivery_id: str,
    actor: Actor = Depends(require_roles(Role.INTEGRATION_ADMIN)),
    db: Session = Depends(get_db),
) -> dict:
    delivery = (
        db.query(SoapDelivery)
        .join(Claim, SoapDelivery.claim_id == Claim.id)
        .filter(SoapDelivery.id == delivery_id, Claim.tenant_id == actor.tenant_id)
        .first()
    )
    if not delivery:
        raise HTTPException(status_code=404, detail="SOAP delivery record not found")

    claim = db.query(Claim).filter(Claim.id == delivery.claim_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")

    delivery.attempts += 1
    try:
        res = await StarrSoapClient().submit_claim_decision(
            claim_id=claim.claim_number,
            decision=delivery.decision,
            payable_amount=delivery.payable_amount,
            remarks=f"Admin retry by {actor.username}",
            request_id=delivery.request_id,
        )
        delivery.status = res.status
        delivery.reference_number = res.reference_number
        delivery.last_error = None
        claim.soap_status = res.status
        claim.soap_reference = res.reference_number
    except Exception as exc:
        delivery.status = "failed"
        delivery.last_error = str(exc)
        claim.soap_status = "failed"

    record_audit_event(
        db,
        event_type="soap_delivery_retry",
        actor_id=actor.user_id,
        actor_role=actor.role,
        claim_id=claim.id,
        tenant_id=actor.tenant_id,
        payload={"delivery_id": delivery.id, "status": delivery.status},
    )
    db.commit()
    return {"id": delivery.id, "status": delivery.status, "reference_number": delivery.reference_number}
