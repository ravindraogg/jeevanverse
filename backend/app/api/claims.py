from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import Actor, Role, get_current_actor, require_roles
from app.db.session import get_db
from app.models.claims import (
    AdjudicationLineResult,
    AdjudicationRun,
    AuditEvent,
    Claim,
    Document,
    DocumentPage,
    ExtractedField,
    FraudSignal,
    LineItem,
    OfficerAction,
    ProcessingJob,
    SoapDelivery,
)
from app.schemas.claims import (
    AdjudicationOut,
    ClaimListResponse,
    ClaimSummary,
    DocumentOut,
    DocumentPageOut,
    ExtractedFieldOut,
    FraudSignalOut,
    NetworkStatusUpdateRequest,
    OfficerDecisionRequest,
)
from app.services.adjudication.engine import (
    ZERO,
    AdjudicationInput,
    LineItemInput,
    adjudicate_claim,
    resolve_rule_version,
    round_money,
)
from app.services.audit import record_audit_event
from app.services.ingestion.validation import (
    MAX_UPLOAD_BYTES,
    InvalidDocumentError,
    sanitize_filename,
    validate_document_bytes,
)
from app.services.storage import StorageError, StorageService, build_storage_key
from app.workers.celery_app import (
    QueueUnavailableError,
    enqueue_claim_processing,
    enqueue_soap_delivery,
)

router = APIRouter(prefix="/api", tags=["claims"])

MAX_FILES_PER_CLAIM = 10
_CLAIM_NUMBER_RE = re.compile(r"^[A-Za-z0-9._/-]{1,64}$")


