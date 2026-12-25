import asyncio
from datetime import date
from decimal import Decimal
import fitz

from app.db.session import SessionLocal
from app.models.claims import AuditEvent, Claim, Document, ProcessingJob
from app.services.adjudication.engine import (
    AdjudicationInput,
    LineItemInput,
    adjudicate_claim,
    round_money,
)
from app.services.core_adapter.soap_client import SoapPolicyInfo
from app.services.storage import StorageService, build_storage_key
from app.workers.processor import process_claim_pipeline


def _assert_reconciled(out):
    line_sum = round_money(sum((lr.payable_amount for lr in out.line_results), Decimal("0.00")))
    assert line_sum == out.payable_amount
    assert out.payable_amount >= Decimal("0.00")


def _base_input(**overrides) -> AdjudicationInput:
    defaults = dict(
        plan_code="FAMILY",
        sum_insured=Decimal("500000"),
        member_age_at_admission=40,
        first_policy_start_date=date(2023, 1, 1),
        admission_date=date(2027, 1, 10),
        discharge_date=date(2027, 1, 12),
        diagnosis="Viral Fever",
        claim_type="inpatient",
        room_rate_per_day=Decimal("6000"),
        room_days=2,
        is_icu_stay=False,
        line_items=[
            LineItemInput("Room Rent", "room_rent", Decimal("12000")),
            LineItemInput("Doctor Consultation", "doctor_visit", Decimal("4000")),
        ],
        is_network_hospital=True,
    )
    defaults.update(overrides)
    return AdjudicationInput(**defaults)


def test_01_inpatient_admitted_2026_12_31_uses_2026_rules():
    out = adjudicate_claim(
        _base_input(
            admission_date=date(2026, 12, 31),
            discharge_date=date(2027, 1, 2),
            room_rate_per_day=Decimal("8000"),
            is_network_hospital=False,
            line_items=[
                LineItemInput("Room Rent", "room_rent", Decimal("16000")),
                LineItemInput("Nursing", "nursing", Decimal("4000")),
            ],
        )
    )
    assert out.rule_version == "rules-2026.1"
    assert out.claim_type == "inpatient"
    # 2026 rules: room rent capped (6000/8000 = 0.75) -> 12000 + 3000 = 15000, NO 15% non-network co-pay
    assert out.payable_amount == Decimal("15000.00")
    _assert_reconciled(out)


def test_02_inpatient_admitted_2027_01_01_uses_2027_rules():
    out = adjudicate_claim(
        _base_input(
            admission_date=date(2027, 1, 1),
            discharge_date=date(2027, 1, 3),
            is_network_hospital=False,
            line_items=[LineItemInput("Room Rent", "room_rent", Decimal("10000"))],
        )
    )
    assert out.rule_version == "rules-2027.1"
    assert out.claim_type == "inpatient"
    # Family non-network 15% co-pay -> 8500.00
    assert out.payable_amount == Decimal("8500.00")
    _assert_reconciled(out)


def test_03_daycare_cataract_claim():
    out = adjudicate_claim(
        _base_input(
            diagnosis="Right eye cataract",
            admission_date=date(2027, 2, 1),
            discharge_date=date(2027, 2, 1),
            discharge_summary_text="Procedure performed as Day Care surgery.",
            room_rate_per_day=Decimal("9000"),
            line_items=[
                LineItemInput("Day care room", "room_rent", Decimal("9000")),
                LineItemInput("Surgeon fee", "surgeon", Decimal("21000")),
            ],
        )
    )
    assert out.rule_version == "rules-2027.1"
    assert out.claim_type == "daycare"
    assert "daycare" in out.reason.lower()
    # Room rent exempted, total 30000 < 35000 cataract sublimit, network=True -> 30000.00
    assert out.payable_amount == Decimal("30000.00")
    _assert_reconciled(out)


def test_04_daycare_dialysis_claim():
    out = adjudicate_claim(
        _base_input(
            diagnosis="Chronic kidney disease - Dialysis",
            admission_date=date(2027, 3, 5),
            discharge_date=date(2027, 3, 6),
            discharge_summary_text="Admitted for day-care haemodialysis session.",
            room_rate_per_day=Decimal("8000"),
            line_items=[
                LineItemInput("Room bed", "room_rent", Decimal("8000")),
                LineItemInput("Dialysis procedure", "other", Decimal("6000")),
            ],
        )
    )
    assert out.claim_type == "daycare"
    assert out.payable_amount == Decimal("14000.00")
    _assert_reconciled(out)


