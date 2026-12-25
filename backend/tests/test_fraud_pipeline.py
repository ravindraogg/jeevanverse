import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
import hashlib

from app.models.claims import (
    AdjudicationRun,
    AuditEvent,
    Claim,
    Document,
    ExtractedField,
    FraudSignal,
    ProcessingJob,
)
from app.services.audit import record_audit_event
from app.services.core_adapter.soap_client import SoapPolicyInfo
from app.services.fraud.detector import find_near_duplicates, run_fraud_checks


def _pdf_bytes(bill_no: str, total: str, patient: str = "Asha Rao") -> bytes:
    import fitz

    text = (
        "FINAL BILL\n"
        f"Patient: {patient}\n"
        f"Bill No: {bill_no}\n"
        "Particulars\n"
        f"Pharmacy {total}\n"
        f"TOTAL {total}\n"
    )
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.insert_textbox(fitz.Rect(50, 50, 562, 742), text, fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


class _FakeSoapClient:
    async def get_policy(self, policy_number: str):
        return SoapPolicyInfo(
            policy_number=policy_number,
            plan="SMART",
            member_name="Asha Rao",
            age=45,
            gender="F",
            date_of_birth="1981-01-01",
            sum_insured=Decimal("500000"),
            first_policy_start_date="2024-01-01",
        )


def _configure_processor(monkeypatch):
    import app.workers.processor as proc
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "soap_wsdl_url", "https://soap.fake.local/core")
    monkeypatch.setattr(proc, "StarrSoapClient", lambda *a, **kw: _FakeSoapClient())
    monkeypatch.setattr(proc, "run_ocr_on_page", lambda png: ("", [], "none"))
    monkeypatch.setattr(proc, "classify_page_image_v2", lambda png: None)
    return proc


def _upload_and_process(client, login_headers, db_session, monkeypatch, pdf: bytes, name: str, total: str):
    import app.api.claims as claims_api
    import app.workers.processor as proc

    monkeypatch.setattr(claims_api, "enqueue_claim_processing", lambda claim_id, job_id: None)
    headers = login_headers("officer")
    resp = client.post(
        "/api/claims",
        headers=headers,
        data={
            "policy_number": "STH2400074",
            "claim_type": "inpatient",
            "patient_name": "Asha Rao",
            "admission_date": "2026-11-01",
            "discharge_date": "2026-11-03",
            "diagnosis": "Dengue fever",
            "total_billed": total,
        },
        files=[("files", (name, BytesIO(pdf), "application/pdf"))],
    )
    assert resp.status_code == 201, resp.text
    claim_id = resp.json()["id"]
    db_session.expire_all()
    claim = db_session.query(Claim).filter(Claim.id == claim_id).first()
    job = db_session.query(ProcessingJob).filter(ProcessingJob.claim_id == claim_id).first()
    claim_db_id, job_db_id = claim.id, job.id
    asyncio.run(proc.process_claim_pipeline(claim_db_id, job_db_id))
    db_session.expire_all()
    return db_session.query(Claim).filter(Claim.id == claim_id).first()


