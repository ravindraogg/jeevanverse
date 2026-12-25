import asyncio
from datetime import UTC, datetime
import hashlib
import hmac
import json
from pathlib import Path
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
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
from app.services.audit import record_audit_event
from app.services.evaluation.url_safety import UnsafeUrlError, download_remote_file
from app.services.ingestion.validation import (
    ALLOWED_EXTENSIONS,
    InvalidDocumentError,
    detect_document_type,
    sanitize_filename,
    validate_document_bytes,
)
from app.services.storage import StorageError, StorageService, build_storage_key
from app.workers.celery_app import QueueUnavailableError, enqueue_claim_processing

router = APIRouter(prefix="/api/eval", tags=["evaluation"])

EVAL_TENANT_ID = "eval-isolated"
EVAL_ACTOR_ID = "competition-evaluator"


def _require_eval_enabled() -> None:
    if not get_settings().enable_eval_endpoint:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation endpoint disabled")


def _require_eval_access(
    request: Request,
    _: None = Depends(_require_eval_enabled),
) -> None:
    expected = get_settings().eval_api_token
    if not expected:
        return
    supplied = ""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        supplied = auth[7:].strip()
    elif request.headers.get("x-eval-token"):
        supplied = request.headers.get("x-eval-token", "").strip()
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Evaluator authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )


