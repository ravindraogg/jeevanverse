from decimal import Decimal
import hashlib
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.security import Actor, Role, get_current_actor, require_roles
from app.db.session import get_db
from app.models.claims import (
    AdjudicationRun,
    AuditEvent,
    Claim,
    Document,
    DocumentPage,
    ExtractedField,
    FraudSignal,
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
    OfficerDecisionRequest,
)
from app.services.audit import record_audit_event
from app.services.core_adapter.soap_client import StarrSoapClient
from app.services.storage import StorageService
from app.workers.celery_app import enqueue_claim_processing

router = APIRouter(prefix="/api", tags=["claims"])

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def _to_summary(c: Claim) -> ClaimSummary:
    return ClaimSummary(
        id=c.id,
        claim_number=c.claim_number,
        policy_number=c.policy_number,
        plan_code=c.plan_code,
        claim_type=c.claim_type,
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
    files: list[UploadFile] = File(...),
    actor: Actor = Depends(require_roles(Role.OFFICER, Role.SENIOR_REVIEWER, Role.OPS_MANAGER)),
    db: Session = Depends(get_db),
) -> ClaimSummary:
    if not files:
        raise HTTPException(status_code=400, detail="At least one claim file is required.")

    parsed_billed: Decimal | None = None
    if total_billed and total_billed.strip():
        try:
            parsed_billed = Decimal(total_billed.strip())
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid total_billed amount.") from exc

    cnum = claim_number.strip() if (claim_number and claim_number.strip()) else f"CLM-{uuid.uuid4().hex[:8].upper()}"
    claim = Claim(
        claim_number=cnum,
        tenant_id=actor.tenant_id,
        policy_number=policy_number.strip(),
        claim_type=claim_type.strip(),
        patient_name=patient_name.strip() if (patient_name and patient_name.strip()) else None,
        admission_date=admission_date.strip() if (admission_date and admission_date.strip()) else None,
        discharge_date=discharge_date.strip() if (discharge_date and discharge_date.strip()) else None,
        diagnosis=diagnosis.strip() if (diagnosis and diagnosis.strip()) else None,
        total_billed=parsed_billed,
        status="queued",
    )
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
                )
            )

    storage = StorageService()
    for uf in files:
        fname = uf.filename or "upload.bin"
        ext = "." + fname.rsplit(".", 1)[-1].lower() if "." in fname else ""
        if ext not in ALLOWED_EXTENSIONS:
            raise HTTPException(status_code=400, detail=f"Unsupported file type: {fname}")
        content = await uf.read()
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=400, detail=f"File too large: {fname}")
        sha = hashlib.sha256(content).hexdigest()
        key = f"claims/{claim.id}/raw/{uuid.uuid4().hex}_{fname}"
        storage.put_bytes(key, content, uf.content_type or "application/octet-stream")
        db.add(
            Document(
                claim_id=claim.id,
                filename=fname,
                content_type=uf.content_type or "application/octet-stream",
                size_bytes=len(content),
                sha256=sha,
                storage_key=key,
            )
        )

    job = ProcessingJob(
        claim_id=claim.id,
        idempotency_key=f"{claim.id}:{uuid.uuid4().hex}",
        status="queued",
        current_stage="queued",
    )
    db.add(job)
    record_audit_event(
        db,
        event_type="claim_created",
        actor_id=actor.user_id,
        actor_role=actor.role,
        claim_id=claim.id,
        tenant_id=actor.tenant_id,
        payload={"policy_number": policy_number, "file_count": len(files)},
    )
    db.commit()
    db.refresh(claim)

    enqueue_claim_processing(claim.id, job.id)
    return _to_summary(claim)


