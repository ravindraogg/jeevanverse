import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace

import fitz
import pytest

from app.models.claims import AuditEvent, Claim, Document, ProcessingJob
from app.services.ingestion.validation import InvalidDocumentError
from app.workers import celery_app as celery_module
from app.workers import processor
from app.workers.celery_app import QueueUnavailableError, recover_pending_jobs


def _pdf_bytes() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "FINAL BILL\nPatient: Test\nTOTAL 100.00")
    data = doc.tobytes()
    doc.close()
    return data


def _make_claim_and_job(db, suffix: str, **job_overrides):
    claim = Claim(
        claim_number=f"QUEUE-{suffix}",
        tenant_id="starr-default",
        policy_number="POL-Q",
        status="queued",
    )
    db.add(claim)
    db.flush()
    values = dict(
        claim_id=claim.id,
        idempotency_key=f"queue-test:{suffix}",
        status="queued",
        current_stage="queued",
        max_retries=3,
        queued_at=datetime.now(UTC),
    )
    values.update(job_overrides)
    job = ProcessingJob(**values)
    db.add(job)
    db.commit()
    return claim, job


def test_recovery_requeues_queued_stale_processing_and_due_retries(db_session, monkeypatch):
    queued_claim, queued_job = _make_claim_and_job(db_session, "REC-QUEUED")
    stale_claim, stale_job = _make_claim_and_job(
        db_session,
        "REC-STALE",
        status="processing",
        current_stage="adjudication",
        last_heartbeat_at=datetime.now(UTC) - timedelta(hours=2),
    )
    fresh_claim, fresh_job = _make_claim_and_job(
        db_session,
        "REC-FRESH",
        status="processing",
        current_stage="adjudication",
        last_heartbeat_at=datetime.now(UTC),
    )
    due_claim, due_job = _make_claim_and_job(
        db_session,
        "REC-DUE",
        status="retry_scheduled",
        next_attempt_at=datetime.now(UTC) - timedelta(seconds=5),
    )
    future_claim, future_job = _make_claim_and_job(
        db_session,
        "REC-FUTURE",
        status="retry_scheduled",
        next_attempt_at=datetime.now(UTC) + timedelta(minutes=10),
    )

    enqueued: list[tuple[str, str]] = []
    monkeypatch.setattr(
        celery_module,
        "enqueue_claim_processing",
        lambda claim_id, job_id: enqueued.append((claim_id, job_id)),
    )
    counts = recover_pending_jobs(db_session, stale_seconds=900)
    db_session.expire_all()
    assert counts["recovered"] >= 3
    assert (queued_claim.id, queued_job.id) in enqueued
    assert (stale_claim.id, stale_job.id) in enqueued
    assert (due_claim.id, due_job.id) in enqueued
    assert (fresh_claim.id, fresh_job.id) not in enqueued
    assert (future_claim.id, future_job.id) not in enqueued
    assert db_session.query(ProcessingJob).filter(ProcessingJob.id == stale_job.id).first().status == "queued"
    assert db_session.query(ProcessingJob).filter(ProcessingJob.id == fresh_job.id).first().status == "processing"
    assert db_session.query(ProcessingJob).filter(ProcessingJob.id == future_job.id).first().status == "retry_scheduled"


def test_recovery_marks_dead_letter_when_queue_unavailable(db_session, monkeypatch):
    claim, job = _make_claim_and_job(db_session, "REC-FAIL")

    def fail(claim_id, job_id):
        raise QueueUnavailableError("broker down")

    monkeypatch.setattr(celery_module, "enqueue_claim_processing", fail)
    recover_pending_jobs(db_session)
    db_session.expire_all()
    job_after = db_session.query(ProcessingJob).filter(ProcessingJob.id == job.id).first()
    claim_after = db_session.query(Claim).filter(Claim.id == claim.id).first()
    assert job_after.status == "dead_letter"
    assert job_after.current_stage == "dead_letter"
    assert job_after.dead_lettered_at is not None
    assert "Queue unavailable" in job_after.error_message
    assert claim_after.status == "failed"


def test_processor_bounded_retry_then_dead_letter_and_manual_replay(db_session, monkeypatch):
    claim, job = _make_claim_and_job(db_session, "PROC-RETRY", max_retries=1)
    db_session.add(
        Document(
            claim_id=claim.id,
            filename="bill.pdf",
            content_type="application/pdf",
            size_bytes=10,
            sha256="abc",
            storage_key="claims/test/raw/file.pdf",
        )
    )
    db_session.commit()

    class FailingStorage:
        def __init__(self):
            self.root = None

        def get_bytes(self, key):
            raise RuntimeError("temporary storage failure")

        def put_bytes(self, *args, **kwargs):
            raise RuntimeError("temporary storage failure")

    monkeypatch.setattr(processor, "StorageService", FailingStorage)
    scheduled: list[tuple[str, str, float]] = []
    monkeypatch.setattr(
        celery_module,
        "enqueue_retry",
        lambda claim_id, job_id, delay: scheduled.append((claim_id, job_id, delay)),
    )

    asyncio.run(processor.process_claim_pipeline(claim.id, job.id))
    db_session.expire_all()
    job1 = db_session.query(ProcessingJob).filter(ProcessingJob.id == job.id).first()
    assert job1.status == "retry_scheduled"
    assert job1.retry_count == 1
    assert job1.next_attempt_at is not None
    assert scheduled and scheduled[0][1] == job.id and scheduled[0][2] > 0
    assert db_session.query(Claim).filter(Claim.id == claim.id).first().status == "queued"

    asyncio.run(processor.process_claim_pipeline(claim.id, job.id))
    db_session.expire_all()
    job2 = db_session.query(ProcessingJob).filter(ProcessingJob.id == job.id).first()
    assert job2.status == "dead_letter"
    assert job2.retry_count == 2
    assert job2.dead_lettered_at is not None
    assert db_session.query(Claim).filter(Claim.id == claim.id).first().status == "failed"
    event_types = [
        e.event_type
        for e in db_session.query(AuditEvent).filter(AuditEvent.claim_id == claim.id).all()
    ]
    assert "claim_processing_retry_scheduled" in event_types
    assert "claim_processing_dead_letter" in event_types


