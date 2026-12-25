import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.core.config import get_settings
from app.models.claims import AuditEvent, Claim, SoapDelivery
from app.services.core_adapter.soap_client import SoapError, SoapSubmissionResult
from app.workers import celery_app as celery_module
from app.workers import soap_worker
from app.workers.soap_worker import deliver_soap_submission, recover_soap_deliveries


def _make_decided_claim(db, suffix: str, **claim_overrides):
    claim = Claim(
        claim_number=f"SOAP-{suffix}",
        tenant_id="starr-default",
        policy_number="STH2400074",
        status="ready",
        proposed_decision="approve",
        payable_amount=Decimal("1000.00"),
        risk_level="low",
        soap_status="pending",
    )
    for key, value in claim_overrides.items():
        setattr(claim, key, value)
    db.add(claim)
    db.commit()
    return claim


def _make_delivery(db, claim: Claim, *, status: str = "pending", request_id: str = "REQ-SOAP-1"):
    delivery = SoapDelivery(
        claim_id=claim.id,
        request_id=request_id,
        decision="approve",
        payable_amount=Decimal("1000.00"),
        status=status,
        attempts=0,
        next_retry_at=datetime.now(UTC),
    )
    db.add(delivery)
    db.commit()
    return delivery


def test_decision_push_creates_nonblocking_outbox_and_prevents_duplicate_request_ids(
    client, login_headers, db_session, monkeypatch
):
    import app.api.claims as claims_api

    enqueued: list[str] = []
    monkeypatch.setattr(claims_api, "enqueue_soap_delivery", lambda delivery_id: enqueued.append(delivery_id))
    claim = _make_decided_claim(db_session, "PUSH-1")
    officer = login_headers("officer")
    senior = login_headers("senior_reviewer")

    resp = client.post(
        f"/api/claims/{claim.id}/decision",
        headers=officer,
        json={"decision": "approve", "payable_amount": "1000.00", "reason": "Accept and push", "push_to_soap": True},
    )
    assert resp.status_code == 200, resp.text
    db_session.expire_all()
    deliveries = db_session.query(SoapDelivery).filter(SoapDelivery.claim_id == claim.id).all()
    assert len(deliveries) == 1
    delivery = deliveries[0]
    original_request_id = delivery.request_id
    assert delivery.status == "pending"
    assert delivery.attempts == 0
    assert enqueued == [delivery.id]
    assert delivery.request_id  # non-empty stable id

    # Submitting the exact same decision again reuses existing pending delivery.
    again = client.post(
        f"/api/claims/{claim.id}/decision",
        headers=officer,
        json={"decision": "approve", "payable_amount": "1000.00", "reason": "Same decision again", "push_to_soap": True},
    )
    assert again.status_code == 200
    assert db_session.query(SoapDelivery).filter(SoapDelivery.claim_id == claim.id).count() == 1
    assert enqueued == [delivery.id]

    # Different decision/amount cannot create a second destructive request id while
    # delivery history exists.
    different = client.post(
        f"/api/claims/{claim.id}/decision",
        headers=senior,
        json={"decision": "partial", "payable_amount": "500.00", "reason": "Different SOAP decision", "push_to_soap": True},
    )
    assert different.status_code == 409

    # Terminal delivery: same submission reused without enqueue; different blocked.
    delivery.status = "RECORDED"
    delivery.reference_number = "REF-TERM-1"
    claim.soap_status = "RECORDED"
    claim.soap_reference = "REF-TERM-1"
    claim.status = "ready"
    db_session.commit()
    terminal_same = client.post(
        f"/api/claims/{claim.id}/decision",
        headers=officer,
        json={"decision": "approve", "payable_amount": "1000.00", "reason": "Duplicate terminal push", "push_to_soap": True},
    )
    assert terminal_same.status_code == 200
    assert db_session.query(SoapDelivery).filter(SoapDelivery.claim_id == claim.id).count() == 1
    assert len(enqueued) == 1
    assert original_request_id == db_session.query(SoapDelivery).filter(SoapDelivery.id == delivery.id).first().request_id
    assert terminal_same.json()["soap_reference"] == "REF-TERM-1"


def test_decision_push_queue_failure_marks_soap_failed_not_false_pending(
    client, login_headers, db_session, monkeypatch
):
    import app.api.claims as claims_api

    def fail_queue(delivery_id):
        raise celery_module.QueueUnavailableError("broker unavailable")

    monkeypatch.setattr(claims_api, "enqueue_soap_delivery", fail_queue)
    claim = _make_decided_claim(db_session, "PUSH-FAIL")
    officer = login_headers("officer")
    resp = client.post(
        f"/api/claims/{claim.id}/decision",
        headers=officer,
        json={"decision": "approve", "payable_amount": "1000.00", "reason": "Push fail", "push_to_soap": True},
    )
    assert resp.status_code == 200
    db_session.expire_all()
    delivery = db_session.query(SoapDelivery).filter(SoapDelivery.claim_id == claim.id).first()
    claim_after = db_session.query(Claim).filter(Claim.id == claim.id).first()
    assert delivery.status == "failed"
    assert "queue unavailable" in delivery.last_error.lower()
    assert claim_after.soap_status == "failed"
    audit = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.claim_id == claim.id, AuditEvent.event_type == "soap_delivery_queue_unavailable")
        .first()
    )
    assert audit is not None