def test_near_duplicate_finder_thresholds_and_review_indicator():
    text = (
        "final bill patient asha rao pharmacy 5000 room rent 3000 nursing 2000 total 10000 "
        "hospital care summary doctor visit 1500 diagnostics 800 medicines 700 services 500 taxes 500"
    )
    prior = [
        {
            "claim_id": "OTHER-1",
            "bill_fingerprint": "APO/123:50000.00",
            "stated_total": Decimal("50000.00"),
            "text": "",
        }
    ]
    fuzzy = find_near_duplicates(
        claim_id="CURRENT",
        bill_fingerprint="APO-123:50000",
        admission_date=date(2026, 11, 1),
        stated_total=Decimal("50000"),
        text="",
        prior_claims=prior,
    )
    assert len(fuzzy) == 1
    assert fuzzy[0]["matching_claim_id"] == "OTHER-1"
    assert fuzzy[0]["match_basis"] == "fuzzy_bill_identity"
    assert fuzzy[0]["similarity"] >= 0.85

    no_match = find_near_duplicates(
        claim_id="CURRENT",
        bill_fingerprint="ZZZ-999:99999",
        admission_date=date(2026, 11, 1),
        stated_total=Decimal("99999"),
        text="totally different words unrelated to previous content here for the test threshold",
        prior_claims=prior,
    )
    assert no_match == []

    text_prior = [
        {
            "claim_id": "TEXT-OTHER",
            "bill_fingerprint": "AAA-111:10000.00",
            "stated_total": Decimal("10000.00"),
            "text": text,
        }
    ]
    text_match = find_near_duplicates(
        claim_id="CURRENT",
        bill_fingerprint="ZZZ-999:10000.00",
        admission_date=date(2026, 11, 1),
        stated_total=Decimal("10000"),
        text=text,
        prior_claims=text_prior,
    )
    assert text_match and text_match[0]["match_basis"] == "text_shingle_jaccard"
    assert text_match[0]["similarity"] == 1.0

    changed_text = text.replace("pharmacy", "radiology").replace("5000", "4500")
    below = find_near_duplicates(
        claim_id="CURRENT",
        bill_fingerprint="ZZZ-999:10000.00",
        admission_date=date(2026, 11, 1),
        stated_total=Decimal("10000"),
        text=changed_text,
        prior_claims=text_prior,
    )
    assert below == []

    signals = run_fraud_checks(
        claim_id="CURRENT",
        admission_date=date(2026, 11, 1),
        discharge_date=date(2026, 11, 3),
        stated_total=Decimal("50000"),
        line_item_sum=Decimal("50000"),
        patient_names=[],
        ages=[],
        bill_fingerprint="APO-123:50000",
        existing_fingerprints={},
        doc_hashes=[],
        existing_doc_hashes={},
        near_duplicate_candidates=fuzzy,
    )
    signal = next(s for s in signals if s.signal_type == "duplicate_bill")
    assert signal.severity == "medium"
    assert signal.detection_method.startswith("near_duplicate_")
    assert "review required" in signal.explanation.lower()
    assert signal.evidence_json["matching_claim_id"] == "OTHER-1"


def test_pipeline_near_duplicate_and_tenant_scoped_duplicate_hash(
    client, login_headers, db_session, monkeypatch
):
    _configure_processor(monkeypatch)
    first = _upload_and_process(
        client, login_headers, db_session, monkeypatch, _pdf_bytes("BILL-200", "5000.00"), "a.pdf", "5000.00"
    )
    assert first.status == "ready"
    assert first.bill_fingerprint == "BILL-200:5000.00"

    second = _upload_and_process(
        client, login_headers, db_session, monkeypatch, _pdf_bytes("BILL200", "5000.00"), "b.pdf", "5000.00"
    )
    assert second.id != first.id
    signals = db_session.query(FraudSignal).filter(FraudSignal.claim_id == second.id).all()
    dup = next(s for s in signals if s.signal_type == "duplicate_bill")
    assert dup.detection_method == "near_duplicate_fuzzy_bill_identity"
    assert dup.severity == "medium"
    assert dup.evidence_json["matching_claim_id"] == first.id
    assert dup.evidence_json["document_id"]
    assert dup.evidence_json["filename"] == "b.pdf"
    assert second.status == "needs_review"
    assert second.risk_level == "medium"
    adj = (
        db_session.query(AdjudicationRun)
        .filter(AdjudicationRun.claim_id == second.id)
        .order_by(AdjudicationRun.created_at.desc())
        .first()
    )
    assert adj is not None and adj.decision == "query"

    # A matching hash/fingerprint in another tenant must not influence this tenant.
    unique_pdf = _pdf_bytes("BILL-777", "7777.00")
    unique_hash = hashlib.sha256(unique_pdf).hexdigest()
    other_tenant_claim = Claim(
        claim_number="OTHER-TENANT-DUP",
        tenant_id="other-tenant",
        policy_number="STH2400074",
        status="ready",
        bill_fingerprint="BILL-777:7777.00",
    )
    db_session.add(other_tenant_claim)
    db_session.flush()
    db_session.add(
        Document(
            claim_id=other_tenant_claim.id,
            filename="other.pdf",
            content_type="application/pdf",
            size_bytes=len(unique_pdf),
            sha256=unique_hash,
            storage_key="claims/other/raw/other.pdf",
        )
    )
    db_session.commit()

    third = _upload_and_process(
        client, login_headers, db_session, monkeypatch, unique_pdf, "c.pdf", "7777.00"
    )
    third_signals = db_session.query(FraudSignal).filter(FraudSignal.claim_id == third.id).all()
    assert not any(s.signal_type == "duplicate_bill" for s in third_signals)
    assert third.status == "ready"
    assert third.proposed_decision == "approve"
    assert third.payable_amount == Decimal("7777.00")