def _to_summary(c: Claim) -> ClaimSummary:
    return ClaimSummary(
        id=c.id,
        claim_number=c.claim_number,
        policy_number=c.policy_number,
        plan_code=c.plan_code,
        claim_type=c.claim_type,
        is_network_hospital=c.is_network_hospital,
        policy_rule_version=c.policy_rule_version,
        network_updated_by=c.network_updated_by,
        network_updated_at=c.network_updated_at,
        network_update_reason=c.network_update_reason,
        status=c.status,
        proposed_decision=c.proposed_decision,
        final_decision=c.final_decision,
        payable_amount=float(c.payable_amount) if c.payable_amount is not None else None,
        total_billed=float(c.total_billed) if c.total_billed is not None else None,
        patient_name=c.patient_name,
        admission_date=c.admission_date,
        discharge_date=c.discharge_date,
        diagnosis=c.diagnosis,
        risk_level=c.risk_level,
        soap_status=c.soap_status,
        soap_reference=c.soap_reference,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def _tenant_claim(db: Session, claim_id: str, actor: Actor) -> Claim:
    claim = db.query(Claim).filter(Claim.id == claim_id, Claim.tenant_id == actor.tenant_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
    return claim


def _parse_nonnegative_decimal(raw: str | None, label: str) -> Decimal | None:
    if raw is None or not raw.strip():
        return None
    try:
        value = Decimal(raw.strip())
    except InvalidOperation as exc:
        raise HTTPException(status_code=400, detail=f"Invalid {label}.") from exc
    if not value.is_finite() or value < 0:
        raise HTTPException(status_code=400, detail=f"{label} must be a finite non-negative amount.")
    if value >= Decimal("1000000000000"):
        raise HTTPException(status_code=400, detail=f"{label} is too large.")
    return round_money(value)


def _job_payload(job: ProcessingJob) -> dict:
    return {
        "id": job.id,
        "claim_id": job.claim_id,
        "status": job.status,
        "current_stage": job.current_stage,
        "error_message": job.error_message,
        "retry_count": job.retry_count,
        "max_retries": job.max_retries,
        "replay_count": job.replay_count,
        "stage_timings": job.stage_timings_json or {},
        "queued_at": job.queued_at.isoformat() if job.queued_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "next_attempt_at": job.next_attempt_at.isoformat() if job.next_attempt_at else None,
        "dead_lettered_at": job.dead_lettered_at.isoformat() if job.dead_lettered_at else None,
    }


@router.post("/claims", response_model=ClaimSummary, status_code=status.HTTP_201_CREATED)
async def create_claim(
    policy_number: str = Form(...),
    claim_type: str = Form("inpatient"),
    claim_number: str | None = Form(None),
    patient_name: str | None = Form(None),
    admission_date: str | None = Form(None),
    discharge_date: str | None = Form(None),
    diagnosis: str | None = Form(None),
    total_billed: str | None = Form(None),
    is_network_hospital: bool | None = Form(None),
    files: list[UploadFile] = File(...),
    actor: Actor = Depends(require_roles(Role.OFFICER, Role.SENIOR_REVIEWER, Role.OPS_MANAGER)),
    db: Session = Depends(get_db),
) -> ClaimSummary:
    if not files:
        raise HTTPException(status_code=400, detail="At least one claim file is required.")
    if len(files) > MAX_FILES_PER_CLAIM:
        raise HTTPException(status_code=400, detail=f"At most {MAX_FILES_PER_CLAIM} files are allowed.")
    policy_clean = policy_number.strip()
    if not policy_clean or len(policy_clean) > 64 or any(ord(ch) < 32 for ch in policy_clean):
        raise HTTPException(status_code=400, detail="Invalid policy_number.")
    claim_type_clean = claim_type.strip().lower()
    if not claim_type_clean or len(claim_type_clean) > 32:
        raise HTTPException(status_code=400, detail="Invalid claim_type.")
    parsed_billed = _parse_nonnegative_decimal(total_billed, "total_billed")

    cnum = claim_number.strip() if (claim_number and claim_number.strip()) else f"CLM-{uuid.uuid4().hex[:8].upper()}"
    if not _CLAIM_NUMBER_RE.match(cnum):
        raise HTTPException(status_code=400, detail="Invalid claim_number format.")
    if db.query(Claim).filter(Claim.claim_number == cnum).first():
        raise HTTPException(status_code=409, detail="claim_number already exists")

    # Read and validate every file before writing anything to storage/DB.
    validated_files: list[tuple[str, str, bytes]] = []
    for uf in files:
        original = uf.filename or "upload.bin"
        data = await uf.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=400, detail="File exceeds maximum allowed size.")
        try:
            safe_name, detected_type = validate_document_bytes(
                data,
                filename=original,
                declared_content_type=uf.content_type,
                max_bytes=MAX_UPLOAD_BYTES,
            )
        except InvalidDocumentError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid claim file: {exc}") from exc
        validated_files.append((safe_name, detected_type, data))

    adm_clean = admission_date.strip()[:32] if (admission_date and admission_date.strip()) else None
    pinned_rule_ver: str | None = None
    if adm_clean:
        try:
            pinned_rule_ver = resolve_rule_version(datetime.fromisoformat(adm_clean).date())
        except ValueError:
            pinned_rule_ver = None

    claim = Claim(
        claim_number=cnum,
        tenant_id=actor.tenant_id,
        policy_number=policy_clean,
        claim_type=claim_type_clean,
        is_network_hospital=is_network_hospital,
        policy_rule_version=pinned_rule_ver,
        patient_name=patient_name.strip()[:255] if (patient_name and patient_name.strip()) else None,
        admission_date=adm_clean,
        discharge_date=discharge_date.strip()[:32] if (discharge_date and discharge_date.strip()) else None,
        diagnosis=diagnosis.strip()[:512] if (diagnosis and diagnosis.strip()) else None,
        total_billed=parsed_billed,
        status="queued",
    )
    storage = StorageService()
    stored_keys: list[str] = []
    try:
        db.add(claim)
        db.flush()

        for fname, fval in [
            ("patient_name", claim.patient_name),
            ("admission_date", claim.admission_date),
            ("discharge_date", claim.discharge_date),
            ("diagnosis", claim.diagnosis),
            ("total_billed", str(claim.total_billed) if claim.total_billed is not None else None),
        ]:
            if fval is not None:
                db.add(
                    ExtractedField(
                        claim_id=claim.id,
                        field_name=fname,
                        field_value=fval,
                        confidence=1.0,
                        extraction_method="officer_intake",
                        document_id=None,
                        page_number=None,
                        bbox_json=None,
                        ocr_block_index=None,
                    )
                )

        for safe_name, detected_type, content in validated_files:
            sha = hashlib.sha256(content).hexdigest()
            key = build_storage_key(f"claims/{claim.id}/raw", safe_name)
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
            idempotency_key=f"{claim.id}:initial",
            status="queued",
            current_stage="queued",
            max_retries=get_settings().processing_max_retries,
            queued_at=datetime.now(UTC),
        )
        db.add(job)
        record_audit_event(
            db,
            event_type="claim_created",
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            claim_id=claim.id,
            tenant_id=actor.tenant_id,
            payload={"policy_number": policy_clean, "file_count": len(validated_files)},
        )
        db.commit()
        db.refresh(claim)
    except IntegrityError:
        db.rollback()
        for key in stored_keys:
            try:
                storage.delete(key)
            except Exception:
                pass
        raise HTTPException(status_code=409, detail="Claim conflict") from None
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
            event_type="claim_queue_unavailable",
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            claim_id=claim.id,
            tenant_id=actor.tenant_id,
            payload={"job_id": job.id},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Processing queue unavailable; claim was saved as failed and not queued",
        ) from exc

    return _to_summary(claim)