def test_05_same_day_admission_and_discharge_classified_daycare():
    out = adjudicate_claim(
        _base_input(
            admission_date=date(2027, 1, 15),
            discharge_date=date(2027, 1, 15),
            discharge_summary_text="Routine outpatient procedure.",
            line_items=[LineItemInput("Procedure", "other", Decimal("5000"))],
        )
    )
    assert out.claim_type == "daycare"
    assert out.payable_amount == Decimal("5000.00")
    _assert_reconciled(out)


def test_06_daycare_room_rent_exemption():
    out = adjudicate_claim(
        _base_input(
            admission_date=date(2027, 1, 20),
            discharge_date=date(2027, 1, 20),
            room_rate_per_day=Decimal("12000"),
            line_items=[
                LineItemInput("Suite Room", "room_rent", Decimal("12000")),
                LineItemInput("Surgeon", "surgeon", Decimal("10000")),
            ],
        )
    )
    assert out.claim_type == "daycare"
    assert all(lr.room_rent_proportional_deduction == Decimal("0.00") for lr in out.line_results)
    assert out.payable_amount == Decimal("22000.00")
    _assert_reconciled(out)


def test_07_daycare_non_payables_still_applied():
    out = adjudicate_claim(
        _base_input(
            admission_date=date(2027, 1, 20),
            discharge_date=date(2027, 1, 20),
            line_items=[
                LineItemInput("Admission kit & toiletries", "non_payable", Decimal("1000")),
                LineItemInput("Procedure", "other", Decimal("10000")),
            ],
        )
    )
    assert out.claim_type == "daycare"
    assert out.payable_amount == Decimal("10000.00")
    assert "5.1" in out.policy_clauses
    _assert_reconciled(out)


def test_08_daycare_waiting_period_rejection():
    out = adjudicate_claim(
        _base_input(
            first_policy_start_date=date(2027, 1, 1),
            admission_date=date(2027, 1, 10),
            discharge_date=date(2027, 1, 10),
            diagnosis="Viral Fever",
            line_items=[LineItemInput("Procedure", "other", Decimal("10000"))],
        )
    )
    assert out.decision == "reject"
    assert out.claim_type == "daycare"
    assert out.payable_amount == Decimal("0.00")
    assert "3.1" in out.policy_clauses
    _assert_reconciled(out)


def test_09_daycare_cataract_sub_limit():
    out = adjudicate_claim(
        _base_input(
            plan_code="FAMILY",
            diagnosis="Cataract",
            admission_date=date(2027, 2, 10),
            discharge_date=date(2027, 2, 10),
            line_items=[
                LineItemInput("Surgeon", "surgeon", Decimal("30000")),
                LineItemInput("IOL Lens", "implants", Decimal("20000")),
            ],
        )
    )
    assert out.claim_type == "daycare"
    assert "4.3" in out.policy_clauses
    assert out.payable_amount == Decimal("35000.00")
    _assert_reconciled(out)


def test_10_family_network_hospital_zero_copay():
    out = adjudicate_claim(
        _base_input(
            plan_code="FAMILY",
            is_network_hospital=True,
            line_items=[LineItemInput("Treatment", "other", Decimal("10000"))],
        )
    )
    assert out.copay_breakdown["final_copay_pct"] == 0.0
    assert out.payable_amount == Decimal("10000.00")
    _assert_reconciled(out)


def test_11_family_non_network_hospital_15_pct_copay():
    out = adjudicate_claim(
        _base_input(
            plan_code="FAMILY",
            is_network_hospital=False,
            line_items=[LineItemInput("Treatment", "other", Decimal("10000"))],
        )
    )
    assert out.copay_breakdown["base_copay_pct"] == 0.0
    assert out.copay_breakdown["non_network_copay_pct"] == 0.15
    assert out.copay_breakdown["final_copay_pct"] == 0.15
    assert out.payable_amount == Decimal("8500.00")
    _assert_reconciled(out)


def test_12_senior_non_network_capped_at_30_pct():
    out = adjudicate_claim(
        _base_input(
            plan_code="SENIOR",
            member_age_at_admission=68,
            room_rate_per_day=Decimal("5000"),
            is_network_hospital=False,
            line_items=[LineItemInput("Treatment", "other", Decimal("10000"))],
        )
    )
    assert out.copay_breakdown["base_copay_pct"] == 0.20
    assert out.copay_breakdown["non_network_copay_pct"] == 0.15
    assert out.copay_breakdown["combined_copay_pct"] == 0.35
    assert out.copay_breakdown["final_copay_pct"] == 0.30
    assert out.copay_breakdown["capped_at_30_pct"] is True
    assert out.payable_amount == Decimal("7000.00")
    _assert_reconciled(out)