def test_outbox_worker_success_is_idempotent_and_audited(db_session, monkeypatch):
    claim = _make_decided_claim(db_session, "WORK-OK")
    delivery = _make_delivery(db_session, claim, request_id="REQ-WORK-OK")
    delivery_id, claim_id = delivery.id, claim.id
    calls = []

    class FakeClient:
        async def submit_claim_decision(self, **kwargs):
            calls.append(kwargs)
            return SoapSubmissionResult(reference_number="REF-OK-1", status="RECORDED")

    monkeypatch.setattr(soap_worker, "StarrSoapClient", FakeClient)
    asyncio.run(deliver_soap_submission(delivery_id))
    db_session.expire_all()
    delivery = db_session.query(SoapDelivery).filter(SoapDelivery.id == delivery_id).first()
    claim = db_session.query(Claim).filter(Claim.id == claim_id).first()
    assert delivery.status == "RECORDED"
    assert delivery.reference_number == "REF-OK-1"
    assert delivery.attempts == 1
    assert delivery.reconciled_at is not None
    assert claim.soap_status == "RECORDED"
    assert claim.soap_reference == "REF-OK-1"
    assert len(calls) == 1
    assert calls[0]["request_id"] == "REQ-WORK-OK"
    assert calls[0]["claim_id"] == "SOAP-WORK-OK"

    # Terminal delivery with reference is skipped on duplicate worker delivery.
    asyncio.run(deliver_soap_submission(delivery_id))
    db_session.expire_all()
    delivery = db_session.query(SoapDelivery).filter(SoapDelivery.id == delivery_id).first()
    assert delivery.attempts == 1
    assert len(calls) == 1
    events = [
        e.event_type
        for e in db_session.query(AuditEvent).filter(AuditEvent.claim_id == claim_id).all()
    ]
    assert "soap_delivery_attempt" in events
    assert "soap_decision_submitted" in events


def test_outbox_worker_reconciles_uncertain_submission_before_retry(db_session, monkeypatch):
    claim = _make_decided_claim(db_session, "WORK-RECON")
    delivery = _make_delivery(db_session, claim, request_id="REQ-RECON")
    delivery_id, claim_id = delivery.id, claim.id
    calls = {"submit": 0, "status": 0}

    class FakeClient:
        async def submit_claim_decision(self, **kwargs):
            calls["submit"] += 1
            raise SoapError("TRANSPORT_ERROR", "timeout", retryable=True)

        async def get_claim_status(self, claim_id):
            calls["status"] += 1
            return SoapSubmissionResult(reference_number="REF-RECON-77", status="RECORDED")

    monkeypatch.setattr(soap_worker, "StarrSoapClient", FakeClient)
    asyncio.run(deliver_soap_submission(delivery_id))
    db_session.expire_all()
    delivery = db_session.query(SoapDelivery).filter(SoapDelivery.id == delivery_id).first()
    claim = db_session.query(Claim).filter(Claim.id == claim_id).first()
    assert calls == {"submit": 1, "status": 1}
    assert delivery.status == "RECORDED"
    assert delivery.reference_number == "REF-RECON-77"
    assert claim.soap_status == "RECORDED"
    events = [
        e.event_type
        for e in db_session.query(AuditEvent).filter(AuditEvent.claim_id == claim_id).all()
    ]
    assert "soap_delivery_reconciled" in events
    assert "soap_delivery_retry_scheduled" not in events


def test_outbox_bounded_retry_dlq_and_stable_request_id(db_session, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "soap_max_retries", 2)
    claim = _make_decided_claim(db_session, "WORK-RETRY")
    delivery = _make_delivery(db_session, claim, request_id="REQ-STABLE-RETRY")
    delivery_id, claim_id = delivery.id, claim.id
    submitted_ids: list[str] = []
    enqueued: list[tuple] = []

    class FakeClient:
        async def submit_claim_decision(self, **kwargs):
            submitted_ids.append(kwargs["request_id"])
            raise SoapError("SYSTEM_BUSY", "busy", retryable=True)

        async def get_claim_status(self, claim_id):
            raise SoapError("TRANSPORT_ERROR", "unavailable", retryable=True)

    monkeypatch.setattr(soap_worker, "StarrSoapClient", FakeClient)
    monkeypatch.setattr(
        celery_module,
        "enqueue_soap_delivery",
        lambda delivery_id, countdown=0: enqueued.append((delivery_id, countdown)),
    )
    asyncio.run(deliver_soap_submission(delivery_id))
    db_session.expire_all()
    delivery = db_session.query(SoapDelivery).filter(SoapDelivery.id == delivery_id).first()
    claim = db_session.query(Claim).filter(Claim.id == claim_id).first()
    assert delivery.status == "retry_scheduled"
    assert delivery.attempts == 1
    assert delivery.next_retry_at is not None
    assert claim.soap_status == "retry_scheduled"
    assert enqueued and enqueued[0][0] == delivery_id and enqueued[0][1] > 0

    asyncio.run(deliver_soap_submission(delivery_id))
    db_session.expire_all()
    delivery = db_session.query(SoapDelivery).filter(SoapDelivery.id == delivery_id).first()
    claim = db_session.query(Claim).filter(Claim.id == claim_id).first()
    assert delivery.status == "failed"
    assert delivery.attempts == 2
    assert claim.soap_status == "failed"
    assert submitted_ids == ["REQ-STABLE-RETRY", "REQ-STABLE-RETRY"]
    events = [
        e.event_type
        for e in db_session.query(AuditEvent).filter(AuditEvent.claim_id == claim_id).all()
    ]
    assert "soap_delivery_retry_scheduled" in events
    assert "soap_delivery_failed" in events


