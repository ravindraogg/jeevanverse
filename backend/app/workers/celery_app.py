import asyncio

from app.core.config import get_settings
from app.workers.processor import process_claim_pipeline

settings = get_settings()

celery_app = None
celery_process_claim = None

if not settings.use_local_queue:
    from celery import Celery

    celery_app = Celery("starr_claims", broker=settings.redis_url, backend=settings.redis_url)

    @celery_app.task(name="claims.process_claim")
    def celery_process_claim(claim_id: str, job_id: str) -> None:
        asyncio.run(process_claim_pipeline(claim_id, job_id))


def enqueue_claim_processing(claim_id: str, job_id: str) -> None:
    if settings.use_local_queue or celery_process_claim is None:
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(process_claim_pipeline(claim_id, job_id))
            return
        except RuntimeError:
            asyncio.run(process_claim_pipeline(claim_id, job_id))
            return
    celery_process_claim.delay(claim_id, job_id)