def _parse_date_boundary(raw: str | None, *, end: bool) -> datetime | None:
    if raw is None or not raw.strip():
        return None
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid date filter; use ISO 8601 format") from exc
    if len(raw.strip()) <= 10:
        if end:
            parsed = parsed.replace(hour=23, minute=59, second=59, microsecond=999999)
        else:
            parsed = parsed.replace(hour=0, minute=0, second=0, microsecond=0)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _parse_date_boundary_for_db(db: Session, raw: str | None, *, end: bool) -> datetime | None:
    parsed = _parse_date_boundary(raw, end=end)
    if parsed is None:
        return None
    try:
        is_sqlite = db.bind is not None and db.bind.dialect.name == "sqlite"
    except Exception:
        is_sqlite = False
    # SQLite stores naive timestamps, while PostgreSQL supports aware timestamps.
    return parsed.replace(tzinfo=None) if is_sqlite else parsed


@router.get("/claims", response_model=ClaimListResponse)
def list_claims(
    status_filter: str | None = Query(None, alias="status"),
    search: str | None = Query(None),
    risk_level: str | None = Query(None),
    claim_type: str | None = Query(None),
    soap_status: str | None = Query(None),
    date_from: str | None = Query(None),
    date_to: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> ClaimListResponse:
    q = db.query(Claim).filter(Claim.tenant_id == actor.tenant_id)
    if status_filter:
        q = q.filter(Claim.status == status_filter)
    if risk_level:
        q = q.filter(Claim.risk_level == risk_level)
    if claim_type:
        q = q.filter(Claim.claim_type == claim_type)
    if soap_status:
        q = q.filter(Claim.soap_status == soap_status)
    start = _parse_date_boundary_for_db(db, date_from, end=False)
    end = _parse_date_boundary_for_db(db, date_to, end=True)
    if start is not None:
        q = q.filter(Claim.created_at >= start)
    if end is not None:
        q = q.filter(Claim.created_at <= end)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter(
            (Claim.claim_number.ilike(like))
            | (Claim.policy_number.ilike(like))
            | (Claim.patient_name.ilike(like))
        )
    total = q.count()
    rows = q.order_by(Claim.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return ClaimListResponse(items=[_to_summary(r) for r in rows], total=total, page=page, page_size=page_size)


@router.get("/claims/summary")
def get_claims_summary(
    actor: Actor = Depends(
        require_roles(Role.OFFICER, Role.SENIOR_REVIEWER, Role.OPS_MANAGER, Role.AUDITOR)
    ),
    db: Session = Depends(get_db),
) -> dict:
    claims = db.query(Claim).filter(Claim.tenant_id == actor.tenant_id).all()
    now = datetime.now(UTC)
    by_status: dict[str, int] = {}
    by_decision: dict[str, int] = {}
    by_risk: dict[str, int] = {}
    by_soap: dict[str, int] = {}
    by_type: dict[str, int] = {}
    open_ages: list[float] = []
    for c in claims:
        by_status[c.status] = by_status.get(c.status, 0) + 1
        if c.proposed_decision:
            by_decision[c.proposed_decision] = by_decision.get(c.proposed_decision, 0) + 1
        by_risk[c.risk_level] = by_risk.get(c.risk_level, 0) + 1
        by_soap[c.soap_status] = by_soap.get(c.soap_status, 0) + 1
        by_type[c.claim_type] = by_type.get(c.claim_type, 0) + 1
        if c.status not in {"decided", "failed"}:
            created = c.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=UTC)
            open_ages.append(max(0.0, (now - created).total_seconds() / 3600.0))
    fraud_rows = (
        db.query(FraudSignal.signal_type, func.count(FraudSignal.id))
        .join(Claim, FraudSignal.claim_id == Claim.id)
        .filter(Claim.tenant_id == actor.tenant_id)
        .group_by(FraudSignal.signal_type)
        .all()
    )
    return {
        "total_claims": len(claims),
        "by_status": by_status,
        "by_decision": by_decision,
        "by_fraud_signal": {name: count for name, count in fraud_rows},
        "by_risk": by_risk,
        "by_soap_status": by_soap,
        "by_claim_type": by_type,
        "open_count": len(open_ages),
        "needs_review_count": by_status.get("needs_review", 0),
        "high_risk_count": by_risk.get("high", 0),
        "failed_count": by_status.get("failed", 0),
        "decided_count": by_status.get("decided", 0),
        "oldest_open_age_hours": round(max(open_ages), 2) if open_ages else 0.0,
        "average_open_age_hours": round(sum(open_ages) / len(open_ages), 2) if open_ages else 0.0,
    }


@router.get("/claims/{claim_id}", response_model=ClaimSummary)
def get_claim(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> ClaimSummary:
    return _to_summary(_tenant_claim(db, claim_id, actor))


@router.get("/claims/{claim_id}/jobs")
def get_claim_jobs(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[dict]:
    claim = _tenant_claim(db, claim_id, actor)
    jobs = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.claim_id == claim.id)
        .order_by(ProcessingJob.created_at.desc())
        .all()
    )
    return [_job_payload(j) for j in jobs]


@router.get("/claims/{claim_id}/documents", response_model=list[DocumentOut])
def get_claim_documents(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[DocumentOut]:
    claim = _tenant_claim(db, claim_id, actor)
    return [
        DocumentOut(
            id=d.id,
            filename=d.filename,
            content_type=d.content_type,
            size_bytes=d.size_bytes,
            sha256=d.sha256,
            pages=[
                DocumentPageOut(
                    id=p.id,
                    page_number=p.page_number,
                    classification=p.classification,
                    classification_confidence=p.classification_confidence,
                    raw_ocr_text=p.raw_ocr_text,
                )
                for p in sorted(d.pages, key=lambda x: x.page_number)
            ],
        )
        for d in claim.documents
    ]


@router.get("/documents/{document_id}/pages/{page_number}")
def get_document_page_image(
    document_id: str,
    page_number: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> Response:
    page = (
        db.query(DocumentPage)
        .join(Document, DocumentPage.document_id == Document.id)
        .join(Claim, Document.claim_id == Claim.id)
        .filter(
            Document.id == document_id,
            DocumentPage.page_number == page_number,
            Claim.tenant_id == actor.tenant_id,
        )
        .first()
    )
    if not page:
        raise HTTPException(status_code=404, detail="Document page not found")
    try:
        data = StorageService().get_bytes(page.image_storage_key)
    except StorageError as exc:
        raise HTTPException(status_code=503, detail="Document storage unavailable") from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Document page image not found") from exc
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/claims/{claim_id}/fields", response_model=list[ExtractedFieldOut])
def get_extracted_fields(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[ExtractedFieldOut]:
    claim = _tenant_claim(db, claim_id, actor)
    return [
        ExtractedFieldOut(
            id=f.id,
            field_name=f.field_name,
            field_value=f.field_value,
            confidence=f.confidence,
            extraction_method=f.extraction_method,
            document_id=f.document_id,
            page_number=f.page_number,
            bbox_json=f.bbox_json,
            ocr_block_index=f.ocr_block_index,
            conflict_flag=f.conflict_flag,
        )
        for f in claim.extracted_fields
    ]


def _evidence_payload(db: Session, claim: Claim, field: ExtractedField) -> dict:
    document = None
    page = None
    if field.document_id:
        document = (
            db.query(Document)
            .filter(Document.id == field.document_id, Document.claim_id == claim.id)
            .first()
        )
    if document is not None and field.page_number:
        page = (
            db.query(DocumentPage)
            .filter(
                DocumentPage.document_id == document.id,
                DocumentPage.page_number == field.page_number,
            )
            .first()
        )
    block_text = None
    if page is not None and field.ocr_block_index is not None:
        blocks = page.ocr_blocks_json or []
        if isinstance(blocks, list) and 0 <= field.ocr_block_index < len(blocks):
            block = blocks[field.ocr_block_index]
            if isinstance(block, dict):
                block_text = block.get("text")
    has_bbox = bool(
        document is not None
        and page is not None
        and isinstance(field.bbox_json, list)
        and len(field.bbox_json) == 4
    )
    if has_bbox:
        note = None
    elif document is not None and page is not None:
        note = "Source document and page are available, but bounding-box highlighting is unavailable for this extraction."
    elif field.extraction_method == "officer_intake":
        note = "Value came from officer intake; no source document page is attached."
    elif field.extraction_method == "soap_policy":
        note = "Value came from the policy core record; no claim-document page is attached."
    else:
        note = "No source evidence is available for this field."
    return {
        "field_id": field.id,
        "field_name": field.field_name,
        "field_value": field.field_value,
        "confidence": field.confidence,
        "extraction_method": field.extraction_method,
        "document_id": document.id if document else None,
        "document_filename": document.filename if document else None,
        "page_number": field.page_number if page is not None else None,
        "bbox": field.bbox_json if has_bbox else None,
        "highlight_available": has_bbox,
        "ocr_block_index": field.ocr_block_index,
        "ocr_block_text": block_text,
        "source_available": bool(document and page),
        "note": note,
    }


@router.get("/claims/{claim_id}/evidence")
def list_claim_evidence(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[dict]:
    claim = _tenant_claim(db, claim_id, actor)
    return [_evidence_payload(db, claim, f) for f in claim.extracted_fields]


@router.get("/claims/{claim_id}/evidence/{field_id}")
def get_claim_evidence(
    claim_id: str,
    field_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict:
    claim = _tenant_claim(db, claim_id, actor)
    field = (
        db.query(ExtractedField)
        .filter(ExtractedField.id == field_id, ExtractedField.claim_id == claim.id)
        .first()
    )
    if not field:
        raise HTTPException(status_code=404, detail="Evidence field not found")
    return _evidence_payload(db, claim, field)


@router.get("/claims/{claim_id}/fraud", response_model=list[FraudSignalOut])
def get_fraud_signals(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[FraudSignalOut]:
    claim = _tenant_claim(db, claim_id, actor)
    return [
        FraudSignalOut(
            id=s.id,
            signal_type=s.signal_type,
            severity=s.severity,
            confidence=s.confidence,
            detection_method=s.detection_method,
            explanation=s.explanation,
            evidence_json=s.evidence_json,
            status=s.status,
            review_reason=s.review_reason,
            reviewed_by=s.reviewed_by,
            reviewed_at=s.reviewed_at,
        )
        for s in claim.fraud_signals
    ]


@router.get("/claims/{claim_id}/adjudication", response_model=AdjudicationOut | None)
def get_adjudication(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> AdjudicationOut | None:
    claim = _tenant_claim(db, claim_id, actor)
    run = (
        db.query(AdjudicationRun)
        .filter(AdjudicationRun.claim_id == claim.id)
        .order_by(AdjudicationRun.created_at.desc())
        .first()
    )
    if not run:
        return None
    return AdjudicationOut(
        id=run.id,
        policy_version=run.policy_version,
        rule_version=run.rule_version,
        decision=run.decision,
        reason=run.reason,
        total_billed=float(run.total_billed),
        eligible_amount=float(run.eligible_amount),
        total_deductions=float(run.total_deductions),
        payable_amount=float(run.payable_amount),
        policy_clauses=run.policy_clauses,
        copay_breakdown_json=run.copay_breakdown_json
        or (run.llm_reasoning_json.get("copay_breakdown") if isinstance(run.llm_reasoning_json, dict) else None),
        llm_reasoning_json=run.llm_reasoning_json,
        line_results=[
            {
                "id": lr.id,
                "description": lr.description,
                "category": lr.category,
                "billed_amount": float(lr.billed_amount),
                "eligible_amount_before_limits": float(lr.eligible_amount_before_limits),
                "non_payable_amount": float(lr.non_payable_amount),
                "room_rent_proportional_deduction": float(lr.room_rent_proportional_deduction),
                "sub_limit_deduction": float(lr.sub_limit_deduction),
                "copay_amount": float(lr.copay_amount),
                "payable_amount": float(lr.payable_amount),
                "reason_codes": lr.reason_codes,
                "rule_ids": lr.rule_ids,
                "policy_citations": lr.policy_citations,
                "calculation_trace": lr.calculation_trace,
            }
            for lr in run.line_results
        ],
    )


def _parse_iso_date_safe(raw: str | None):
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.strip()[:10]).date()
    except ValueError:
        return None


@router.patch("/claims/{claim_id}/network", response_model=ClaimSummary)
def update_claim_network_status(
    claim_id: str,
    body: NetworkStatusUpdateRequest,
    actor: Actor = Depends(require_roles(Role.OFFICER, Role.SENIOR_REVIEWER, Role.OPS_MANAGER)),
    db: Session = Depends(get_db),
) -> ClaimSummary:
    claim = _tenant_claim(db, claim_id, actor)
    if claim.status == "decided":
        raise HTTPException(status_code=409, detail="Cannot update hospital network status after final decision")

    now = datetime.now(UTC)
    prior_network = claim.is_network_hospital
    reason_clean = body.reason.strip()
    claim.is_network_hospital = body.is_network_hospital
    claim.network_updated_by = actor.user_id
    claim.network_updated_at = now
    claim.network_update_reason = reason_clean

    record_audit_event(
        db,
        event_type="hospital_network_updated",
        actor_id=actor.user_id,
        actor_role=actor.role.value,
        claim_id=claim.id,
        tenant_id=actor.tenant_id,
        payload={
            "prior_network_status": prior_network,
            "is_network_hospital": body.is_network_hospital,
            "reason": reason_clean,
            "updated_at": now.isoformat(),
        },
    )

    latest_run = (
        db.query(AdjudicationRun)
        .filter(AdjudicationRun.claim_id == claim.id)
        .order_by(AdjudicationRun.created_at.desc())
        .first()
    )
    if latest_run and isinstance(latest_run.llm_reasoning_json, dict):
        saved_inputs = latest_run.llm_reasoning_json.get("adjudication_inputs")
        if isinstance(saved_inputs, dict):
            db_lines = db.query(LineItem).filter(LineItem.claim_id == claim.id).all()
            line_inputs = [
                LineItemInput(
                    description=li.description,
                    category=li.category,
                    billed_amount=Decimal(li.amount),
                )
                for li in db_lines
            ]
            active_signals = [
                s for s in db.query(FraudSignal).filter(FraudSignal.claim_id == claim.id).all()
                if s.status in {"open", "escalated"}
            ]
            sum_ins_raw = saved_inputs.get("sum_insured")
            room_rate_raw = saved_inputs.get("room_rate_per_day")
            adj_out = adjudicate_claim(
                AdjudicationInput(
                    plan_code=str(saved_inputs.get("plan_code") or ""),
                    sum_insured=Decimal(str(sum_ins_raw)) if sum_ins_raw is not None else ZERO,
                    member_age_at_admission=saved_inputs.get("member_age_at_admission"),
                    first_policy_start_date=_parse_iso_date_safe(saved_inputs.get("first_policy_start_date")),
                    admission_date=_parse_iso_date_safe(saved_inputs.get("admission_date")),
                    discharge_date=_parse_iso_date_safe(saved_inputs.get("discharge_date")),
                    diagnosis=saved_inputs.get("diagnosis"),
                    claim_type=claim.claim_type,
                    room_rate_per_day=Decimal(str(room_rate_raw)) if room_rate_raw is not None else None,
                    room_days=saved_inputs.get("room_days"),
                    is_icu_stay=bool(saved_inputs.get("is_icu_stay", False)),
                    line_items=line_inputs,
                    has_blocking_fraud_or_conflict=bool(active_signals),
                    blocking_reasons=[s.explanation for s in active_signals][:5],
                    policy_lookup_error=saved_inputs.get("policy_lookup_error"),
                    is_network_hospital=body.is_network_hospital,
                    discharge_summary_text=saved_inputs.get("discharge_summary_text"),
                    pinned_rule_version=claim.policy_rule_version,
                )
            )
            new_reasoning = dict(latest_run.llm_reasoning_json)
            new_reasoning["rule_version"] = adj_out.rule_version
            new_reasoning["claim_type"] = adj_out.claim_type
            new_reasoning["copay_breakdown"] = adj_out.copay_breakdown
            new_run = AdjudicationRun(
                claim_id=claim.id,
                policy_version=adj_out.policy_version,
                rule_version=adj_out.rule_version,
                decision=adj_out.decision,
                reason=adj_out.reason,
                total_billed=adj_out.total_billed,
                eligible_amount=adj_out.eligible_amount,
                total_deductions=adj_out.total_deductions,
                payable_amount=adj_out.payable_amount,
                policy_clauses=adj_out.policy_clauses,
                copay_breakdown_json=adj_out.copay_breakdown,
                llm_reasoning_json=new_reasoning,
            )
            db.add(new_run)
            db.flush()
            for lr in adj_out.line_results:
                db.add(
                    AdjudicationLineResult(
                        adjudication_run_id=new_run.id,
                        description=lr.description,
                        category=lr.category,
                        billed_amount=lr.billed_amount,
                        eligible_amount_before_limits=lr.eligible_amount_before_limits,
                        non_payable_amount=lr.non_payable_amount,
                        room_rent_proportional_deduction=lr.room_rent_proportional_deduction,
                        sub_limit_deduction=lr.sub_limit_deduction,
                        copay_amount=lr.copay_amount,
                        payable_amount=lr.payable_amount,
                        reason_codes=lr.reason_codes,
                        rule_ids=lr.rule_ids,
                        policy_citations=lr.policy_citations,
                        calculation_trace=lr.calculation_trace,
                    )
                )
            claim.claim_type = adj_out.claim_type
            claim.policy_rule_version = adj_out.rule_version
            claim.payable_amount = adj_out.payable_amount
            claim.proposed_decision = adj_out.decision
            claim.status = "needs_review" if active_signals or adj_out.decision == "query" else "ready"

    db.commit()
    db.refresh(claim)
    return _to_summary(claim)



@router.post("/claims/{claim_id}/decision", response_model=ClaimSummary)
async def submit_officer_decision(
    claim_id: str,
    body: OfficerDecisionRequest,
    actor: Actor = Depends(require_roles(Role.OFFICER, Role.SENIOR_REVIEWER)),
    db: Session = Depends(get_db),
) -> ClaimSummary:
    claim = _tenant_claim(db, claim_id, actor)
    if claim.status in {"queued", "processing"}:
        raise HTTPException(status_code=409, detail="Claim is still processing")
    if claim.status == "failed":
        raise HTTPException(status_code=409, detail="Claim processing failed; reprocess before deciding")

    prior_decision = claim.proposed_decision
    prior_payable = claim.payable_amount
    if body.payable_amount is not None:
        if not body.payable_amount.is_finite() or body.payable_amount < 0:
            raise HTTPException(status_code=400, detail="payable_amount must be a finite non-negative amount")
        new_payable = round_money(body.payable_amount)
    elif body.decision in {"reject", "query"}:
        new_payable = Decimal("0.00")
    else:
        new_payable = round_money(prior_payable) if prior_payable is not None else Decimal("0.00")

    is_override = (body.decision != prior_decision) or (
        prior_payable is not None and abs(new_payable - round_money(prior_payable)) > Decimal("0.01")
    )
    if is_override and actor.role != Role.SENIOR_REVIEWER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Senior reviewer permission is required to override a proposed decision or amount",
        )

    existing_soap = (
        db.query(SoapDelivery)
        .filter(SoapDelivery.claim_id == claim.id)
        .order_by(SoapDelivery.created_at.desc())
        .first()
    )
    replay_soap: SoapDelivery | None = None
    if body.push_to_soap and existing_soap is not None:
        same_submission = (
            existing_soap.decision == body.decision
            and round_money(existing_soap.payable_amount) == new_payable
        )
        if not same_submission:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This claim already has a SOAP delivery record. Reconcile its status or "
                    "reuse the same decision/amount; a different decision cannot be queued as a duplicate."
                ),
            )
        terminal_soap = existing_soap.reference_number or existing_soap.status in {
            "RECORDED",
            "SUBMITTED",
            "ACCEPTED",
            "APPROVED",
            "PARTIAL",
            "REJECTED",
            "QUERY",
            "PROCESSED",
        }
        if terminal_soap:
            # Non-destructive duplicate submission prevention: keep the existing
            # terminal SOAP record/reference and return without queueing another.
            replay_soap = None
        elif existing_soap.status == "failed":
            replay_soap = existing_soap
        else:
            # Pending/retry_scheduled delivery already carries this exact request id.
            replay_soap = None

    adj = (
        db.query(AdjudicationRun)
        .filter(AdjudicationRun.claim_id == claim.id)
        .order_by(AdjudicationRun.created_at.desc())
        .first()
    )
    action = OfficerAction(
        claim_id=claim.id,
        actor_id=actor.user_id,
        actor_role=actor.role.value,
        action=body.decision,
        prior_decision=prior_decision,
        new_decision=body.decision,
        prior_payable=prior_payable,
        new_payable=new_payable,
        is_override=is_override,
        reason=body.reason.strip(),
    )
    db.add(action)

    claim.final_decision = body.decision
    claim.payable_amount = new_payable
    claim.status = "decided"

    record_audit_event(
        db,
        event_type="officer_decision_override" if is_override else "officer_decision",
        actor_id=actor.user_id,
        actor_role=actor.role.value,
        claim_id=claim.id,
        tenant_id=actor.tenant_id,
        payload={
            "prior_decision": prior_decision,
            "new_decision": body.decision,
            "prior_payable": str(prior_payable),
            "new_payable": str(new_payable),
            "reason": body.reason.strip(),
            "is_override": is_override,
            "policy_version": adj.policy_version if adj else None,
            "rule_version": adj.rule_version if adj else None,
        },
    )

    delivery: SoapDelivery | None = None
    if body.push_to_soap:
        if is_override and actor.role != Role.SENIOR_REVIEWER:
            raise HTTPException(status_code=403, detail="Senior reviewer permission required")
        if existing_soap is not None:
            if replay_soap is not None:
                delivery = replay_soap
                delivery.status = "pending"
                delivery.next_retry_at = datetime.now(UTC)
                delivery.last_error = None
                claim.soap_status = "pending"
                record_audit_event(
                    db,
                    event_type="soap_decision_requeued",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    claim_id=claim.id,
                    tenant_id=actor.tenant_id,
                    payload={
                        "delivery_id": delivery.id,
                        "request_id": delivery.request_id,
                        "decision": body.decision,
                    },
                )
            else:
                # Same pending/terminal submission already exists; never mint a
                # new request id or replay a destructive sandbox decision.
                claim.soap_status = existing_soap.status
                if existing_soap.reference_number:
                    claim.soap_reference = existing_soap.reference_number
                record_audit_event(
                    db,
                    event_type="soap_decision_reused_existing",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    claim_id=claim.id,
                    tenant_id=actor.tenant_id,
                    payload={
                        "delivery_id": existing_soap.id,
                        "request_id": existing_soap.request_id,
                        "status": existing_soap.status,
                        "reference_number": existing_soap.reference_number,
                    },
                )
        else:
            delivery = SoapDelivery(
                claim_id=claim.id,
                request_id=f"{claim.claim_number}-{uuid.uuid4().hex[:12]}",
                decision=body.decision,
                payable_amount=new_payable,
                status="pending",
                attempts=0,
                next_retry_at=datetime.now(UTC),
            )
            db.add(delivery)
            db.flush()
            claim.soap_status = "pending"
            record_audit_event(
                db,
                event_type="soap_decision_queued",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                claim_id=claim.id,
                tenant_id=actor.tenant_id,
                payload={"delivery_id": delivery.id, "request_id": delivery.request_id, "decision": body.decision},
            )

    db.commit()
    db.refresh(claim)

    if delivery is not None:
        try:
            enqueue_soap_delivery(delivery.id)
        except QueueUnavailableError:
            row = db.query(SoapDelivery).filter(SoapDelivery.id == delivery.id).first()
            claim_row = db.query(Claim).filter(Claim.id == claim.id).first()
            if row is not None:
                row.status = "failed"
                row.last_error = "SOAP delivery queue unavailable"
                row.next_retry_at = None
            if claim_row is not None:
                claim_row.soap_status = "failed"
            record_audit_event(
                db,
                event_type="soap_delivery_queue_unavailable",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                claim_id=claim.id,
                tenant_id=actor.tenant_id,
                payload={"delivery_id": delivery.id},
            )
            db.commit()
            db.refresh(claim)

    return _to_summary(claim)


@router.get("/claims/{claim_id}/audit")
def get_claim_audit(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[dict]:
    _tenant_claim(db, claim_id, actor)
    events = (
        db.query(AuditEvent)
        .filter(AuditEvent.claim_id == claim_id, AuditEvent.tenant_id == actor.tenant_id)
        .order_by(AuditEvent.created_at.asc())
        .all()
    )
    return [
        {
            "id": e.id,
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


@router.post("/claims/{claim_id}/process")
async def reprocess_claim(
    claim_id: str,
    actor: Actor = Depends(require_roles(Role.OFFICER, Role.SENIOR_REVIEWER)),
    db: Session = Depends(get_db),
) -> dict:
    claim = _tenant_claim(db, claim_id, actor)
    active = (
        db.query(ProcessingJob)
        .filter(
            ProcessingJob.claim_id == claim.id,
            ProcessingJob.status.in_(["queued", "processing", "retry_scheduled"]),
        )
        .order_by(ProcessingJob.created_at.desc())
        .first()
    )
    if active is not None:
        return {"job_id": active.id, "status": active.status, "deduplicated": True}

    job_count = db.query(ProcessingJob).filter(ProcessingJob.claim_id == claim.id).count()
    job = ProcessingJob(
        claim_id=claim.id,
        idempotency_key=f"{claim.id}:reprocess:{job_count + 1}",
        status="queued",
        current_stage="queued",
        max_retries=get_settings().processing_max_retries,
        queued_at=datetime.now(UTC),
    )
    db.add(job)
    claim.status = "queued"
    record_audit_event(
        db,
        event_type="claim_reprocess_requested",
        actor_id=actor.user_id,
        actor_role=actor.role.value,
        claim_id=claim.id,
        tenant_id=actor.tenant_id,
        payload={"job_id": job.id},
    )
    db.commit()
    try:
        enqueue_claim_processing(claim.id, job.id)
    except QueueUnavailableError as exc:
        row = db.query(ProcessingJob).filter(ProcessingJob.id == job.id).first()
        claim_row = db.query(Claim).filter(Claim.id == claim.id).first()
        if row is not None:
            row.status = "failed"
            row.current_stage = "queue_unavailable"
            row.error_message = "Processing queue unavailable"
            row.finished_at = datetime.now(UTC)
        if claim_row is not None:
            claim_row.status = "failed"
        db.commit()
        raise HTTPException(status_code=503, detail="Processing queue unavailable; job was not queued") from exc
    return {"job_id": job.id, "status": "queued"}


@router.get("/jobs/{job_id}")
def get_job_status(
    job_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict:
    row = (
        db.query(ProcessingJob, Claim)
        .join(Claim, ProcessingJob.claim_id == Claim.id)
        .filter(ProcessingJob.id == job_id, Claim.tenant_id == actor.tenant_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Job not found")
    job, _ = row
    return _job_payload(job)


@router.post("/jobs/{job_id}/retry")
async def replay_job(
    job_id: str,
    actor: Actor = Depends(require_roles(Role.OFFICER, Role.SENIOR_REVIEWER)),
    db: Session = Depends(get_db),
) -> dict:
    row = (
        db.query(ProcessingJob, Claim)
        .join(Claim, ProcessingJob.claim_id == Claim.id)
        .filter(ProcessingJob.id == job_id, Claim.tenant_id == actor.tenant_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Job not found")
    job, claim = row
    if job.status in {"queued", "processing", "retry_scheduled"}:
        return _job_payload(job)
    if claim.final_decision is not None:
        raise HTTPException(status_code=409, detail="Claim already decided; replay rejected to preserve decision history")
    job.status = "queued"
    job.current_stage = "queued"
    job.error_message = None
    job.next_attempt_at = None
    job.dead_lettered_at = None
    job.finished_at = None
    job.retry_count = 0
    job.replay_count = int(job.replay_count or 0) + 1
    job.queued_at = datetime.now(UTC)
    claim.status = "queued"
    record_audit_event(
        db,
        event_type="processing_job_replayed",
        actor_id=actor.user_id,
        actor_role=actor.role.value,
        claim_id=claim.id,
        tenant_id=actor.tenant_id,
        payload={"job_id": job.id, "replay_count": job.replay_count},
    )
    db.commit()
    try:
        enqueue_claim_processing(claim.id, job.id)
    except QueueUnavailableError as exc:
        row_job = db.query(ProcessingJob).filter(ProcessingJob.id == job.id).first()
        if row_job is not None:
            row_job.status = "dead_letter"
            row_job.current_stage = "dead_letter"
            row_job.error_message = "Processing queue unavailable during replay"
            row_job.dead_lettered_at = datetime.now(UTC)
        claim_row = db.query(Claim).filter(Claim.id == claim.id).first()
        if claim_row is not None:
            claim_row.status = "failed"
        db.commit()
        raise HTTPException(status_code=503, detail="Processing queue unavailable; replay not queued") from exc
    return _job_payload(job)
