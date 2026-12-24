from datetime import date
from decimal import Decimal
import logging

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.claims import (
    AdjudicationLineResult,
    AdjudicationRun,
    Claim,
    Document,
    DocumentPage,
    ExtractedField,
    FraudSignal,
    LineItem,
    ProcessingJob,
)
from app.services.adjudication.engine import (
    AdjudicationInput,
    LineItemInput,
    adjudicate_claim,
)
from app.services.audit import record_audit_event
from app.services.classification.v2_classifier import classify_page_image_v2
from app.services.core_adapter.soap_client import SoapPolicyInfo, StarrSoapClient
from app.services.fraud.detector import run_fraud_checks
from app.services.ingestion.pipeline import (
    classify_page_text,
    parse_iso_date,
    parse_structured_from_text,
    render_file_to_pages,
    run_ocr_on_page,
)
from app.services.policies.loader import ensure_policies_loaded
from app.services.reasoning.clause_interpreter import interpret_policy_clauses
from app.services.storage import StorageService

logger = logging.getLogger(__name__)


async def process_claim_pipeline(claim_id: str, job_id: str) -> None:
    db: Session = SessionLocal()
    storage = StorageService()
    try:
        ensure_policies_loaded(db)
        claim = db.query(Claim).filter(Claim.id == claim_id).first()
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        if not claim or not job:
            return

        job.status = "processing"
        job.current_stage = "ocr_and_classification"
        claim.status = "processing"
        db.commit()

        docs = db.query(Document).filter(Document.claim_id == claim.id).all()
        all_texts: list[str] = []
        patient_names: list[tuple[str, str]] = []
        ages: list[tuple[str, int]] = []
        bill_parsed: dict = {}
        discharge_parsed: dict = {}
        doc_hashes: list[str] = []

        # Clear prior derived artifacts on reprocess
        db.query(ExtractedField).filter(ExtractedField.claim_id == claim.id).delete()
        db.query(LineItem).filter(LineItem.claim_id == claim.id).delete()
        db.query(FraudSignal).filter(FraudSignal.claim_id == claim.id).delete()
        db.flush()

        for doc in docs:
            doc_hashes.append(doc.sha256)
            raw_bytes = storage.get_bytes(doc.storage_key)
            page_images = render_file_to_pages(doc.filename, raw_bytes)
            db.query(DocumentPage).filter(DocumentPage.document_id == doc.id).delete()
            for p_idx, png_bytes in enumerate(page_images, start=1):
                page_key = f"claims/{claim.id}/pages/{doc.id}_p{p_idx}.png"
                storage.put_bytes(page_key, png_bytes, "image/png")
                ocr_text, blocks, method = run_ocr_on_page(png_bytes)
                v2_pred = classify_page_image_v2(png_bytes)
                if v2_pred is not None:
                    cls_label, cls_conf, _, _ = v2_pred
                    if cls_conf < 0.70 and ocr_text:
                        txt_label, txt_conf = classify_page_text(ocr_text)
                        if txt_conf > cls_conf:
                            cls_label, cls_conf = txt_label, txt_conf
                else:
                    cls_label, cls_conf = classify_page_text(ocr_text)
                page_row = DocumentPage(
                    document_id=doc.id,
                    page_number=p_idx,
                    image_storage_key=page_key,
                    classification=cls_label,
                    classification_confidence=cls_conf,
                    raw_ocr_text=ocr_text,
                    ocr_blocks_json=blocks,
                )
                db.add(page_row)
                if ocr_text:
                    all_texts.append(ocr_text)
                    parsed = parse_structured_from_text(ocr_text)
                    if parsed.get("patient_name"):
                        patient_names.append((f"{doc.filename}:p{p_idx}", parsed["patient_name"]))
                    if parsed.get("age") is not None:
                        ages.append((f"{doc.filename}:p{p_idx}", parsed["age"]))
                    if cls_label == "bill" or parsed.get("line_items"):
                        bill_parsed = parsed
                        for li in parsed.get("line_items", []):
                            db.add(
                                LineItem(
                                    claim_id=claim.id,
                                    description=li.description,
                                    category=li.category,
                                    amount=li.billed_amount,
                                    document_id=doc.id,
                                    page_number=p_idx,
                                )
                            )
                    if cls_label == "discharge" or parsed.get("diagnosis"):
                        discharge_parsed = parsed

        job.current_stage = "soap_policy_lookup"
        db.commit()

        policy_info: SoapPolicyInfo | None = None
        settings = get_settings()
        if settings.soap_wsdl_url:
            try:
                soap_client = StarrSoapClient()
                policy_info = await soap_client.get_policy(claim.policy_number)
                if policy_info.member_name:
                    patient_names.append(("soap_core", policy_info.member_name))
                if policy_info.age:
                    ages.append(("soap_core", policy_info.age))
            except Exception as exc:
                logger.warning("SOAP GetPolicy failed for %s: %s", claim.policy_number, exc)

        patient_name = (
            bill_parsed.get("patient_name")
            or discharge_parsed.get("patient_name")
            or claim.patient_name
            or (policy_info.member_name if policy_info else None)
        )
        admission_str = bill_parsed.get("admission_date") or discharge_parsed.get("admission_date") or claim.admission_date
        discharge_str = bill_parsed.get("discharge_date") or discharge_parsed.get("discharge_date") or claim.discharge_date
        diagnosis = discharge_parsed.get("diagnosis") or bill_parsed.get("diagnosis") or claim.diagnosis
        stated_total = bill_parsed.get("total_billed")
        if stated_total is None and claim.total_billed is not None:
            stated_total = Decimal(str(claim.total_billed))
        line_items: list[LineItemInput] = bill_parsed.get("line_items", [])
        line_sum = sum((li.billed_amount for li in line_items), Decimal("0.00"))
        if stated_total is None and line_sum > Decimal("0.00"):
            stated_total = line_sum
        if not line_items and stated_total is not None and stated_total > Decimal("0.00"):
            line_items = [
                LineItemInput(
                    description="Hospitalisation charges (submitted total)",
                    category="other",
                    billed_amount=stated_total,
                )
            ]

        for fname, fval in [
            ("patient_name", patient_name),
            ("admission_date", admission_str),
            ("discharge_date", discharge_str),
            ("diagnosis", diagnosis),
            ("total_billed", str(stated_total) if stated_total is not None else None),
        ]:
            db.add(
                ExtractedField(
                    claim_id=claim.id,
                    field_name=fname,
                    field_value=fval,
                    confidence=0.9 if fval else 0.0,
                    extraction_method="ocr_parser",
                )
            )

        job.current_stage = "fraud_checks"
        db.commit()

        existing_hashes = {
            d.sha256: d.claim_id
            for d in db.query(Document).filter(Document.claim_id != claim.id).all()
        }
        bill_fp = None
        if bill_parsed.get("bill_no") and stated_total is not None:
            bill_fp = f"{bill_parsed['bill_no']}:{stated_total}"

        fraud_candidates = run_fraud_checks(
            claim_id=claim.id,
            admission_date=parse_iso_date(admission_str),
            discharge_date=parse_iso_date(discharge_str),
            stated_total=stated_total,
            line_item_sum=line_sum,
            patient_names=patient_names,
            ages=ages,
            bill_fingerprint=bill_fp,
            existing_fingerprints={},
            doc_hashes=doc_hashes,
            existing_doc_hashes=existing_hashes,
        )
        for sig in fraud_candidates:
            db.add(
                FraudSignal(
                    claim_id=claim.id,
                    signal_type=sig.signal_type,
                    severity=sig.severity,
                    confidence=sig.confidence,
                    detection_method=sig.detection_method,
                    explanation=sig.explanation,
                    evidence_json=sig.evidence_json,
                )
            )

        job.current_stage = "adjudication"
        db.commit()

        plan_code = (policy_info.plan if policy_info else claim.plan_code or "SMART").upper()
        claim.plan_code = plan_code
        sum_insured = policy_info.sum_insured if policy_info else Decimal("500000")
        member_age = policy_info.age if policy_info else (ages[0][1] if ages else None)
        first_start = parse_iso_date(policy_info.first_policy_start_date) if policy_info else None

        adj_input = AdjudicationInput(
            plan_code=plan_code,
            sum_insured=sum_insured,
            member_age_at_admission=member_age,
            first_policy_start_date=first_start,
            admission_date=parse_iso_date(admission_str),
            discharge_date=parse_iso_date(discharge_str),
            diagnosis=diagnosis,
            claim_type=claim.claim_type,
            room_rate_per_day=bill_parsed.get("room_rate_per_day"),
            room_days=bill_parsed.get("room_days"),
            is_icu_stay=bool(bill_parsed.get("is_icu_stay", False)),
            line_items=line_items,
            has_blocking_fraud_or_conflict=len(fraud_candidates) > 0,
            blocking_reasons=[s.explanation for s in fraud_candidates],
        )
        adj_out = adjudicate_claim(adj_input)
        reasoning = interpret_policy_clauses(
            db,
            plan_code=plan_code,
            clause_ids=adj_out.policy_clauses,
            diagnosis=diagnosis,
        )

        adj_run = AdjudicationRun(
            claim_id=claim.id,
            decision=adj_out.decision,
            reason=adj_out.reason,
            total_billed=adj_out.total_billed,
            eligible_amount=adj_out.eligible_amount,
            total_deductions=adj_out.total_deductions,
            payable_amount=adj_out.payable_amount,
            policy_clauses=adj_out.policy_clauses,
            llm_reasoning_json=reasoning.model_dump(),
        )
        db.add(adj_run)
        db.flush()

        for lr in adj_out.line_results:
            db.add(
                AdjudicationLineResult(
                    adjudication_run_id=adj_run.id,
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

        claim.patient_name = patient_name
        claim.admission_date = admission_str
        claim.discharge_date = discharge_str
        claim.diagnosis = diagnosis
        claim.total_billed = stated_total if stated_total is not None else adj_out.total_billed
        claim.payable_amount = adj_out.payable_amount
        claim.proposed_decision = adj_out.decision
        claim.risk_level = "high" if fraud_candidates else "low"
        claim.status = "needs_review" if fraud_candidates or adj_out.decision == "query" else "ready"

        job.status = "ready"
        job.current_stage = "completed"
        record_audit_event(
            db,
            event_type="claim_processed",
            actor_id="system-worker",
            actor_role="system",
            claim_id=claim.id,
            tenant_id=claim.tenant_id,
            payload={
                "decision": adj_out.decision,
                "payable_amount": str(adj_out.payable_amount),
                "fraud_signals": [s.signal_type for s in fraud_candidates],
            },
        )
        db.commit()
    except Exception as exc:
        logger.exception("Processing failed for claim %s", claim_id)
        db.rollback()
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        claim = db.query(Claim).filter(Claim.id == claim_id).first()
        if job:
            job.status = "failed"
            job.error_message = str(exc)
        if claim:
            claim.status = "failed"
        db.commit()
    finally:
        db.close()