def test_fraud_review_updates_claim_routing_and_preserves_actor_metadata(
    client, login_headers, db_session
):
    claim = Claim(
        claim_number="REVIEW-ROUTE-1",
        tenant_id="starr-default",
        policy_number="POL-REVIEW",
        status="needs_review",
        risk_level="high",
        proposed_decision="query",
    )
    db_session.add(claim)
    db_session.flush()
    sig1 = FraudSignal(
        claim_id=claim.id,
        signal_type="duplicate_bill",
        severity="high",
        confidence=0.9,
        detection_method="sha256_exact",
        explanation="dup",
        evidence_json={"claim_id": claim.id},
        status="open",
    )
    sig2 = FraudSignal(
        claim_id=claim.id,
        signal_type="impossible_dates",
        severity="medium",
        confidence=0.8,
        detection_method="date_chronology",
        explanation="dates",
        evidence_json={"claim_id": claim.id},
        status="open",
    )
    db_session.add_all([sig1, sig2])
    db_session.commit()
    claim_id, sig1_id, sig2_id = claim.id, sig1.id, sig2.id
    officer = login_headers("officer")

    first = client.post(
        f"/api/claims/{claim_id}/fraud/{sig1_id}/review",
        headers=officer,
        json={"status": "false_positive", "reason": "Verified duplicate test"},
    )
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "false_positive"
    assert first.json()["reviewer"]
    assert first.json()["reviewed_at"]
    assert first.json()["claim_status"] == "needs_review"
    assert first.json()["risk_level"] == "medium"

    escalated = client.post(
        f"/api/claims/{claim_id}/fraud/{sig2_id}/review",
        headers=officer,
        json={"status": "escalated", "reason": "Needs senior review"},
    )
    assert escalated.status_code == 200
    assert escalated.json()["claim_status"] == "needs_review"
    assert escalated.json()["risk_level"] == "high"

    cleared = client.post(
        f"/api/claims/{claim_id}/fraud/{sig2_id}/review",
        headers=officer,
        json={"status": "reviewed", "reason": "Cleared after review"},
    )
    assert cleared.status_code == 200
    assert cleared.json()["claim_status"] == "needs_review"  # proposed query remains query
    assert cleared.json()["risk_level"] == "low"

    db_session.expire_all()
    audits = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.claim_id == claim_id, AuditEvent.event_type == "fraud_signal_reviewed")
        .order_by(AuditEvent.created_at.asc())
        .all()
    )
    assert len(audits) == 3
    last_payload = audits[-1].payload_json
    assert last_payload["review_version"] == "fraud-review-2026.1"
    assert last_payload["reason"] == "Cleared after review"
    assert last_payload["prior_risk_level"] == "high"
    assert last_payload["risk_level"] == "low"
    s2 = db_session.query(FraudSignal).filter(FraudSignal.id == sig2_id).first()
    assert s2.reviewed_by == audits[-1].actor_id
    assert s2.reviewed_at is not None