def test_13_smart_61_plus_non_network_25_pct():
    out = adjudicate_claim(
        _base_input(
            plan_code="SMART",
            member_age_at_admission=65,
            room_rate_per_day=Decimal("5000"),
            is_network_hospital=False,
            line_items=[LineItemInput("Treatment", "other", Decimal("10000"))],
        )
    )
    assert out.copay_breakdown["base_copay_pct"] == 0.10
    assert out.copay_breakdown["non_network_copay_pct"] == 0.15
    assert out.copay_breakdown["final_copay_pct"] == 0.25
    assert out.payable_amount == Decimal("7500.00")
    _assert_reconciled(out)


def test_14_smart_below_61_non_network_15_pct():
    out = adjudicate_claim(
        _base_input(
            plan_code="SMART",
            member_age_at_admission=45,
            room_rate_per_day=Decimal("5000"),
            is_network_hospital=False,
            line_items=[LineItemInput("Treatment", "other", Decimal("10000"))],
        )
    )
    assert out.copay_breakdown["base_copay_pct"] == 0.0
    assert out.copay_breakdown["non_network_copay_pct"] == 0.15
    assert out.copay_breakdown["final_copay_pct"] == 0.15
    assert out.payable_amount == Decimal("8500.00")
    _assert_reconciled(out)


def test_15_missing_network_status_queries_and_officer_resolution(client, login_headers, monkeypatch):
    # First: pure engine check never assumes network=True
    q_out = adjudicate_claim(_base_input(is_network_hospital=None))
    assert q_out.decision == "query"
    assert "MISSING_NETWORK_STATUS" in q_out.reason
    _assert_reconciled(q_out)

    # Second: end-to-end API + worker + officer PATCH /network resolution
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (50, 50),
        "Patient: Ravi Kumar\n"
        "Admitted: 2027-02-01\n"
        "Discharged: 2027-02-03\n"
        "Diagnosis: Viral Fever\n"
        "Particulars\n"
        "Room Rent 10000\n"
        "TOTAL 10000\n",
    )
    pdf_bytes = doc.tobytes()

    async def fake_get_policy(self, policy_number: str):
        return SoapPolicyInfo(
            policy_number=policy_number,
            plan="FAMILY",
            member_name="Ravi Kumar",
            age=40,
            gender="M",
            date_of_birth="1987-01-01",
            sum_insured=Decimal("500000"),
            first_policy_start_date="2023-01-01",
        )

    monkeypatch.setenv("SOAP_WSDL_URL", "https://soap.example.test/core")
    monkeypatch.setenv("SOAP_USERNAME", "test-user")
    monkeypatch.setenv("SOAP_PASSWORD", "test-pass")
    from app.core.config import get_settings
    get_settings.cache_clear()
    monkeypatch.setattr("app.workers.processor.StarrSoapClient.get_policy", fake_get_policy)
    monkeypatch.setattr("app.api.claims.enqueue_claim_processing", lambda claim_id, job_id: None)

    headers = login_headers("officer")
    create_resp = client.post(
        "/api/claims",
        headers=headers,
        data={"policy_number": "STH2400074", "claim_type": "inpatient"},
        files=[("files", ("bill.pdf", pdf_bytes, "application/pdf"))],
    )
    assert create_resp.status_code == 201
    claim_id = create_resp.json()["id"]

    db = SessionLocal()
    try:
        job = db.query(ProcessingJob).filter(ProcessingJob.claim_id == claim_id).first()
        job_id = job.id
    finally:
        db.close()

    asyncio.run(process_claim_pipeline(claim_id, job_id))

    adj_before = client.get(f"/api/claims/{claim_id}/adjudication", headers=headers).json()
    assert adj_before["decision"] == "query"
    assert "MISSING_NETWORK_STATUS" in adj_before["reason"]

    patch_resp = client.patch(
        f"/api/claims/{claim_id}/network",
        headers=headers,
        json={"is_network_hospital": False, "reason": "Verified non-network hospital on bill"},
    )
    assert patch_resp.status_code == 200
    body = patch_resp.json()
    assert body["is_network_hospital"] is False
    assert body["network_updated_by"] == "usr-officer-1"
    assert body["network_update_reason"] == "Verified non-network hospital on bill"
    assert body["payable_amount"] == 8500.0

    adj_after = client.get(f"/api/claims/{claim_id}/adjudication", headers=headers).json()
    assert adj_after["copay_breakdown_json"]["non_network_copay_pct"] == 0.15
    assert adj_after["payable_amount"] == 8500.0


