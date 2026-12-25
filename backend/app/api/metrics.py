from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import Actor, Role, get_current_actor, require_roles
from app.db.session import get_db
from app.models.claims import AdjudicationRun, AuditEvent, Claim, FraudSignal, SoapDelivery
from app.services.audit import record_audit_event, verify_audit_chain
from app.services.classification.v2_classifier import get_model_status
from app.services.core_adapter.soap_client import StarrSoapClient
from app.workers.celery_app import QueueUnavailableError, enqueue_soap_delivery

router = APIRouter(prefix="/api", tags=["metrics"])


class FraudReviewRequest(BaseModel):
    status: str = Field(pattern="^(reviewed|false_positive|escalated)$")
    reason: str = Field(min_length=3, max_length=1000)


@router.get("/metrics/model")
def get_classifier_model_status(actor: Actor = Depends(get_current_actor)) -> dict:
    _ = actor
    return get_model_status()


@router.get("/metrics/operations")
def get_operations_metrics(
    actor: Actor = Depends(require_roles(Role.OPS_MANAGER, Role.INTEGRATION_ADMIN, Role.AUDITOR)),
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
            "prev_hash": e.prev_hash,
            "event_hash": e.event_hash,
            "created_at": e.created_at.isoformat(),
        }
        for e in events
    ]


@router.get("/audit/verify")
def verify_audit(
    actor: Actor = Depends(
        require_roles(Role.AUDITOR, Role.OPS_MANAGER, Role.SENIOR_REVIEWER)
    ),
    db: Session = Depends(get_db),
) -> dict:
    valid, error = verify_audit_chain(db, actor.tenant_id)
    return {"valid": valid, "error": error, "tenant_id": actor.tenant_id}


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
    claim = db.query(Claim).filter(Claim.id == claim_id, Claim.tenant_id == actor.tenant_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
    prior_status = sig.status
    prior_claim_status = claim.status
    prior_risk_level = claim.risk_level
    sig.status = body.status
    sig.review_reason = body.reason.strip()
    sig.reviewed_by = actor.user_id
    sig.reviewed_at = datetime.now(UTC)

    all_signals = db.query(FraudSignal).filter(FraudSignal.claim_id == claim.id).all()
    active_signals = [s for s in all_signals if s.status in {"open", "escalated"}]
    if active_signals:
        claim.risk_level = (
            "high"
            if any(s.severity == "high" or s.status == "escalated" for s in active_signals)
            else "medium"
        )
    else:
        claim.risk_level = "low"
    if claim.status != "decided":
        latest_adj = (
            db.query(AdjudicationRun)
            .filter(AdjudicationRun.claim_id == claim.id)
            .order_by(AdjudicationRun.created_at.desc())
            .first()
        )
        claim.status = (
            "needs_review"
            if active_signals
            or claim.proposed_decision == "query"
            or (latest_adj is not None and latest_adj.decision == "query")
            else "ready"
        )

    record_audit_event(
        db,
        event_type="fraud_signal_reviewed",
        actor_id=actor.user_id,
        actor_role=actor.role.value,
        claim_id=claim_id,
        tenant_id=actor.tenant_id,
        payload={
            "signal_id": signal_id,
            "prior_status": prior_status,
            "status": body.status,
            "reason": body.reason.strip(),
            "prior_claim_status": prior_claim_status,
            "claim_status": claim.status,
            "prior_risk_level": prior_risk_level,
            "risk_level": claim.risk_level,
            "open_signal_count": len(active_signals),
            "review_version": "fraud-review-2026.1",
        },
    )
    db.commit()
    return {
        "id": sig.id,
        "status": sig.status,
        "review_reason": sig.review_reason,
        "reviewer": sig.reviewed_by,
        "reviewed_at": sig.reviewed_at.isoformat() if sig.reviewed_at else None,
        "claim_status": claim.status,
        "risk_level": claim.risk_level,
    }


@router.get("/integrations/soap/health")
async def soap_health(
    actor: Actor = Depends(require_roles(Role.INTEGRATION_ADMIN, Role.OPS_MANAGER, Role.AUDITOR)),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    last_delivery = (
        db.query(SoapDelivery)
        .join(Claim, SoapDelivery.claim_id == Claim.id)
        .filter(Claim.tenant_id == actor.tenant_id)
        .order_by(SoapDelivery.updated_at.desc())
        .first()
    )
    last_status = last_delivery.status if last_delivery else None
    if not settings.soap_wsdl_url or not settings.soap_username or not settings.soap_password:
        return {
            "status": "Unconfigured",
            "endpoint": settings.soap_wsdl_url or "",
            "last_delivery_status": last_status,
        }
    try:
        client = StarrSoapClient()
        await client._ensure_session(force_refresh=False)
        return {
            "status": "Connected",
            "endpoint": client.endpoint_url,
            "last_delivery_status": last_status,
        }
    except Exception as exc:
        code = getattr(exc, "code", type(exc).__name__)
        return {
            "status": "Disconnected",
            "endpoint": settings.soap_wsdl_url,
            "error": f"SOAP session check failed ({code})",
            "last_delivery_status": last_status,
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
            "last_attempt_at": d.last_attempt_at.isoformat() if d.last_attempt_at else None,
            "next_retry_at": d.next_retry_at.isoformat() if d.next_retry_at else None,
            "reconciled_at": d.reconciled_at.isoformat() if d.reconciled_at else None,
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
    if delivery.status in {"pending", "retry_scheduled"}:
        return {"id": delivery.id, "status": delivery.status, "reference_number": delivery.reference_number}
    if delivery.status in {"RECORDED", "SUBMITTED", "ACCEPTED", "APPROVED", "PARTIAL", "REJECTED", "QUERY", "PROCESSED"} and delivery.reference_number:
        raise HTTPException(status_code=409, detail="SOAP delivery already has a terminal reference; replay blocked")

    delivery.status = "pending"
    delivery.next_retry_at = datetime.now(UTC)
    delivery.last_error = None
    claim.soap_status = "pending"
    record_audit_event(
        db,
        event_type="soap_delivery_retry_requested",
        actor_id=actor.user_id,
        actor_role=actor.role.value,
        claim_id=claim.id,
        tenant_id=actor.tenant_id,
        payload={"delivery_id": delivery.id, "request_id": delivery.request_id},
    )
    db.commit()
    try:
        enqueue_soap_delivery(delivery.id)
    except QueueUnavailableError as exc:
        delivery = db.query(SoapDelivery).filter(SoapDelivery.id == delivery_id).first()
        if delivery is not None:
            delivery.status = "failed"
            delivery.last_error = "SOAP delivery queue unavailable"
            delivery.next_retry_at = None
        claim.soap_status = "failed"
        db.commit()
        raise HTTPException(status_code=503, detail="SOAP delivery queue unavailable; retry not queued") from exc
    return {"id": delivery.id, "status": delivery.status, "reference_number": delivery.reference_number}