def test_reprocess_preserves_reviewed_fraud_signal_and_audit_history(
    client, login_headers, db_session, monkeypatch
):
    _configure_processor(monkeypatch)
    prior_duplicate = Claim(
        claim_number="PRIOR-FP-CLAIM",
        tenant_id="starr-default",
        policy_number="STH2400074",
        status="ready",
        bill_fingerprint="BILL-55:12000.00",
    )
    db_session.add(prior_duplicate)
    db_session.commit()

    import app.api.claims as claims_api
    import app.workers.processor as proc

    monkeypatch.setattr(claims_api, "enqueue_claim_processing", lambda claim_id, job_id: None)
    headers = login_headers("officer")
    pdf = _pdf_bytes("BILL-55", "12000.00")
    resp = client.post(
        "/api/claims",
        headers=headers,
        data={
            "policy_number": "STH2400074",
            "claim_type": "inpatient",
            "patient_name": "Asha Rao",
            "admission_date": "2026-11-01",
            "discharge_date": "2026-11-03",
            "diagnosis": "Dengue fever",
            "total_billed": "12000.00",
        },
        files=[("files", ("reprocess.pdf", BytesIO(pdf), "application/pdf"))],
    )
    assert resp.status_code == 201
    claim_id = resp.json()["id"]
    db_session.expire_all()
    claim = db_session.query(Claim).filter(Claim.id == claim_id).first()
    job = db_session.query(ProcessingJob).filter(ProcessingJob.claim_id == claim_id).first()

    reviewed_signal = FraudSignal(
        claim_id=claim_id,
        signal_type="duplicate_bill",
        severity="high",
        confidence=0.92,
        detection_method="bill_fingerprint",
        explanation="Previously reviewed",
        evidence_json={"matching_claim_id": prior_duplicate.id},
        status="false_positive",
        review_reason="Verified legitimate",
        reviewed_by="officer-existing",
        reviewed_at=datetime.now(UTC),
    )
    old_field = ExtractedField(
        claim_id=claim_id,
        field_name="old_field",
        field_value="old",
        confidence=0.5,
        extraction_method="officer_intake",
    )
    db_session.add_all([reviewed_signal, old_field])
    old_audit = record_audit_event(
        db_session,
        event_type="fraud_signal_reviewed",
        actor_id="officer-existing",
        actor_role="officer",
        claim_id=claim_id,
        tenant_id="starr-default",
        payload={"signal_id": "legacy", "status": "false_positive", "reason": "Verified legitimate"},
    )
    db_session.commit()
    reviewed_id, reviewed_at = reviewed_signal.id, reviewed_signal.reviewed_at
    old_audit_id = old_audit.id
    claim_db_id, job_db_id = claim.id, job.id

    asyncio.run(proc.process_claim_pipeline(claim_db_id, job_db_id))
    db_session.expire_all()
    claim = db_session.query(Claim).filter(Claim.id == claim_id).first()
    signals = db_session.query(FraudSignal).filter(FraudSignal.claim_id == claim_id).all()
    assert len(signals) == 1
    sig = signals[0]
    assert sig.id == reviewed_id
    assert sig.status == "false_positive"
    assert sig.review_reason == "Verified legitimate"
    assert sig.reviewed_by == "officer-existing"
    assert sig.reviewed_at.replace(tzinfo=UTC) == reviewed_at

    fields = db_session.query(ExtractedField).filter(ExtractedField.claim_id == claim_id).all()
    assert not any(f.field_name == "old_field" for f in fields)
    assert any(f.field_name == "total_billed" for f in fields)

    audits = db_session.query(AuditEvent).filter(AuditEvent.claim_id == claim_id).all()
    assert any(a.id == old_audit_id for a in audits)
    processed = next(a for a in audits if a.event_type == "claim_processed")
    assert "duplicate_bill" in processed.payload_json["preserved_fraud_signals"]
    assert processed.payload_json["fraud_signals"] == []
    assert claim.status == "ready"
    assert claim.risk_level == "low"
    assert claim.proposed_decision == "approve"
    assert claim.payable_amount == Decimal("12000.00")
