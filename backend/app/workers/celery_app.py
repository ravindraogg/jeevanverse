import asyncio
from datetime import UTC, datetime, timedelta
import logging

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class QueueUnavailableError(RuntimeError):
    pass


settings = get_settings()

celery_app = None
celery_process_claim = None
celery_deliver_soap = None

if not settings.use_local_queue:
    from celery import Celery

    celery_app = Celery(
        "starr_claims",
        broker=settings.redis_url,
        backend=settings.redis_url,
    )
    celery_app.conf.update(
        task_default_queue="claims",
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        task_track_started=True,
        broker_connection_retry_on_startup=True,
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_time_limit=1800,
        task_soft_time_limit=1700,
    )

    @celery_app.task(name="claims.process_claim", bind=True, max_retries=0)
    def celery_process_claim(self, claim_id: str, job_id: str) -> None:
        from app.workers.processor import process_claim_pipeline

        asyncio.run(process_claim_pipeline(claim_id, job_id))

    @celery_app.task(name="soap.deliver", bind=True, max_retries=0)
    def celery_deliver_soap(self, delivery_id: str) -> None:
        from app.workers.soap_worker import deliver_soap_submission

        asyncio.run(deliver_soap_submission(delivery_id))


def _schedule_local(coro) -> None:
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except RuntimeError:
        asyncio.run(coro)


def enqueue_claim_processing(claim_id: str, job_id: str) -> None:
    """Enqueue a claim job. Raises QueueUnavailableError if broker is unavailable."""
    if settings.use_local_queue:
        # Local in-process execution is explicitly a development-only mode.
        from app.workers.processor import process_claim_pipeline

        _schedule_local(process_claim_pipeline(claim_id, job_id))
        return
    if celery_process_claim is None:
        raise QueueUnavailableError("Durable queue task is not configured")
    try:
        celery_process_claim.apply_async(args=[claim_id, job_id], task_id=job_id)
    except Exception as exc:
        raise QueueUnavailableError("Durable task queue is unavailable") from exc


def enqueue_retry(claim_id: str, job_id: str, delay_seconds: float) -> None:
    delay = max(0.0, float(delay_seconds))
    if settings.use_local_queue:
        from app.workers.processor import process_claim_pipeline

        async def _delayed() -> None:
            await asyncio.sleep(delay)
            await process_claim_pipeline(claim_id, job_id)

        _schedule_local(_delayed())
        return
    if celery_process_claim is None:
        raise QueueUnavailableError("Durable queue task is not configured")
    try:
        celery_process_claim.apply_async(
            args=[claim_id, job_id],
            countdown=delay,
            task_id=f"{job_id}:retry",
        )
    except Exception as exc:
        raise QueueUnavailableError("Durable task queue is unavailable") from exc


def enqueue_soap_delivery(delivery_id: str, countdown: float = 0.0) -> None:
    delay = max(0.0, float(countdown))
    if settings.use_local_queue:
        from app.workers.soap_worker import deliver_soap_submission

        async def _delayed() -> None:
            if delay:
                await asyncio.sleep(delay)
            await deliver_soap_submission(delivery_id)

        _schedule_local(_delayed())
        return
    if celery_deliver_soap is None:
        raise QueueUnavailableError("Durable SOAP queue task is not configured")
    try:
        celery_deliver_soap.apply_async(
            args=[delivery_id],
            countdown=delay,
            task_id=f"soap:{delivery_id}",
        )
    except Exception as exc:
        raise QueueUnavailableError("Durable task queue is unavailable") from exc


def recover_pending_jobs(db=None, *, stale_seconds: int | None = None) -> dict:
    """Requeue persisted queued/stale-processing/due-retry jobs on worker start.

    Jobs that cannot be re-enqueued are marked dead_letter (visible and manually
    replayable) rather than being left falsely queued.
    """
    from app.db.session import SessionLocal
    from app.models.claims import Claim, ProcessingJob
    from app.services.audit import record_audit_event

    own_session = db is None
    session = db or SessionLocal()
    settings_now = get_settings()
    stale = stale_seconds if stale_seconds is not None else settings_now.processing_stale_seconds
    counts = {"recovered": 0, "requeued": 0, "dead_lettered": 0}
    try:
        now = datetime.now(UTC)
        jobs = (
            session.query(ProcessingJob)
            .filter(ProcessingJob.status.in_(["queued", "processing", "retry_scheduled"]))
            .all()
        )
        for job in jobs:
            should_recover = False
            if job.status == "queued":
                should_recover = True
            elif job.status == "processing":
                hb = job.last_heartbeat_at
                if hb is None:
                    should_recover = True
                else:
                    if hb.tzinfo is None:
                        hb = hb.replace(tzinfo=UTC)
                    should_recover = (now - hb).total_seconds() >= stale
            elif job.status == "retry_scheduled":
                due = job.next_attempt_at
                if due is not None:
                    if due.tzinfo is None:
                        due = due.replace(tzinfo=UTC)
                    should_recover = due <= now
            if not should_recover:
                continue
            job.status = "queued"
            job.current_stage = "recovered_queued"
            job.queued_at = now
            job.last_heartbeat_at = now
            job.next_attempt_at = None
            claim = session.query(Claim).filter(Claim.id == job.claim_id).first()
            if claim is not None and claim.status in {"processing", "queued"}:
                claim.status = "queued"
            records = []
            session.flush()
            record_audit_event(
                session,
                event_type="processing_job_recovered",
                actor_id="system-recovery",
                actor_role="system",
                claim_id=job.claim_id,
                tenant_id=claim.tenant_id if claim else "starr-default",
                payload={"job_id": job.id, "retry_count": job.retry_count},
            )
            records.append(job)
            session.commit()
            for record in records:
                counts["recovered"] += 1
                try:
                    enqueue_claim_processing(record.claim_id, record.id)
                    counts["requeued"] += 1
                except Exception as exc:
                    record = session.query(ProcessingJob).filter(ProcessingJob.id == record.id).first()
                    if record is not None:
                        record.status = "dead_letter"
                        record.current_stage = "dead_letter"
                        record.dead_lettered_at = datetime.now(UTC)
                        record.error_message = f"Queue unavailable during recovery: {type(exc).__name__}"
                        claim = session.query(Claim).filter(Claim.id == record.claim_id).first()
                        if claim is not None:
                            claim.status = "failed"
                        record_audit_event(
                            session,
                            event_type="processing_job_recovery_failed",
                            actor_id="system-recovery",
                            actor_role="system",
                            claim_id=record.claim_id,
                            tenant_id=claim.tenant_id if claim else "starr-default",
                            payload={"job_id": record.id, "error": record.error_message},
                        )
                        session.commit()
                        counts["dead_lettered"] += 1
        return counts
    finally:
        if own_session:
            session.close()


if not settings.use_local_queue and celery_app is not None:
    from celery.signals import worker_ready

    @worker_ready.connect
    def _recover_on_worker_ready(*_args, **_kw) -> None:  # pragma: no cover - Celery hook
        try:
            recover_pending_jobs()
        except Exception:
            logger.exception("Failed to recover pending processing jobs")
        try:
            from app.workers.soap_worker import recover_soap_deliveries

            recover_soap_deliveries()
        except Exception:
            logger.exception("Failed to recover pending SOAP outbox deliveries")
