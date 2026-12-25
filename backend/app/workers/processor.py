from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import logging
import random
import time
import uuid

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
    ZERO,
    AdjudicationInput,
    LineItemInput,
    adjudicate_claim,
    classify_line_category,
)
from app.services.audit import record_audit_event
from app.services.classification.v2_classifier import classify_page_image_v2
from app.services.core_adapter.soap_client import SoapPolicyInfo, StarrSoapClient
from app.services.fraud.detector import FraudSignalCandidate, find_near_duplicates, run_fraud_checks
from app.services.ingestion.pipeline import (
    classify_page_text,
    extract_pdf_text_blocks,
    parse_iso_date,
    parse_structured_from_text,
    render_file_to_pages,
    run_ocr_on_page,
)
from app.services.ingestion.validation import InvalidDocumentError
from app.services.policies.loader import ensure_policies_loaded
from app.services.reasoning.clause_interpreter import interpret_policy_clauses
from app.services.storage import StorageError, StorageService

logger = logging.getLogger(__name__)


class NonRetryableProcessingError(RuntimeError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _sanitized_error(exc: Exception) -> str:
    if isinstance(exc, InvalidDocumentError):
        return f"Invalid document: {exc}"
    code = getattr(exc, "code", None)
    if code:
        return f"{type(exc).__name__}({code})"
    return f"{type(exc).__name__} during claim processing"[:500]


def _stage_complete(db: Session, job: ProcessingJob, stage: str, started: float) -> None:
    elapsed = round(time.monotonic() - started, 3)
    timings = dict(job.stage_timings_json or {})
    timings[stage] = round(float(timings.get(stage, 0.0)) + elapsed, 3)
    job.stage_timings_json = timings
    job.last_heartbeat_at = _now()
    db.commit()


def _clean_text(value: str) -> str:
    return " ".join(value.lower().replace(",", "").split())


def _locate_block(blocks: list[dict], value: object) -> tuple[int | None, list | None, float | None]:
    target = _clean_text(str(value))
    if not target:
        return None, None, None
    for idx, block in enumerate(blocks or []):
        text = _clean_text(str(block.get("text", "")))
        if not text:
            continue
        if target in text or (len(target) >= 3 and text in target):
            bbox = block.get("bbox")
            if isinstance(bbox, list) and len(bbox) == 4:
                try:
                    bbox = [float(x) for x in bbox]
                except (TypeError, ValueError):
                    bbox = None
            else:
                bbox = None
            confidence = block.get("confidence")
            return idx, bbox, float(confidence) if isinstance(confidence, (int, float)) else None
    return None, None, None


def _page_source(
    page_info: dict,
    value: object,
    *,
    base_confidence: float = 0.9,
) -> dict:
    block_index, bbox, block_conf = _locate_block(page_info.get("blocks", []), value)
    return {
        "value": str(value),
        "document_id": page_info["doc"].id,
        "filename": page_info["doc"].filename,
        "page_number": page_info["page_number"],
        "ocr_block_index": block_index,
        "bbox_json": bbox,
        "confidence": block_conf if block_conf is not None else base_confidence,
        "extraction_method": page_info.get("method") or "ocr_parser",
    }


def _select_field(
    field: str,
    parsed_pages: list[dict],
    class_priority: list[str],
) -> dict | None:
    for cls in class_priority:
        for page_info in parsed_pages:
            if page_info["classification"] != cls:
                continue
            val = page_info["parsed"].get(field)
            if val is not None and str(val).strip() != "":
                return _page_source(page_info, val)
    for page_info in parsed_pages:
        val = page_info["parsed"].get(field)
        if val is not None and str(val).strip() != "":
            return _page_source(page_info, val)
    return None


def _enrich_fraud_evidence(
    candidate: FraudSignalCandidate,
    *,
    claim: Claim,
    parsed_pages: list[dict],
    docs: list[Document],
    bill_fp: str | None,
) -> dict:
    evidence = dict(candidate.evidence_json or {})
    evidence.setdefault("claim_id", claim.id)
    evidence.setdefault("detector_version", "fraud-rules-2026.1")
    evidence.setdefault(
        "evidence_documents",
        [
            {
                "document_id": d.id,
                "filename": d.filename,
                "pages": max(1, len(d.pages)),
            }
            for d in docs
        ],
    )
    if candidate.signal_type == "duplicate_bill":
        if "sha256" in evidence:
            for d in docs:
                if d.sha256 == evidence.get("sha256"):
                    evidence["document_id"] = d.id
                    evidence["filename"] = d.filename
                    break
        elif bill_fp:
            evidence["bill_fingerprint"] = bill_fp
            bill_pages = [p for p in parsed_pages if p["classification"] == "bill"]
            if bill_pages:
                evidence["document_id"] = bill_pages[0]["doc"].id
                evidence["filename"] = bill_pages[0]["doc"].filename
                evidence["page_number"] = bill_pages[0]["page_number"]
    elif candidate.signal_type in {"name_age_mismatch", "impossible_dates", "total_mismatch"}:
        target_pages = (
            [p for p in parsed_pages if p["classification"] == "discharge"]
            or [p for p in parsed_pages if p["classification"] == "bill"]
            or parsed_pages
        )
        if target_pages:
            evidence.setdefault("document_id", target_pages[0]["doc"].id)
            evidence.setdefault("filename", target_pages[0]["doc"].filename)
            evidence.setdefault("page_number", target_pages[0]["page_number"])
    return evidence


async def process_claim_pipeline(claim_id: str, job_id: str) -> None:
    db: Session = SessionLocal()
    storage: StorageService | None = None
    job: ProcessingJob | None = None
    claim: Claim | None = None
    settings = get_settings()
    try:
        ensure_policies_loaded(db)
        claim = db.query(Claim).filter(Claim.id == claim_id).first()
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        if not claim or not job:
            return

        # Idempotent completion and duplicate-delivery suppression.
        if job.status == "ready":
            return
        now = _now()
        if (
            job.status == "processing"
            and job.last_heartbeat_at is not None
            and job.last_heartbeat_at.tzinfo is None
            and (now.replace(tzinfo=None) - job.last_heartbeat_at).total_seconds() < settings.processing_stale_seconds
        ):
            return
        if (
            job.status == "processing"
            and job.last_heartbeat_at is not None
            and job.last_heartbeat_at.tzinfo is not None
            and (now - job.last_heartbeat_at).total_seconds() < settings.processing_stale_seconds
        ):
            return
        if job.started_at is None:
            job.started_at = now
        job.status = "processing"
        job.current_stage = "ocr_and_classification"
        job.last_heartbeat_at = now
        job.error_message = None
        job.next_attempt_at = None
        claim.status = "processing"
        db.commit()
        if job.max_retries is None or job.max_retries <= 0:
            job.max_retries = settings.processing_max_retries
        storage = StorageService()
        extraction_run_id = str(uuid.uuid4())
        stage_start = time.monotonic()

        docs = (
            db.query(Document)
            .filter(Document.claim_id == claim.id)
            .order_by(Document.created_at.asc())
            .all()
        )
        all_texts: list[str] = []
        patient_names: list[tuple[str, str]] = []
        ages: list[tuple[str, int]] = []
        doc_hashes: list[str] = []
        parsed_pages: list[dict] = []
        line_items: list[LineItemInput] = []
        line_item_sources: list[dict] = []
        classification_versions: set[str] = set()

        # Clear derived extraction artifacts; never delete audit events or
        # prior fraud-signal review history.
        db.query(ExtractedField).filter(ExtractedField.claim_id == claim.id).delete()
        db.query(LineItem).filter(LineItem.claim_id == claim.id).delete()
        db.flush()

        for doc in docs:
            doc_hashes.append(doc.sha256)
            raw_bytes = storage.get_bytes(doc.storage_key)
            pdf_blocks_by_page: list[list[dict]] = []
            is_pdf = doc.filename.lower().endswith(".pdf") or raw_bytes[:4] == b"%PDF"
            if is_pdf:
                pdf_blocks_by_page = extract_pdf_text_blocks(raw_bytes)
            page_images = render_file_to_pages(doc.filename, raw_bytes)
            db.query(DocumentPage).filter(DocumentPage.document_id == doc.id).delete()
            for p_idx, png_bytes in enumerate(page_images, start=1):
                page_key = f"claims/{claim.id}/pages/{doc.id}_p{p_idx}.png"
                storage.put_bytes(page_key, png_bytes, "image/png")
                ocr_text, ocr_blocks, method = run_ocr_on_page(png_bytes)
                pdf_blocks = pdf_blocks_by_page[p_idx - 1] if p_idx - 1 < len(pdf_blocks_by_page) else []
                if not ocr_text and pdf_blocks:
                    ocr_text = "\n".join(str(b.get("text", "")) for b in pdf_blocks if b.get("text"))
                    method = "pdf_text"
                evidence_blocks = ocr_blocks if ocr_blocks else pdf_blocks
                v2_pred = classify_page_image_v2(png_bytes)
                if v2_pred is not None:
                    cls_label, cls_conf, _, model_version = v2_pred
                    classification_versions.add(str(model_version))
                    if cls_conf < 0.70 and ocr_text:
                        txt_label, txt_conf = classify_page_text(ocr_text)
                        if txt_conf > cls_conf:
                            cls_label, cls_conf = txt_label, txt_conf
                else:
                    cls_label, cls_conf = classify_page_text(ocr_text)
                    classification_versions.add("ocr_keyword_fallback")
                page_row = DocumentPage(
                    document_id=doc.id,
                    page_number=p_idx,
                    image_storage_key=page_key,
                    classification=cls_label,
                    classification_confidence=cls_conf,
                    raw_ocr_text=ocr_text,
                    ocr_blocks_json=evidence_blocks,
                )
                db.add(page_row)
                if ocr_text:
                    all_texts.append(ocr_text)
                    parsed = parse_structured_from_text(ocr_text)
                    page_info = {
                        "doc": doc,
                        "page_number": p_idx,
                        "classification": cls_label,
                        "parsed": parsed,
                        "blocks": evidence_blocks,
                        "method": method,
                    }
                    parsed_pages.append(page_info)
                    if parsed.get("patient_name"):
                        patient_names.append((f"{doc.filename}:p{p_idx}", parsed["patient_name"]))
                    if parsed.get("age") is not None:
                        ages.append((f"{doc.filename}:p{p_idx}", parsed["age"]))
                    for li in parsed.get("line_items", []):
                        line_items.append(li)
                        amount_block, amount_bbox, _ = _locate_block(evidence_blocks, li.billed_amount)
                        _ = amount_block
                        line_item_sources.append(
                            {
                                "document_id": doc.id,
                                "page_number": p_idx,
                                "bbox_json": amount_bbox,
                            }
                        )

        _stage_complete(db, job, "ocr_and_classification", stage_start)

        # ---- SOAP policy lookup ----------------------------------------
        stage_start = time.monotonic()
        job.current_stage = "soap_policy_lookup"
        db.commit()
        policy_info: SoapPolicyInfo | None = None
        policy_lookup_error: str | None = None
        if settings.soap_wsdl_url:
            try:
                soap_client = StarrSoapClient()
                policy_info = await soap_client.get_policy(claim.policy_number)
                if policy_info.member_name:
                    patient_names.append(("soap_core", policy_info.member_name))
                if policy_info.age:
                    ages.append(("soap_core", policy_info.age))
            except Exception as exc:
                code = getattr(exc, "code", type(exc).__name__)
                policy_lookup_error = f"SOAP policy lookup failed ({code})"
                logger.warning(
                    "SOAP GetPolicy failed for claim %s: %s",
                    claim.id,
                    code,
                )
                record_audit_event(
                    db,
                    event_type="soap_policy_lookup_failed",
                    actor_id="system-worker",
                    actor_role="system",
                    claim_id=claim.id,
                    tenant_id=claim.tenant_id,
                    payload={"error_code": str(code), "policy_number": claim.policy_number},
                )
        else:
            policy_lookup_error = "SOAP policy lookup not configured"
        _stage_complete(db, job, "soap_policy_lookup", stage_start)

        # ---- Evidence-aware field selection ----------------------------
        patient_field = _select_field("patient_name", parsed_pages, ["bill", "discharge", "id", "prescription", "other"])
        admission_field = _select_field("admission_date", parsed_pages, ["bill", "discharge", "id", "prescription", "other"])
        discharge_field = _select_field("discharge_date", parsed_pages, ["bill", "discharge", "id", "prescription", "other"])
        diagnosis_field = _select_field("diagnosis", parsed_pages, ["discharge", "bill", "prescription", "other", "id"])
        total_field = _select_field("total_billed", parsed_pages, ["bill", "other", "discharge", "id", "prescription"])

        def fallback_source(value: object, method: str, confidence: float = 1.0) -> dict:
            return {
                "value": str(value),
                "document_id": None,
                "filename": None,
                "page_number": None,
                "ocr_block_index": None,
                "bbox_json": None,
                "confidence": confidence,
                "extraction_method": method,
            }

        if patient_field is None:
            if claim.patient_name:
                patient_field = fallback_source(claim.patient_name, "officer_intake")
            elif policy_info and policy_info.member_name:
                patient_field = fallback_source(policy_info.member_name, "soap_policy")
        if admission_field is None and claim.admission_date:
            admission_field = fallback_source(claim.admission_date, "officer_intake")
        if discharge_field is None and claim.discharge_date:
            discharge_field = fallback_source(claim.discharge_date, "officer_intake")
        if diagnosis_field is None and claim.diagnosis:
            diagnosis_field = fallback_source(claim.diagnosis, "officer_intake")
        if total_field is None and claim.total_billed is not None:
            total_field = fallback_source(claim.total_billed, "officer_intake")

        patient_name = patient_field["value"] if patient_field else None
        admission_str = admission_field["value"] if admission_field else None
        discharge_str = discharge_field["value"] if discharge_field else None
        diagnosis = diagnosis_field["value"] if diagnosis_field else None
        stated_total: Decimal | None = None
        if total_field and total_field.get("value") not in (None, ""):
            try:
                stated_total = Decimal(str(total_field["value"]).replace(",", ""))
            except InvalidOperation:
                stated_total = None

        # Add intake identity as a cross-check source when present.
        if claim.patient_name:
            patient_names.append(("officer_intake", claim.patient_name))

        # Room/bill metadata from parsed bill pages.
        bill_pages = [p for p in parsed_pages if p["classification"] == "bill"]
        bill_no = next((p["parsed"].get("bill_no") for p in bill_pages if p["parsed"].get("bill_no")), None)
        room_rate = next(
            (p["parsed"].get("room_rate_per_day") for p in bill_pages if p["parsed"].get("room_rate_per_day") is not None),
            None,
        )
        room_days = next(
            (p["parsed"].get("room_days") for p in bill_pages if p["parsed"].get("room_days") is not None),
            None,
        )
        is_icu = any(bool(p["parsed"].get("is_icu_stay")) for p in bill_pages)

        line_sum = sum((li.billed_amount for li in line_items), ZERO)
        if stated_total is None and line_sum > ZERO:
            stated_total = line_sum
        if not line_items and stated_total is not None and stated_total > ZERO:
            fallback_li = LineItemInput(
                description="Hospitalisation charges (submitted total)",
                category="other",
                billed_amount=stated_total,
            )
            line_items.append(fallback_li)
            line_item_sources.append(
                {
                    "document_id": total_field.get("document_id") if total_field else None,
                    "page_number": total_field.get("page_number") if total_field else None,
                    "bbox_json": total_field.get("bbox_json") if total_field else None,
                }
            )

        for li, src in zip(line_items, line_item_sources):
            db.add(
                LineItem(
                    claim_id=claim.id,
                    description=li.description,
                    category=li.category or classify_line_category(li.description),
                    amount=li.billed_amount,
                    document_id=src.get("document_id"),
                    page_number=src.get("page_number"),
                    bbox_json=src.get("bbox_json"),
                )
            )

        for fname, src in [
            ("patient_name", patient_field),
            ("admission_date", admission_field),
            ("discharge_date", discharge_field),
            ("diagnosis", diagnosis_field),
            ("total_billed", total_field),
        ]:
            if src is not None:
                db.add(
                    ExtractedField(
                        claim_id=claim.id,
                        field_name=fname,
                        field_value=str(src.get("value")) if src.get("value") is not None else None,
                        confidence=float(src.get("confidence", 0.0)),
                        extraction_method=str(src.get("extraction_method") or "unavailable"),
                        document_id=src.get("document_id"),
                        page_number=src.get("page_number"),
                        bbox_json=src.get("bbox_json"),
                        ocr_block_index=src.get("ocr_block_index"),
                    )
                )
            else:
                db.add(
                    ExtractedField(
                        claim_id=claim.id,
                        field_name=fname,
                        field_value=None,
                        confidence=0.0,
                        extraction_method="unavailable",
                    )
                )

        # ---- Fraud checks ---------------------------------------------
        stage_start = time.monotonic()
        job.current_stage = "fraud_checks"
        db.commit()
        existing_hashes = {
            d.sha256: d.claim_id
            for d in db.query(Document)
            .join(Claim, Document.claim_id == Claim.id)
            .filter(Claim.tenant_id == claim.tenant_id, Claim.id != claim.id)
            .all()
        }
        existing_fingerprints = {
            fp: cid
            for cid, fp in db.query(Claim.id, Claim.bill_fingerprint)
            .filter(
                Claim.tenant_id == claim.tenant_id,
                Claim.id != claim.id,
                Claim.bill_fingerprint.isnot(None),
            )
            .all()
        }
        bill_fp = f"{bill_no}:{stated_total}" if bill_no and stated_total is not None else None
        # Tenant-scoped near-duplicate candidates (bounded recent history).
        prior_claims = (
            db.query(Claim)
            .filter(Claim.tenant_id == claim.tenant_id, Claim.id != claim.id)
            .order_by(Claim.created_at.desc())
            .limit(100)
            .all()
        )
        prior_ids = [c.id for c in prior_claims]
        prior_texts: dict[str, list[str]] = {}
        if prior_ids:
            page_rows = (
                db.query(Document.claim_id, DocumentPage.raw_ocr_text)
                .join(Document, DocumentPage.document_id == Document.id)
                .filter(Document.claim_id.in_(prior_ids), DocumentPage.raw_ocr_text.isnot(None))
                .limit(5000)
                .all()
            )
            for prior_claim_id, prior_text in page_rows:
                if prior_text:
                    prior_texts.setdefault(prior_claim_id, []).append(prior_text)
        near_duplicate_candidates = find_near_duplicates(
            claim_id=claim.id,
            bill_fingerprint=bill_fp,
            admission_date=parse_iso_date(admission_str),
            stated_total=stated_total,
            text="\n".join(all_texts),
            prior_claims=[
                {
                    "claim_id": c.id,
                    "bill_fingerprint": c.bill_fingerprint,
                    "stated_total": c.total_billed,
                    "admission_date": c.admission_date,
                    "text": "\n".join(prior_texts.get(c.id, [])),
                }
                for c in prior_claims
            ],
        )
        fraud_candidates = run_fraud_checks(
            claim_id=claim.id,
            admission_date=parse_iso_date(admission_str),
            discharge_date=parse_iso_date(discharge_str),
            stated_total=stated_total,
            line_item_sum=line_sum,
            patient_names=patient_names,
            ages=ages,
            bill_fingerprint=bill_fp,
            existing_fingerprints=existing_fingerprints,
            doc_hashes=doc_hashes,
            existing_doc_hashes=existing_hashes,
            near_duplicate_candidates=near_duplicate_candidates,
        )
        claim.bill_fingerprint = bill_fp

        existing_signals = db.query(FraudSignal).filter(FraudSignal.claim_id == claim.id).all()
        used_signal_ids: set[str] = set()
        preserved_signal_types: list[str] = []
        for sig in fraud_candidates:
            evidence = _enrich_fraud_evidence(
                sig,
                claim=claim,
                parsed_pages=parsed_pages,
                docs=docs,
                bill_fp=bill_fp,
            )
            same_type = [s for s in existing_signals if s.signal_type == sig.signal_type]
            reviewed = next((s for s in same_type if s.status != "open"), None)
            if reviewed:
                # Preserve officer-reviewed historical signal and its status.
                preserved_signal_types.append(sig.signal_type)
                continue
            open_same = next((s for s in same_type if s.status == "open" and s.id not in used_signal_ids), None)
            if open_same:
                used_signal_ids.add(open_same.id)
                open_same.severity = sig.severity
                open_same.confidence = sig.confidence
                open_same.detection_method = sig.detection_method
                open_same.explanation = sig.explanation
                open_same.evidence_json = evidence
            else:
                db.add(
                    FraudSignal(
                        claim_id=claim.id,
                        signal_type=sig.signal_type,
                        severity=sig.severity,
                        confidence=sig.confidence,
                        detection_method=sig.detection_method,
                        explanation=sig.explanation,
                        evidence_json=evidence,
                    )
                )
        db.flush()
        all_signals_after = db.query(FraudSignal).filter(FraudSignal.claim_id == claim.id).all()
        active_signals = [s for s in all_signals_after if s.status in {"open", "escalated"}]
        has_active_signals = bool(active_signals)
        _stage_complete(db, job, "fraud_checks", stage_start)

        # ---- Adjudication --------------------------------------------
        stage_start = time.monotonic()
        job.current_stage = "adjudication"
        db.commit()
        if policy_info is not None:
            plan_code = policy_info.plan
            sum_insured = policy_info.sum_insured
            member_age = policy_info.age
            first_start = parse_iso_date(policy_info.first_policy_start_date)
        else:
            # Never substitute SMART / 500000 / inferred dates when policy
            # lookup failed or was not configured.
            plan_code = ""
            sum_insured = ZERO
            member_age = None
            first_start = None

        discharge_summary_texts = [
            p.get("parsed", {}).get("raw_text") or "\n".join(str(b.get("text", "")) for b in p.get("blocks", []))
            for p in parsed_pages
            if p.get("classification") == "discharge_summary"
        ]
        if not discharge_summary_texts:
            discharge_summary_texts = all_texts
        discharge_summary_text = "\n".join(t for t in discharge_summary_texts if t)

        adj_input = AdjudicationInput(
            plan_code=plan_code,
            sum_insured=sum_insured,
            member_age_at_admission=member_age,
            first_policy_start_date=first_start,
            admission_date=parse_iso_date(admission_str),
            discharge_date=parse_iso_date(discharge_str),
            diagnosis=diagnosis,
            claim_type=claim.claim_type,
            room_rate_per_day=room_rate,
            room_days=room_days,
            is_icu_stay=is_icu,
            line_items=line_items,
            has_blocking_fraud_or_conflict=has_active_signals,
            blocking_reasons=[s.explanation for s in active_signals][:5],
            policy_lookup_error=policy_lookup_error,
            is_network_hospital=claim.is_network_hospital,
            discharge_summary_text=discharge_summary_text,
            pinned_rule_version=claim.policy_rule_version,
        )
        adj_out = adjudicate_claim(adj_input)
        reasoning = interpret_policy_clauses(
            db,
            plan_code=plan_code,
            clause_ids=adj_out.policy_clauses,
            diagnosis=diagnosis,
        )

        reasoning_payload = {
            "clauses": reasoning.model_dump(),
            "extraction_run_id": extraction_run_id,
            "classification_versions": sorted(classification_versions),
            "policy_version": adj_out.policy_version,
            "rule_version": adj_out.rule_version,
            "claim_type": adj_out.claim_type,
            "copay_breakdown": adj_out.copay_breakdown,
            "policy_lookup_error": policy_lookup_error,
            "adjudication_inputs": {
                "plan_code": plan_code,
                "sum_insured": str(sum_insured),
                "member_age_at_admission": member_age,
                "first_policy_start_date": first_start.isoformat() if first_start else None,
                "admission_date": admission_str,
                "discharge_date": discharge_str,
                "diagnosis": diagnosis,
                "room_rate_per_day": str(room_rate) if room_rate is not None else None,
                "room_days": room_days,
                "is_icu_stay": is_icu,
                "discharge_summary_text": discharge_summary_text,
                "policy_lookup_error": policy_lookup_error,
            },
        }
        adj_run = AdjudicationRun(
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
            llm_reasoning_json=reasoning_payload,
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

        claim.plan_code = policy_info.plan if policy_info else None
        claim.claim_type = adj_out.claim_type
        claim.policy_rule_version = adj_out.rule_version
        claim.patient_name = patient_name
        claim.admission_date = admission_str
        claim.discharge_date = discharge_str
        claim.diagnosis = diagnosis
        claim.total_billed = stated_total if stated_total is not None else adj_out.total_billed
        claim.payable_amount = adj_out.payable_amount
        claim.proposed_decision = adj_out.decision
        claim.risk_level = (
            "high"
            if any(s.severity == "high" for s in active_signals)
            else ("medium" if active_signals else "low")
        )
        claim.status = "needs_review" if active_signals or adj_out.decision == "query" else "ready"

        job.status = "ready"
        job.current_stage = "completed"
        job.finished_at = _now()
        job.last_heartbeat_at = _now()
        job.error_message = None
        _stage_complete(db, job, "adjudication", stage_start)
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
                "reason": adj_out.reason,
                "fraud_signals": sorted({s.signal_type for s in active_signals}),
                "preserved_fraud_signals": sorted(set(preserved_signal_types)),
                "policy_version": adj_out.policy_version,
                "rule_version": adj_out.rule_version,
                "claim_type": adj_out.claim_type,
                "is_network_hospital": claim.is_network_hospital,
                "copay_breakdown": adj_out.copay_breakdown,
                "model_versions": sorted(classification_versions),
                "extraction_run_id": extraction_run_id,
                "policy_lookup_error": policy_lookup_error,
                "evidence_fields": len([f for f in [patient_field, admission_field, discharge_field, diagnosis_field, total_field] if f]),
            },
        )
        db.commit()
    except Exception as exc:
        logger.exception("Processing failed for claim %s", claim_id)
        db.rollback()
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        claim = db.query(Claim).filter(Claim.id == claim_id).first()
        if job is not None:
            now = _now()
            job.retry_count = int(job.retry_count or 0) + 1
            max_retries = int(job.max_retries or settings.processing_max_retries or 3)
            non_retryable = isinstance(exc, (InvalidDocumentError, FileNotFoundError, NonRetryableProcessingError, ValueError))
            job.error_message = _sanitized_error(exc)
            job.last_heartbeat_at = now
            if non_retryable or job.retry_count > max_retries:
                job.status = "dead_letter"
                job.current_stage = "dead_letter"
                job.dead_lettered_at = now
                job.finished_at = now
                job.next_attempt_at = None
                if claim is not None:
                    claim.status = "failed"
                record_audit_event(
                    db,
                    event_type="claim_processing_dead_letter",
                    actor_id="system-worker",
                    actor_role="system",
                    claim_id=claim_id,
                    tenant_id=claim.tenant_id if claim else "starr-default",
                    payload={
                        "job_id": job.id,
                        "retry_count": job.retry_count,
                        "error": job.error_message,
                    },
                )
                db.commit()
            else:
                base = max(0.1, float(settings.processing_retry_base_seconds))
                delay = min(300.0, base * (2 ** (job.retry_count - 1)) + random.uniform(0, base * 0.25))
                job.status = "retry_scheduled"
                job.current_stage = "retry_scheduled"
                job.next_attempt_at = now + timedelta(seconds=delay)
                if claim is not None:
                    claim.status = "queued"
                record_audit_event(
                    db,
                    event_type="claim_processing_retry_scheduled",
                    actor_id="system-worker",
                    actor_role="system",
                    claim_id=claim_id,
                    tenant_id=claim.tenant_id if claim else "starr-default",
                    payload={
                        "job_id": job.id,
                        "retry_count": job.retry_count,
                        "delay_seconds": round(delay, 2),
                        "error": job.error_message,
                    },
                )
                db.commit()
                try:
                    from app.workers.celery_app import enqueue_retry

                    enqueue_retry(claim_id, job.id, delay)
                except Exception as enqueue_exc:
                    # Never leave a false queued/retry-scheduled state when
                    # the retry cannot be enqueued.
                    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
                    claim = db.query(Claim).filter(Claim.id == claim_id).first()
                    if job is not None:
                        job.status = "dead_letter"
                        job.current_stage = "dead_letter"
                        job.dead_lettered_at = _now()
                        job.next_attempt_at = None
                        job.error_message = f"{job.error_message or 'processing failed'}; retry enqueue failed: {type(enqueue_exc).__name__}"
                    if claim is not None:
                        claim.status = "failed"
                    db.commit()
        elif claim is not None:
            claim.status = "failed"
            db.commit()
    finally:
        db.close()