def test_processor_non_retryable_invalid_document_goes_straight_to_dead_letter(db_session, monkeypatch):
    claim, job = _make_claim_and_job(db_session, "PROC-INVALID")
    db_session.add(
        Document(
            claim_id=claim.id,
            filename="bad.pdf",
            content_type="application/pdf",
            size_bytes=10,
            sha256="def",
            storage_key="claims/test/raw/bad.pdf",
        )
    )
    db_session.commit()

    class InvalidStorage:
        def __init__(self):
            self.root = None

        def get_bytes(self, key):
            raise InvalidDocumentError("corrupt PDF")

    monkeypatch.setattr(processor, "StorageService", InvalidStorage)
    asyncio.run(processor.process_claim_pipeline(claim.id, job.id))
    db_session.expire_all()
    job_after = db_session.query(ProcessingJob).filter(ProcessingJob.id == job.id).first()
    assert job_after.status == "dead_letter"
    assert job_after.retry_count == 1
    assert db_session.query(Claim).filter(Claim.id == claim.id).first().status == "failed"


def test_processor_ready_job_is_idempotent_noop(db_session, monkeypatch):
    claim, job = _make_claim_and_job(db_session, "PROC-READY", status="ready")
    called = {"storage": False}

    class FailIfCalled:
        def __init__(self):
            raise AssertionError("Storage must not be touched for ready jobs")

    monkeypatch.setattr(processor, "StorageService", FailIfCalled)
    asyncio.run(processor.process_claim_pipeline(claim.id, job.id))
    assert called["storage"] is False


def test_durable_queue_fails_closed_when_broker_task_unavailable(monkeypatch):
    monkeypatch.setattr(celery_module, "settings", SimpleNamespace(use_local_queue=False, redis_url="redis://x"))
    monkeypatch.setattr(celery_module, "celery_process_claim", None)
    with pytest.raises(QueueUnavailableError):
        celery_module.enqueue_claim_processing("claim-1", "job-1")


def test_create_claim_returns_503_and_marks_failed_when_queue_unavailable(
    client, login_headers, db_session, monkeypatch
):
    import app.api.claims as claims_api

    def fail_queue(claim_id, job_id):
        raise QueueUnavailableError("broker down")

    monkeypatch.setattr(claims_api, "enqueue_claim_processing", fail_queue)
    headers = login_headers("officer")
    resp = client.post(
        "/api/claims",
        headers=headers,
        data={"policy_number": "POL-QUEUE-FAIL", "claim_type": "inpatient"},
        files=[("files", ("bill.pdf", BytesIO(_pdf_bytes()), "application/pdf"))],
    )
    assert resp.status_code == 503
    db_session.expire_all()
    # The failed claim is visible and has no false queued job.
    job = (
        db_session.query(ProcessingJob)
        .join(Claim, ProcessingJob.claim_id == Claim.id)
        .filter(Claim.policy_number == "POL-QUEUE-FAIL")
        .order_by(ProcessingJob.created_at.desc())
        .first()
    )
    assert job is not None
    assert job.status == "failed"
    assert job.current_stage == "queue_unavailable"
    claim = db_session.query(Claim).filter(Claim.id == job.claim_id).first()
    assert claim.status == "failed"


def test_manual_replay_endpoint_resets_dead_letter_job(client, login_headers, db_session, monkeypatch):
    import app.api.claims as claims_api

    monkeypatch.setattr(claims_api, "enqueue_claim_processing", lambda claim_id, job_id: None)
    claim, job = _make_claim_and_job(
        db_session,
        "REPLAY-API",
        status="dead_letter",
        current_stage="dead_letter",
        retry_count=3,
        error_message="failed",
        dead_lettered_at=datetime.now(UTC),
    )
    headers = login_headers("officer")
    resp = client.post(f"/api/jobs/{job.id}/retry", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "queued"
    assert body["retry_count"] == 0
    assert body["replay_count"] == 1
    assert body["error_message"] is None
    db_session.expire_all()
    claim_after = db_session.query(Claim).filter(Claim.id == claim.id).first()
    assert claim_after.status == "queued"
