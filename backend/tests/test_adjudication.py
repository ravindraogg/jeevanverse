from datetime import date
from decimal import Decimal

from app.services.adjudication.engine import (
    AdjudicationInput,
    LineItemInput,
    adjudicate_claim,
)


def test_clm001_smart_approve_with_non_payables():
    inp = AdjudicationInput(
        plan_code="SMART",
        sum_insured=Decimal("500000"),
        member_age_at_admission=52,
        first_policy_start_date=date(2024, 1, 20),
        admission_date=date(2026, 11, 21),
        discharge_date=date(2026, 11, 27),
        diagnosis="Dengue fever",
        claim_type="inpatient",
        room_rate_per_day=Decimal("5000"),
        room_days=6,
        is_icu_stay=False,
        line_items=[
            LineItemInput("Room rent", "room_rent", Decimal("30000")),
            LineItemInput("Nursing charges", "nursing", Decimal("4800")),
            LineItemInput("Doctor visit charges", "doctor_visit", Decimal("7200")),
            LineItemInput("Pharmacy", "pharmacy", Decimal("5300")),
            LineItemInput("Diagnostics", "diagnostics", Decimal("2800")),
            LineItemInput("Consumables", "consumables", Decimal("1200")),
            LineItemInput("Diet charges for attendant", "non_payable", Decimal("400")),
            LineItemInput("Gloves", "non_payable", Decimal("250")),
        ],
    )
    out = adjudicate_claim(inp)
    assert out.decision == "approve"
    assert out.payable_amount == Decimal("51300")
    assert "5.1" in out.policy_clauses


def test_senior_cataract_sublimit_then_copay():
    inp = AdjudicationInput(
        plan_code="SENIOR",
        sum_insured=Decimal("500000"),
        member_age_at_admission=68,
        first_policy_start_date=date(2023, 1, 1),
        admission_date=date(2026, 11, 15),
        discharge_date=date(2026, 11, 16),
        diagnosis="Cataract",
        claim_type="inpatient",
        room_rate_per_day=Decimal("5000"),
        room_days=1,
        is_icu_stay=False,
        line_items=[
            LineItemInput("Surgeon fees", "surgeon", Decimal("50000")),
            LineItemInput("Implants", "implants", Decimal("34500")),
        ],
    )
    out = adjudicate_claim(inp)
    assert out.decision == "partial"
    assert out.payable_amount == Decimal("24000")
    assert set(["4.3", "6.1"]).issubset(set(out.policy_clauses))


def test_room_rent_proportional_deduction_excludes_pharmacy():
    inp = AdjudicationInput(
        plan_code="FAMILY",
        sum_insured=Decimal("500000"),
        member_age_at_admission=40,
        first_policy_start_date=date(2023, 1, 1),
        admission_date=date(2026, 10, 1),
        discharge_date=date(2026, 10, 3),
        diagnosis="Pneumonia",
        claim_type="inpatient",
        room_rate_per_day=Decimal("12000"),  # 2x the 6,000/day limit -> 0.5 ratio
        room_days=2,
        is_icu_stay=False,
        line_items=[
            LineItemInput("Room rent", "room_rent", Decimal("24000")),
            LineItemInput("Nursing charges", "nursing", Decimal("4000")),
            LineItemInput("Pharmacy", "pharmacy", Decimal("5000")),
        ],
    )
    out = adjudicate_claim(inp)
    assert out.decision == "partial"
    # Room: 12000, Nursing: 2000, Pharmacy: 5000 (not reduced) = 19000
    assert out.payable_amount == Decimal("19000")
    assert "4.1" in out.policy_clauses
    assert "4.2" in out.policy_clauses


def test_waiting_period_rejection():
    inp = AdjudicationInput(
        plan_code="FAMILY",
        sum_insured=Decimal("500000"),
        member_age_at_admission=35,
        first_policy_start_date=date(2026, 11, 1),
        admission_date=date(2026, 11, 10),
        discharge_date=date(2026, 11, 12),
        diagnosis="Dengue fever",
        claim_type="inpatient",
        room_rate_per_day=Decimal("4000"),
        room_days=2,
        is_icu_stay=False,
        line_items=[LineItemInput("Room rent", "room_rent", Decimal("8000"))],
    )
    out = adjudicate_claim(inp)
    assert out.decision == "reject"
    assert out.payable_amount == Decimal("0.00")
    assert "3.1" in out.policy_clauses
