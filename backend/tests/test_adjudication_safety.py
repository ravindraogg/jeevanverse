from datetime import date
from decimal import Decimal

import pytest

from app.services.adjudication.engine import (
    AdjudicationInput,
    LineItemInput,
    adjudicate_claim,
)


def base_input(**overrides) -> AdjudicationInput:
    values = dict(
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
            LineItemInput("Pharmacy", "pharmacy", Decimal("5300")),
        ],
    )
    values.update(overrides)
    return AdjudicationInput(**values)


@pytest.mark.parametrize(
    "overrides,expected_code",
    [
        ({"plan_code": ""}, "MISSING_POLICY_PLAN"),
        ({"plan_code": "UNKNOWN_PLAN"}, "UNKNOWN_POLICY_PLAN"),
        ({"sum_insured": None}, "MISSING_SUM_INSURED"),
        ({"first_policy_start_date": None}, "MISSING_POLICY_START_DATE"),
        ({"admission_date": None}, "MISSING_ADMISSION_DATE"),
        ({"discharge_date": None}, "MISSING_DISCHARGE_DATE"),
        ({"diagnosis": ""}, "MISSING_DIAGNOSIS"),
        ({"member_age_at_admission": None}, "MISSING_MEMBER_AGE"),
        ({"line_items": []}, "MISSING_LINE_ITEMS"),
    ],
)
def test_missing_policy_claim_evidence_queries_and_never_defaults(overrides, expected_code):
    out = adjudicate_claim(base_input(**overrides))
    assert out.decision == "query"
    assert out.payable_amount == Decimal("0.00")
    assert out.policy_version and out.rule_version
    assert expected_code in out.reason
    if out.line_results:
        assert all(lr.payable_amount == Decimal("0.00") for lr in out.line_results)
        assert any(expected_code in lr.reason_codes for lr in out.line_results)
        assert all(lr.reason_codes for lr in out.line_results)


def test_soap_policy_failure_is_explicit_query():
    out = adjudicate_claim(
        base_input(
            plan_code="",
            sum_insured=Decimal("0"),
            member_age_at_admission=None,
            first_policy_start_date=None,
            policy_lookup_error="SOAP policy lookup failed (TRANSPORT_ERROR)",
        )
    )
    assert out.decision == "query"
    assert "SOAP policy lookup failed" in out.reason
    assert out.payable_amount == Decimal("0.00")
    assert out.line_results and all(lr.payable_amount == Decimal("0.00") for lr in out.line_results)


def test_negative_billed_amount_cannot_create_negative_payable():
    out = adjudicate_claim(
        base_input(line_items=[LineItemInput("Room rent", "room_rent", Decimal("-100.00"))])
    )
    assert out.decision == "query"
    assert out.payable_amount == Decimal("0.00")
    assert "INVALID_NEGATIVE_AMOUNT" in out.reason


def test_waiting_period_rejection_has_claim_and_line_explanations():
    out = adjudicate_claim(
        base_input(
            first_policy_start_date=date(2026, 11, 1),
            admission_date=date(2026, 11, 10),
            discharge_date=date(2026, 11, 12),
            diagnosis="Dengue fever",
        )
    )
    assert out.decision == "reject"
    assert out.payable_amount == Decimal("0.00")
    assert out.total_deductions == out.total_billed
    assert len(out.line_results) == 3
    for line in out.line_results:
        assert line.payable_amount == Decimal("0.00")
        assert "WAITING_PERIOD_30_DAY" in line.reason_codes
        assert line.calculation_trace["waiting_period_rejection"] is True
    assert sum((lr.payable_amount for lr in out.line_results), Decimal("0.00")) == out.payable_amount


def test_24_month_specific_waiting_period_for_cataract():
    too_early = adjudicate_claim(
        base_input(
            first_policy_start_date=date(2024, 12, 1),
            admission_date=date(2026, 11, 1),
            discharge_date=date(2026, 11, 2),
            diagnosis="Cataract",
            line_items=[LineItemInput("Surgeon fees", "surgeon", Decimal("50000"))],
        )
    )
    assert too_early.decision == "reject"
    assert "WAITING_PERIOD_24_MONTH" in too_early.reason
    assert all("WAITING_PERIOD_24_MONTH" in lr.reason_codes for lr in too_early.line_results)

    eligible = adjudicate_claim(
        base_input(
            first_policy_start_date=date(2024, 11, 1),
            admission_date=date(2026, 11, 1),
            discharge_date=date(2026, 11, 2),
            diagnosis="Cataract",
            line_items=[LineItemInput("Implants", "implants", Decimal("20000"))],
        )
    )
    assert eligible.decision == "approve"
    assert eligible.payable_amount == Decimal("20000.00")


def test_accident_exempt_from_initial_30_day_waiting_period():
    out = adjudicate_claim(
        base_input(
            first_policy_start_date=date(2026, 11, 1),
            admission_date=date(2026, 11, 10),
            discharge_date=date(2026, 11, 12),
            diagnosis="Road accident fracture",
        )
    )
    assert out.decision != "reject"
    assert out.payable_amount > Decimal("0.00")


def test_sum_insured_cap_allocates_across_lines_and_reconciles_exactly():
    out = adjudicate_claim(
        base_input(
            member_age_at_admission=50,  # SMART copay does not apply below 61
            sum_insured=Decimal("50000.00"),
            room_rate_per_day=None,
            room_days=None,
            line_items=[
                LineItemInput("Surgeon fees", "surgeon", Decimal("60000.00")),
                LineItemInput("Implants", "implants", Decimal("40000.00")),
            ],
        )
    )
    assert out.decision == "partial"
    assert out.payable_amount == Decimal("50000.00")
    assert sum((lr.payable_amount for lr in out.line_results), Decimal("0.00")) == Decimal("50000.00")
    assert all(Decimal("0.00") <= lr.payable_amount <= lr.billed_amount for lr in out.line_results)
    assert "SUM_INSURED_CAP" in out.reason
    assert "SUM_INSURED_LIMIT" in out.policy_clauses
    assert all("SUM_INSURED_CAP" in lr.reason_codes for lr in out.line_results)
    assert out.total_deductions == out.total_billed - out.payable_amount


def test_paise_rounding_and_copay_line_sum_reconcile():
    out = adjudicate_claim(
        base_input(
            member_age_at_admission=65,  # SMART 10% copay
            sum_insured=Decimal("500000.00"),
            room_rate_per_day=None,
            room_days=None,
            diagnosis="Dengue fever",
            line_items=[
                LineItemInput("Pharmacy", "pharmacy", Decimal("100.01")),
                LineItemInput("Diagnostics", "diagnostics", Decimal("100.01")),
                LineItemInput("Consumables", "consumables", Decimal("100.01")),
            ],
        )
    )
    assert out.payable_amount == Decimal("270.03")
    assert sum((lr.payable_amount for lr in out.line_results), Decimal("0.00")) == out.payable_amount
    assert sum((lr.copay_amount for lr in out.line_results), Decimal("0.00")) == Decimal("30.00")
    assert all(lr.copay_amount == Decimal("10.00") for lr in out.line_results)
    assert all(lr.payable_amount == Decimal("90.01") for lr in out.line_results)
    assert out.total_billed == Decimal("300.03")
    assert out.total_deductions == Decimal("30.00")