def test_outbox_recovery_requeues_due_only_and_marks_queue_failures(db_session, monkeypatch):
    claim1 = _make_decided_claim(db_session, "REC-PENDING")
    pending = _make_delivery(db_session, claim1, status="pending", request_id="REQ-REC-P")
    claim2 = _make_decided_claim(db_session, "REC-DUE")
    due = _make_delivery(db_session, claim2, status="retry_scheduled", request_id="REQ-REC-D")
    due.next_retry_at = datetime.now(UTC) - timedelta(minutes=1)
    claim3 = _make_decided_claim(db_session, "REC-FUTURE")
    future = _make_delivery(db_session, claim3, status="retry_scheduled", request_id="REQ-REC-F")
    future.next_retry_at = datetime.now(UTC) + timedelta(minutes=10)
    claim4 = _make_decided_claim(db_session, "REC-FAIL")
    failing = _make_delivery(db_session, claim4, status="pending", request_id="REQ-REC-X")
    db_session.commit()
    ids = {"pending": pending.id, "due": due.id, "future": future.id, "fail": failing.id}

    enqueued: list[str] = []
    monkeypatch.setattr(
        celery_module,
        "enqueue_soap_delivery",
        lambda delivery_id, countdown=0: enqueued.append(delivery_id),
    )
    counts = recover_soap_deliveries(db_session)
    assert counts["requeued"] >= 2
    assert ids["pending"] in enqueued and ids["due"] in enqueued
    assert ids["future"] not in enqueued

    def fail_queue(delivery_id, countdown=0):
        raise celery_module.QueueUnavailableError("broker down")

    monkeypatch.setattr(celery_module, "enqueue_soap_delivery", fail_queue)
    recover_soap_deliveries(db_session)
    db_session.expire_all()
    failing_after = db_session.query(SoapDelivery).filter(SoapDelivery.id == ids["fail"]).first()
    assert failing_after.status == "failed"
    assert "Queue unavailable" in failing_after.last_error


def test_soap_retry_endpoint_blocks_terminal_replay_and_reuses_request_id(
    client, login_headers, db_session, monkeypatch
):
    import app.api.metrics as metrics_api

    claim = _make_decided_claim(db_session, "RETRY-API")
    delivery = _make_delivery(db_session, claim, status="failed", request_id="REQ-RETRY-1")
    delivery_id, claim_id = delivery.id, claim.id
    enqueued: list[str] = []
    monkeypatch.setattr(metrics_api, "enqueue_soap_delivery", lambda delivery_id: enqueued.append(delivery_id))
    admin = login_headers("integration_admin")

    resp = client.post(f"/api/integrations/soap/deliveries/{delivery_id}/retry", headers=admin)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "pending"
    assert enqueued == [delivery_id]

    delivery.status = "RECORDED"
    delivery.reference_number = "REF-TERM-RETRY"
    db_session.commit()
    blocked = client.post(f"/api/integrations/soap/deliveries/{delivery_id}/retry", headers=admin)
    assert blocked.status_code == 409

    # Queue unavailable on manual replay returns 503 and failed status.
    delivery.status = "failed"
    delivery.reference_number = None
    db_session.commit()

    def fail_queue(delivery_id):
        raise celery_module.QueueUnavailableError("broker down")

    monkeypatch.setattr(metrics_api, "enqueue_soap_delivery", fail_queue)
    unavailable = client.post(f"/api/integrations/soap/deliveries/{delivery_id}/retry", headers=admin)
    assert unavailable.status_code == 503
    db_session.expire_all()
    row = db_session.query(SoapDelivery).filter(SoapDelivery.id == delivery_id).first()
    assert row.status == "failed"
    assert row.request_id == "REQ-RETRY-1"
    assert db_session.query(Claim).filter(Claim.id == claim_id).first().soap_status == "failed"
