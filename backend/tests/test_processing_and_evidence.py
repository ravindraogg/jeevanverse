import asyncio
from decimal import Decimal
from io import BytesIO

import fitz

from app.models.claims import (
    AdjudicationRun,
    AuditEvent,
    Claim,
    Document,
    DocumentPage,
    ExtractedField,
    ProcessingJob,
)
from app.services.core_adapter.soap_client import SoapPolicyInfo


def _claim_pdf(text_pages: list[str]) -> bytes:
    doc = fitz.open()
    for text in text_pages:
        page = doc.new_page(width=612, height=792)
        page.insert_textbox(fitz.Rect(50, 50, 562, 742), text, fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


BILL_TEXT = """FINAL BILL
Patient: Asha Rao
Bill No: BILL-9001
Room: General Rs. 5000 / day x 4
Particulars
Room rent 20000.00
Nursing charges 4000.00
Pharmacy 5000.00
TOTAL 29000.00
"""

DISCHARGE_TEXT = """DISCHARGE SUMMARY
Patient: Asha Rao
Admitted: 2026-11-01
Discharged: 2026-11-05
Diagnosis: Dengue fever
"""


def _fake_policy():
    return SoapPolicyInfo(
        policy_number="STH2400074",
        plan="SMART",
        member_name="Asha Rao",
        age=45,
        gender="F",
        date_of_birth="1981-01-01",
        sum_insured=Decimal("500000"),
        first_policy_start_date="2024-01-01",
    )


def _submit_claim_with_pdf(client, login_headers, monkeypatch, pdf: bytes, *, filename: str = "claim.pdf"):
    import app.api.claims as claims_api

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
            "discharge_date": "2026-11-05",
            "diagnosis": "Dengue fever",
            "total_billed": "29000.00",
        },
        files=[("files", (filename, BytesIO(pdf), "application/pdf"))],
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_pdf_text_evidence_provenance_and_authorized_evidence_api(
    client, login_headers, db_session, monkeypatch
):
    import app.workers.processor as proc
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "soap_wsdl_url", "https://soap.fake.local/core")
    monkeypatch.setattr(proc, "StarrSoapClient", lambda *a, **kw: _FakeSoapClient())
    monkeypatch.setattr(proc, "run_ocr_on_page", lambda png: ("", [], "none"))
    monkeypatch.setattr(proc, "classify_page_image_v2", lambda png: None)

    pdf = _claim_pdf([BILL_TEXT, DISCHARGE_TEXT])
    claim_id = _submit_claim_with_pdf(client, login_headers, monkeypatch, pdf)
    claim = db_session.query(Claim).filter(Claim.id == claim_id).first()
    job = db_session.query(ProcessingJob).filter(ProcessingJob.claim_id == claim_id).first()
    assert claim is not None and job is not None
    claim_db_id, job_db_id = claim.id, job.id

    asyncio.run(proc.process_claim_pipeline(claim_db_id, job_db_id))
    db_session.expire_all()
    claim = db_session.query(Claim).filter(Claim.id == claim_db_id).first()
    job = db_session.query(ProcessingJob).filter(ProcessingJob.id == job_db_id).first()
    assert job.status == "ready"
    assert claim.status == "ready"
    assert claim.plan_code == "SMART"
    assert claim.proposed_decision == "approve"
    assert claim.payable_amount == Decimal("29000.00")
    assert "ocr_and_classification" in job.stage_timings_json
    assert "soap_policy_lookup" in job.stage_timings_json
    assert "fraud_checks" in job.stage_timings_json
    assert "adjudication" in job.stage_timings_json

    fields = {
        f.field_name: f
        for f in db_session.query(ExtractedField).filter(ExtractedField.claim_id == claim.id).all()
    }
    for name in ["patient_name", "admission_date", "discharge_date", "diagnosis", "total_billed"]:
        field = fields[name]
        assert field.document_id is not None, name
        assert field.page_number in {1, 2}, name
        assert field.ocr_block_index is not None, name
        assert isinstance(field.bbox_json, list) and len(field.bbox_json) == 4, name
        assert all(0.0 <= v <= 1.0 for v in field.bbox_json), name
        assert field.extraction_method == "pdf_text", name
    assert fields["patient_name"].page_number == 1
    assert fields["admission_date"].page_number == 2
    assert fields["diagnosis"].page_number == 2
    assert fields["total_billed"].page_number == 1

    pages = (
        db_session.query(DocumentPage)
        .join(Document, DocumentPage.document_id == Document.id)
        .filter(Document.claim_id == claim.id)
        .all()
    )
    assert len(pages) == 2
    assert all(len(p.ocr_blocks_json or []) > 0 for p in pages)

    run = (
        db_session.query(AdjudicationRun)
        .filter(AdjudicationRun.claim_id == claim.id)
        .order_by(AdjudicationRun.created_at.desc())
        .first()
    )
    assert run is not None
    assert run.policy_version and run.rule_version
    assert run.payable_amount == sum((lr.payable_amount for lr in run.line_results), Decimal("0.00"))
    assert run.llm_reasoning_json["rule_version"] == run.rule_version
    assert run.llm_reasoning_json["extraction_run_id"]
    assert run.llm_reasoning_json["classification_versions"]

    audit = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.claim_id == claim.id, AuditEvent.event_type == "claim_processed")
        .first()
    )
    assert audit is not None
    assert audit.payload_json["rule_version"] == run.rule_version
    assert audit.payload_json["model_versions"]

    # Authorized evidence endpoint returns real page/bbox/highlight info.
    headers = login_headers("officer")
    ev = client.get(f"/api/claims/{claim.id}/evidence/{fields['total_billed'].id}", headers=headers)
    assert ev.status_code == 200
    payload = ev.json()
    assert payload["highlight_available"] is True
    assert payload["source_available"] is True
    assert payload["bbox"] == fields["total_billed"].bbox_json
    assert payload["document_filename"] == "claim.pdf"
    assert payload["page_number"] == 1
    assert payload["ocr_block_text"]

    # Page image endpoint requires auth and serves private image bytes.
    client.cookies.clear()
    assert client.get(f"/api/documents/{fields['total_billed'].document_id}/pages/1").status_code == 401
    img = client.get(
        f"/api/documents/{fields['total_billed'].document_id}/pages/1",
        headers=headers,
    )
    assert img.status_code == 200
    assert img.headers["content-type"] == "image/png"

    # Missing bbox is represented honestly, never fabricated.
    manual = ExtractedField(
        claim_id=claim.id,
        field_name="manual_note",
        field_value="verified by officer",
        confidence=1.0,
        extraction_method="officer_intake",
        document_id=None,
        page_number=None,
        bbox_json=None,
    )
    db_session.add(manual)
    db_session.commit()
    no_bbox = client.get(f"/api/claims/{claim.id}/evidence/{manual.id}", headers=headers)
    assert no_bbox.status_code == 200
    assert no_bbox.json()["highlight_available"] is False
    assert no_bbox.json()["bbox"] is None
    assert no_bbox.json()["note"]