def test_16_historical_claim_rules_unaffected_by_m7():
    # Even with same-day discharge and is_network_hospital=False, 2026-12-31 stays inpatient & rules-2026.1
    out = adjudicate_claim(
        _base_input(
            admission_date=date(2026, 12, 31),
            discharge_date=date(2026, 12, 31),
            discharge_summary_text="Day care procedure",
            room_rate_per_day=Decimal("8000"),
            is_network_hospital=False,
            line_items=[LineItemInput("Room Rent", "room_rent", Decimal("8000"))],
        )
    )
    assert out.rule_version == "rules-2026.1"
    assert out.claim_type == "inpatient"
    # 6000/8000 = 0.75 -> 6000.00, no 15% non-network co-pay
    assert out.payable_amount == Decimal("6000.00")
    _assert_reconciled(out)


def test_17_queued_claim_preserves_pinned_policy_version():
    out = adjudicate_claim(
        _base_input(
            admission_date=date(2027, 1, 5),
            discharge_date=date(2027, 1, 5),
            pinned_rule_version="rules-2026.1",
            is_network_hospital=False,
            line_items=[LineItemInput("Procedure", "other", Decimal("10000"))],
        )
    )
    assert out.rule_version == "rules-2026.1"
    assert out.claim_type == "inpatient"
    assert out.payable_amount == Decimal("10000.00")
    _assert_reconciled(out)


def test_18_and_19_eval_returns_claim_type_and_accepts_network_false_with_downloads(client, monkeypatch):
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (50, 50),
        "Patient: Meera Nair\n"
        "Admitted: 2027-02-10\n"
        "Discharged: 2027-02-10\n"
        "Diagnosis: Cataract\n"
        "Discharge Summary: Day Care Cataract Surgery\n"
        "Particulars\n"
        "Surgeon Fee 20000\n"
        "TOTAL 20000\n",
    )
    pdf_bytes = doc.tobytes()

    async def fake_download(url: str, **kwargs):
        return pdf_bytes, "application/pdf"

    async def fake_get_policy(self, policy_number: str):
        return SoapPolicyInfo(
            policy_number=policy_number,
            plan="FAMILY",
            member_name="Meera Nair",
            age=52,
            gender="F",
            date_of_birth="1975-01-01",
            sum_insured=Decimal("500000"),
            first_policy_start_date="2023-01-01",
        )

    monkeypatch.setenv("SOAP_WSDL_URL", "https://soap.example.test/core")
    monkeypatch.setenv("SOAP_USERNAME", "test-user")
    monkeypatch.setenv("SOAP_PASSWORD", "test-pass")
    from app.core.config import get_settings
    get_settings.cache_clear()

    monkeypatch.setattr("app.api.eval.download_remote_file", fake_download)
    monkeypatch.setattr("app.api.eval.enqueue_claim_processing", lambda claim_id, job_id: None)
    monkeypatch.setattr("app.workers.processor.StarrSoapClient.get_policy", fake_get_policy)

    resp = client.post(
        "/api/eval/claims",
        json={
            "claim_id": "EVAL-M7-DAYCARE-NONNET",
            "policy_number": "STH2400074",
            "files": ["https://example.com/daycare.pdf"],
            "network": False,
        },
    )
    assert resp.status_code == 200
    assert "status_url" in resp.json()

    db = SessionLocal()
    try:
        claim = db.query(Claim).filter(Claim.eval_claim_id == "EVAL-M7-DAYCARE-NONNET").first()
        assert claim is not None
        assert claim.is_network_hospital is False
        job = db.query(ProcessingJob).filter(ProcessingJob.claim_id == claim.id).first()
        claim_id, job_id = claim.id, job.id
    finally:
        db.close()

    asyncio.run(process_claim_pipeline(claim_id, job_id))

    st = client.get("/api/eval/claims/EVAL-M7-DAYCARE-NONNET/status")
    assert st.status_code == 200
    payload = st.json()
    assert payload["status"] == "ready"
    result = payload["result"]
    assert result["claim_type"] == "daycare"
    # Family non-network 15% co-pay on 20000 -> 17000.0
    assert result["payable_amount"] == 17000.0
    assert result["decision"] == "partial"