def _request_hash(body: EvalClaimRequest) -> str:
    canonical = json.dumps(
        {
            "claim_id": body.claim_id,
            "policy_number": body.policy_number,
            "files": body.files,
            "network": body.network,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _filename_for_url(file_url: str, idx: int, data: bytes) -> str:
    raw_name = file_url.split("?", 1)[0].rsplit("/", 1)[-1]
    candidate = sanitize_filename(raw_name, default=f"file_{idx}")
    ext = Path(candidate).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        _, detected_ext = detect_document_type(data)
        candidate = f"{candidate}{detected_ext}"
    return candidate


def _status_url(request: Request, claim_id: str) -> str:
    return str(request.url_for("eval_claim_status", claim_id=claim_id))


@router.post("/claims", response_model=EvalClaimResponse)
async def eval_submit_claim(
    body: EvalClaimRequest,
    request: Request,
    _: None = Depends(_require_eval_access),
    db: Session = Depends(get_db),
) -> EvalClaimResponse:
    settings = get_settings()
    storage = StorageService()

    request_hash = _request_hash(body)
    existing = (
        db.query(Claim)
        .filter(Claim.tenant_id == EVAL_TENANT_ID, Claim.eval_claim_id == body.claim_id)
        .first()
    )
    if existing:
        if existing.eval_request_hash != request_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="claim_id already exists with a different request payload",
            )
        return EvalClaimResponse(status_url=_status_url(request, body.claim_id))

    # Download all remote files first with URL/IP/DNS/size controls. Nothing is
    # persisted until every file has downloaded and passed document validation.
    results = await asyncio.gather(
        *(
            download_remote_file(
                file_url,
                max_bytes=settings.eval_max_file_bytes,
                timeout=settings.eval_download_timeout,
            )
            for file_url in body.files
        ),
        return_exceptions=True,
    )
    validated_files: list[tuple[str, str, bytes]] = []
    for idx, result in enumerate(results, start=1):
        if isinstance(result, UnsafeUrlError):
            raise HTTPException(status_code=400, detail=f"Invalid remote file URL: {result}") from result
        if isinstance(result, BaseException):
            raise HTTPException(status_code=400, detail="Failed to download remote claim file") from result
        data, ctype = result
        file_url = body.files[idx - 1]
        try:
            filename = _filename_for_url(file_url, idx, data)
            safe_name, detected_type = validate_document_bytes(
                data,
                filename=filename,
                declared_content_type=ctype,
                max_bytes=settings.eval_max_file_bytes,
            )
        except InvalidDocumentError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid remote claim file: {exc}") from exc
        validated_files.append((safe_name, detected_type, data))

    stored_keys: list[str] = []
    try:
        claim = Claim(
            claim_number=f"EVAL-{uuid.uuid4().hex[:16].upper()}",
            tenant_id=EVAL_TENANT_ID,
            eval_claim_id=body.claim_id,
            eval_request_hash=request_hash,
            policy_number=body.policy_number.strip(),
            is_network_hospital=body.network,
            status="queued",
        )
        db.add(claim)
        db.flush()

        for safe_name, detected_type, content in validated_files:
            sha = hashlib.sha256(content).hexdigest()
            key = build_storage_key(f"eval/{claim.id}/raw", safe_name)
            storage.put_bytes(key, content, detected_type)
            stored_keys.append(key)
            db.add(
                Document(
                    claim_id=claim.id,
                    filename=safe_name,
                    content_type=detected_type,
                    size_bytes=len(content),
                    sha256=sha,
                    storage_key=key,
                )
            )

        job = ProcessingJob(
            claim_id=claim.id,
            idempotency_key=f"eval:{claim.id}",
            status="queued",
            current_stage="queued",
            max_retries=settings.processing_max_retries,
            queued_at=datetime.now(UTC),
        )
        db.add(job)
        record_audit_event(
            db,
            event_type="eval_claim_submitted",
            actor_id=EVAL_ACTOR_ID,
            actor_role="evaluator",
            claim_id=claim.id,
            tenant_id=EVAL_TENANT_ID,
            payload={"claim_id": body.claim_id, "file_count": len(validated_files)},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        for key in stored_keys:
            try:
                storage.delete(key)
            except Exception:
                pass
        existing = (
            db.query(Claim)
            .filter(Claim.tenant_id == EVAL_TENANT_ID, Claim.eval_claim_id == body.claim_id)
            .first()
        )
        if existing:
            if existing.eval_request_hash != request_hash:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="claim_id already exists with a different request payload",
                )
            return EvalClaimResponse(status_url=_status_url(request, body.claim_id))
        raise HTTPException(status_code=409, detail="Concurrent evaluation submission conflict") from None
    except StorageError as exc:
        db.rollback()
        for key in stored_keys:
            try:
                storage.delete(key)
            except Exception:
                pass
        raise HTTPException(status_code=503, detail="Claim storage is unavailable") from exc
    except Exception:
        db.rollback()
        for key in stored_keys:
            try:
                storage.delete(key)
            except Exception:
                pass
        raise

    try:
        enqueue_claim_processing(claim.id, job.id)
    except QueueUnavailableError as exc:
        job_row = db.query(ProcessingJob).filter(ProcessingJob.id == job.id).first()
        claim_row = db.query(Claim).filter(Claim.id == claim.id).first()
        if job_row is not None:
            job_row.status = "failed"
            job_row.current_stage = "queue_unavailable"
            job_row.error_message = "Processing queue unavailable at submission time"
            job_row.finished_at = datetime.now(UTC)
        if claim_row is not None:
            claim_row.status = "failed"
        record_audit_event(
            db,
            event_type="eval_queue_unavailable",
            actor_id=EVAL_ACTOR_ID,
            actor_role="evaluator",
            claim_id=claim.id,
            tenant_id=EVAL_TENANT_ID,
            payload={"job_id": job.id},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Processing queue unavailable; evaluation job was not queued",
        ) from exc

    return EvalClaimResponse(status_url=_status_url(request, body.claim_id))


@router.get("/claims/{claim_id}/status", response_model=EvalStatusResponse, name="eval_claim_status")
def eval_claim_status(
    claim_id: str,
    _: None = Depends(_require_eval_access),
    db: Session = Depends(get_db),
) -> EvalStatusResponse:
    claim = (
        db.query(Claim)
        .filter(Claim.tenant_id == EVAL_TENANT_ID, Claim.eval_claim_id == claim_id)
        .first()
    )
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")

    job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.claim_id == claim.id)
        .order_by(ProcessingJob.created_at.desc())
        .first()
    )
    job_status = job.status if job else "failed"
    if job_status in {"queued", "retry_scheduled"}:
        return EvalStatusResponse(status="queued", result=None)
    if job_status == "processing":
        return EvalStatusResponse(status="processing", result=None)
    if job_status in {"failed", "dead_letter"}:
        return EvalStatusResponse(status="failed", result=None)

    adj = (
        db.query(AdjudicationRun)
        .filter(AdjudicationRun.claim_id == claim.id)
        .order_by(AdjudicationRun.created_at.desc())
        .first()
    )
    if adj is None:
        return EvalStatusResponse(status="failed", result=None)
    flags = [
        s.signal_type
        for s in db.query(FraudSignal).filter(FraudSignal.claim_id == claim.id).all()
    ]
    return EvalStatusResponse(
        status="ready",
        result=EvalResultPayload(
            decision=adj.decision,
            claim_type="daycare" if claim.claim_type == "daycare" else "inpatient",
            payable_amount=float(adj.payable_amount),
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