class _FakeSoapClient:
    async def get_policy(self, policy_number: str):
        return _fake_policy()


def test_failed_ocr_does_not_fabricate_document_evidence(client, login_headers, db_session, monkeypatch):
    import app.workers.processor as proc
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "soap_wsdl_url", "https://soap.fake.local/core")
    monkeypatch.setattr(proc, "StarrSoapClient", lambda *a, **kw: _FakeSoapClient())
    monkeypatch.setattr(proc, "run_ocr_on_page", lambda png: ("", [], "none"))
    monkeypatch.setattr(proc, "classify_page_image_v2", lambda png: None)

    blank_pdf = _claim_pdf([""])
    claim_id = _submit_claim_with_pdf(client, login_headers, monkeypatch, blank_pdf, filename="blank.pdf")
    claim = db_session.query(Claim).filter(Claim.id == claim_id).first()
    job = db_session.query(ProcessingJob).filter(ProcessingJob.claim_id == claim_id).first()
    claim_db_id, job_db_id = claim.id, job.id
    asyncio.run(proc.process_claim_pipeline(claim_db_id, job_db_id))
    db_session.expire_all()
    fields = db_session.query(ExtractedField).filter(ExtractedField.claim_id == claim_id).all()
    assert fields
    for field in fields:
        assert field.document_id is None
        assert field.page_number is None
        assert field.bbox_json is None
        assert field.ocr_block_index is None
        assert field.extraction_method == "officer_intake"
    doc = db_session.query(Document).filter(Document.claim_id == claim_id).first()
    page = db_session.query(DocumentPage).filter(DocumentPage.document_id == doc.id).first()
    assert page.raw_ocr_text == ""
    assert page.ocr_blocks_json == []
    headers = login_headers("officer")
    ev = client.get(f"/api/claims/{claim_id}/evidence", headers=headers)
    assert ev.status_code == 200
    assert all(item["highlight_available"] is False for item in ev.json())
    assert all(item["document_id"] is None for item in ev.json())