@router.get("/claims", response_model=ClaimListResponse)
def list_claims(
    status_filter: str | None = Query(None, alias="status"),
    search: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> ClaimListResponse:
    q = db.query(Claim).filter(Claim.tenant_id == actor.tenant_id)
    if status_filter:
        q = q.filter(Claim.status == status_filter)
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


@router.get("/claims/{claim_id}", response_model=ClaimSummary)
def get_claim(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> ClaimSummary:
    claim = db.query(Claim).filter(Claim.id == claim_id, Claim.tenant_id == actor.tenant_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
    return _to_summary(claim)


@router.get("/claims/{claim_id}/documents", response_model=list[DocumentOut])
def get_claim_documents(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[DocumentOut]:
    claim = db.query(Claim).filter(Claim.id == claim_id, Claim.tenant_id == actor.tenant_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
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
    data = StorageService().get_bytes(page.image_storage_key)
    return Response(content=data, media_type="image/png")


@router.get("/claims/{claim_id}/fields", response_model=list[ExtractedFieldOut])
def get_extracted_fields(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[ExtractedFieldOut]:
    claim = db.query(Claim).filter(Claim.id == claim_id, Claim.tenant_id == actor.tenant_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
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
            conflict_flag=f.conflict_flag,
        )
        for f in claim.extracted_fields
    ]


@router.get("/claims/{claim_id}/fraud", response_model=list[FraudSignalOut])
def get_fraud_signals(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[FraudSignalOut]:
    claim = db.query(Claim).filter(Claim.id == claim_id, Claim.tenant_id == actor.tenant_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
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
        )
        for s in claim.fraud_signals
    ]


@router.get("/claims/{claim_id}/adjudication", response_model=AdjudicationOut | None)
def get_adjudication(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> AdjudicationOut | None:
    claim = db.query(Claim).filter(Claim.id == claim_id, Claim.tenant_id == actor.tenant_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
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


@router.post("/claims/{claim_id}/decision", response_model=ClaimSummary)
async def submit_officer_decision(
    claim_id: str,
    body: OfficerDecisionRequest,
    actor: Actor = Depends(require_roles(Role.OFFICER, Role.SENIOR_REVIEWER)),
    db: Session = Depends(get_db),
) -> ClaimSummary:
    claim = db.query(Claim).filter(Claim.id == claim_id, Claim.tenant_id == actor.tenant_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")

    prior_decision = claim.proposed_decision
    prior_payable = claim.payable_amount
    new_payable = body.payable_amount if body.payable_amount is not None else (prior_payable or Decimal("0.00"))
    is_override = (body.decision != prior_decision) or (
        prior_payable is not None and abs(new_payable - prior_payable) > Decimal("0.01")
    )

    action = OfficerAction(
        claim_id=claim.id,
        actor_id=actor.user_id,
        actor_role=actor.role,
        action=body.decision,
        prior_decision=prior_decision,
        new_decision=body.decision,
        prior_payable=prior_payable,
        new_payable=new_payable,
        is_override=is_override,
        reason=body.reason,
    )
    db.add(action)

    claim.final_decision = body.decision
    claim.payable_amount = new_payable
    claim.status = "decided"

    record_audit_event(
        db,
        event_type="officer_decision_override" if is_override else "officer_decision",
        actor_id=actor.user_id,
        actor_role=actor.role,
        claim_id=claim.id,
        tenant_id=actor.tenant_id,
        payload={
            "prior_decision": prior_decision,
            "new_decision": body.decision,
            "prior_payable": str(prior_payable),
            "new_payable": str(new_payable),
            "reason": body.reason,
        },
    )

    if body.push_to_soap:
        req_id = f"{claim.claim_number}-{uuid.uuid4().hex[:8]}"
        delivery = SoapDelivery(
            claim_id=claim.id,
            request_id=req_id,
            decision=body.decision,
            payable_amount=new_payable,
            status="pending",
            attempts=1,
        )
        db.add(delivery)
        try:
            res = await StarrSoapClient().submit_claim_decision(
                claim_id=claim.claim_number,
                decision=body.decision,
                payable_amount=new_payable,
                remarks=body.reason,
                request_id=req_id,
            )
            delivery.status = res.status
            delivery.reference_number = res.reference_number
            claim.soap_status = res.status
            claim.soap_reference = res.reference_number
        except Exception as exc:
            delivery.status = "failed"
            delivery.last_error = str(exc)
            claim.soap_status = "failed"

    db.commit()
    db.refresh(claim)
    return _to_summary(claim)


@router.get("/claims/{claim_id}/audit")
def get_claim_audit(
    claim_id: str,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[dict]:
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
            "created_at": e.created_at.isoformat(),
        }
        for e in events
    ]


@router.post("/claims/{claim_id}/process")
def reprocess_claim(
    claim_id: str,
    actor: Actor = Depends(require_roles(Role.OFFICER, Role.SENIOR_REVIEWER)),
    db: Session = Depends(get_db),
) -> dict:
    claim = db.query(Claim).filter(Claim.id == claim_id, Claim.tenant_id == actor.tenant_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
    job = ProcessingJob(
        claim_id=claim.id,
        idempotency_key=f"{claim.id}:{uuid.uuid4().hex}",
        status="queued",
        current_stage="queued",
    )
    db.add(job)
    db.commit()
    enqueue_claim_processing(claim.id, job.id)
    return {"job_id": job.id, "status": "queued"}


@router.get("/jobs/{job_id}")
def get_job_status(job_id: str, db: Session = Depends(get_db)) -> dict:
    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "id": job.id,
        "claim_id": job.claim_id,
        "status": job.status,
        "current_stage": job.current_stage,
        "error_message": job.error_message,
        "retry_count": job.retry_count,
    }
