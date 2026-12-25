from datetime import UTC, datetime, timedelta
import logging

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.claims import Claim, SoapDelivery
from app.services.audit import record_audit_event
from app.services.core_adapter.soap_client import SoapError, StarrSoapClient

logger = logging.getLogger(__name__)

TERMINAL_SUCCESS = {
    "RECORDED",
    "SUBMITTED",
    "ACCEPTED",
    "APPROVED",
    "PARTIAL",
    "REJECTED",
    "QUERY",
    "PROCESSED",
}


def _now() -> datetime:
    return datetime.now(UTC)


def _error_code(exc: Exception) -> str:
    code = getattr(exc, "code", None)
    return str(code) if code else type(exc).__name__


async def deliver_soap_submission(delivery_id: str) -> None:
    """Durable SOAP outbox worker with reconciliation and bounded retries."""
    db: Session = SessionLocal()
    settings = get_settings()
    try:
        delivery = db.query(SoapDelivery).filter(SoapDelivery.id == delivery_id).first()
        if delivery is None:
            return
        if delivery.status in TERMINAL_SUCCESS and delivery.reference_number:
            return
        claim = db.query(Claim).filter(Claim.id == delivery.claim_id).first()
        if claim is None:
            return

        delivery.attempts = int(delivery.attempts or 0) + 1
        delivery.last_attempt_at = _now()
        record_audit_event(
            db,
            event_type="soap_delivery_attempt",
            actor_id="system-soap-worker",
            actor_role="system",
            claim_id=claim.id,
            tenant_id=claim.tenant_id,
            payload={
                "delivery_id": delivery.id,
                "request_id": delivery.request_id,
                "attempt": delivery.attempts,
                "decision": delivery.decision,
            },
        )
        db.commit()

        try:
            client = StarrSoapClient()
            result = await client.submit_claim_decision(
                claim_id=claim.claim_number,
                decision=delivery.decision,
                payable_amount=delivery.payable_amount,
                remarks=f"Claim decision submitted by JeevanVerse ({delivery.request_id})",
                request_id=delivery.request_id,
            )
            delivery.status = result.status
            delivery.reference_number = result.reference_number
            delivery.last_error = None
            delivery.next_retry_at = None
            delivery.reconciled_at = _now()
            claim.soap_status = result.status
            claim.soap_reference = result.reference_number
            record_audit_event(
                db,
                event_type="soap_decision_submitted",
                actor_id="system-soap-worker",
                actor_role="system",
                claim_id=claim.id,
                tenant_id=claim.tenant_id,
                payload={
                    "delivery_id": delivery.id,
                    "request_id": delivery.request_id,
                    "status": result.status,
                    "reference_number": result.reference_number,
                    "attempt": delivery.attempts,
                },
            )
            db.commit()
            return
        except Exception as exc:
            code = _error_code(exc)
            retryable = bool(getattr(exc, "retryable", True))
            # Reconcile uncertain outcomes through GetClaimStatus before replay.
            reconcile_checked = False
            try:
                status_res = await StarrSoapClient().get_claim_status(claim.claim_number)
                reconcile_checked = True
                record_audit_event(
                    db,
                    event_type="soap_delivery_reconciled",
                    actor_id="system-soap-worker",
                    actor_role="system",
                    claim_id=claim.id,
                    tenant_id=claim.tenant_id,
                    payload={
                        "delivery_id": delivery.id,
                        "request_id": delivery.request_id,
                        "status": status_res.status,
                        "reference_number": status_res.reference_number,
                    },
                )
                if status_res.reference_number:
                    delivery.status = status_res.status
                    delivery.reference_number = status_res.reference_number
                    delivery.last_error = None
                    delivery.next_retry_at = None
                    delivery.reconciled_at = _now()
                    claim.soap_status = status_res.status
                    claim.soap_reference = status_res.reference_number
                    db.commit()
                    return
            except Exception as recon_exc:
                audit_payload = {"delivery_id": delivery.id, "error_code": _error_code(recon_exc)}
            else:
                audit_payload = {
                    "delivery_id": delivery.id,
                    "status": status_res.status if "status_res" in locals() else None,
                }
            if not reconcile_checked:
                record_audit_event(
                    db,
                    event_type="soap_delivery_reconciliation_failed",
                    actor_id="system-soap-worker",
                    actor_role="system",
                    claim_id=claim.id,
                    tenant_id=claim.tenant_id,
                    payload=audit_payload,
                )

            max_attempts = max(1, int(settings.soap_max_retries))
            delivery.last_error = f"{code} during SOAP submission"
            if retryable and delivery.attempts < max_attempts:
                delay = min(300.0, (settings.processing_retry_base_seconds or 2.0) * (2 ** (delivery.attempts - 1)))
                delivery.status = "retry_scheduled"
                delivery.next_retry_at = _now() + timedelta(seconds=delay)
                claim.soap_status = "retry_scheduled"
                record_audit_event(
                    db,
                    event_type="soap_delivery_retry_scheduled",
                    actor_id="system-soap-worker",
                    actor_role="system",
                    claim_id=claim.id,
                    tenant_id=claim.tenant_id,
                    payload={
                        "delivery_id": delivery.id,
                        "request_id": delivery.request_id,
                        "attempt": delivery.attempts,
                        "delay_seconds": delay,
                        "error_code": code,
                    },
                )
                db.commit()
                from app.workers.celery_app import enqueue_soap_delivery

                try:
                    enqueue_soap_delivery(delivery.id, countdown=delay)
                except Exception as enqueue_exc:
                    delivery = db.query(SoapDelivery).filter(SoapDelivery.id == delivery_id).first()
                    if delivery is not None:
                        delivery.status = "failed"
                        delivery.next_retry_at = None
                        delivery.last_error = f"{code}; retry enqueue failed: {type(enqueue_exc).__name__}"
                    claim = db.query(Claim).filter(Claim.id == claim.id).first()
                    if claim is not None:
                        claim.soap_status = "failed"
                    db.commit()
                return

            delivery.status = "failed"
            delivery.next_retry_at = None
            claim.soap_status = "failed"
            record_audit_event(
                db,
                event_type="soap_delivery_failed",
                actor_id="system-soap-worker",
                actor_role="system",
                claim_id=claim.id,
                tenant_id=claim.tenant_id,
                payload={
                    "delivery_id": delivery.id,
                    "request_id": delivery.request_id,
                    "attempt": delivery.attempts,
                    "error_code": code,
                    "retryable": retryable,
                },
            )
            db.commit()
    except Exception:
        logger.exception("SOAP outbox delivery failed unexpectedly")
        db.rollback()
    finally:
        db.close()


def recover_soap_deliveries(db: Session | None = None) -> dict:
    from app.workers.celery_app import enqueue_soap_delivery

    own = db is None
    session = db or SessionLocal()
    counts = {"requeued": 0, "failed": 0}
    try:
        now = _now()
        rows = (
            session.query(SoapDelivery)
            .filter(SoapDelivery.status.in_(["pending", "retry_scheduled"]))
            .all()
        )
        for row in rows:
            if row.status == "retry_scheduled" and row.next_retry_at is not None:
                due = row.next_retry_at
                if due.tzinfo is None:
                    due = due.replace(tzinfo=UTC)
                if due > now:
                    continue
            try:
                enqueue_soap_delivery(row.id)
                counts["requeued"] += 1
            except Exception:
                row.status = "failed"
                row.last_error = "Queue unavailable during SOAP outbox recovery"
                session.commit()
                counts["failed"] += 1
        return counts
    finally:
        if own:
            session.close()
