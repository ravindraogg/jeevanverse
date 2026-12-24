import hashlib
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models.claims import (
    AdjudicationRun,
    Claim,
    Document,
    FraudSignal,
    ProcessingJob,
)
from app.schemas.claims import (
    EvalClaimRequest,
    EvalClaimResponse,
    EvalResultFields,
    EvalResultPayload,
    EvalStatusResponse,
)
from app.services.evaluation.url_safety import UnsafeUrlError, download_remote_file
from app.services.storage import StorageService
from app.workers.celery_app import enqueue_claim_processing

router = APIRouter(prefix="/api/eval", tags=["evaluation"])


def _require_eval_enabled() -> None:
    if not get_settings().enable_eval_endpoint:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation endpoint disabled")


@router.post("/claims", response_model=EvalClaimResponse)
async def eval_submit_claim(
    body: EvalClaimRequest,
    request: Request,
    _: None = Depends(_require_eval_enabled),
    db: Session = Depends(get_db),
) -> EvalClaimResponse:
    settings = get_settings()
    storage = StorageService()

    existing = db.query(Claim).filter(Claim.claim_number == body.claim_id).first()
    if existing:
        status_url = str(request.url_for("eval_claim_status", claim_id=body.claim_id))
        return EvalClaimResponse(status_url=status_url)

    claim = Claim(
        claim_number=body.claim_id,
        policy_number=body.policy_number,
        status="queued",
    )
    db.add(claim)
    db.flush()

    for idx, file_url in enumerate(body.files, start=1):
        if body.network:
            try:
                content, ctype = await download_remote_file(
                    file_url,
                    max_bytes=settings.eval_max_file_bytes,
                    timeout=settings.eval_download_timeout,
                )
            except UnsafeUrlError as exc:
                db.rollback()
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except Exception as exc:
                db.rollback()
                raise HTTPException(status_code=400, detail="Failed to download remote claim file") from exc
        else:
            content, ctype = b"", "application/octet-stream"

        fname = file_url.split("/")[-1].split("?")[0] or f"file_{idx}.bin"
        sha = hashlib.sha256(content).hexdigest()
        key = f"eval/{claim.id}/{uuid.uuid4().hex}_{fname}"
        storage.put_bytes(key, content, ctype)
        db.add(
            Document(
                claim_id=claim.id,
                filename=fname,
                content_type=ctype,
                size_bytes=len(content),
                sha256=sha,
                storage_key=key,
            )
        )

    job = ProcessingJob(
        claim_id=claim.id,
        idempotency_key=f"eval:{body.claim_id}",
        status="queued",
        current_stage="queued",
    )
    db.add(job)
    db.commit()

    enqueue_claim_processing(claim.id, job.id)
    status_url = str(request.url_for("eval_claim_status", claim_id=body.claim_id))
    return EvalClaimResponse(status_url=status_url)


@router.get("/claims/{claim_id}/status", response_model=EvalStatusResponse, name="eval_claim_status")
def eval_claim_status(
    claim_id: str,
    _: None = Depends(_require_eval_enabled),
    db: Session = Depends(get_db),
) -> EvalStatusResponse:
    claim = db.query(Claim).filter(Claim.claim_number == claim_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")

    job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.claim_id == claim.id)
        .order_by(ProcessingJob.created_at.desc())
        .first()
    )
    job_status = job.status if job else "queued"
    if job_status in ("queued", "processing"):
        return EvalStatusResponse(status=job_status, result=None)
    if job_status == "failed":
        return EvalStatusResponse(status="failed", result=None)

    adj = (
        db.query(AdjudicationRun)
        .filter(AdjudicationRun.claim_id == claim.id)
        .order_by(AdjudicationRun.created_at.desc())
        .first()
    )
    flags = [
        s.signal_type
        for s in db.query(FraudSignal).filter(FraudSignal.claim_id == claim.id).all()
    ]
    decision = adj.decision if adj else (claim.proposed_decision or "query")
    payable = float(adj.payable_amount) if adj else float(claim.payable_amount or 0)
    return EvalStatusResponse(
        status="ready",
        result=EvalResultPayload(
            decision=decision,
            payable_amount=payable,
            fields=EvalResultFields(
                patient_name=claim.patient_name,
                admission_date=claim.admission_date,
                discharge_date=claim.discharge_date,
                diagnosis=claim.diagnosis,
                total_billed=float(claim.total_billed) if claim.total_billed is not None else None,
            ),
            fraud_flags=sorted(set(flags)),
        ),
    )
