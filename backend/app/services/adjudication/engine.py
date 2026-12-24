from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

ZERO = Decimal("0.00")
RUPEE = Decimal("1")


def round_rupees(value: Decimal) -> Decimal:
    return value.quantize(RUPEE, rounding=ROUND_HALF_UP)


def round_paise(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


NON_PAYABLE_KEYWORDS = (
    "admission kit",
    "toiletries",
    "attendant",
    "documentation",
    "gloves",
    "diet charges",
    "telephone",
    "cosmetic",
)

PROPORTIONAL_CATEGORIES = {
    "nursing",
    "doctor_visit",
    "surgeon",
    "anaesthetist",
    "ot_charges",
}

SPECIFIC_WAITING_DIAGNOSES = (
    "cataract",
    "inguinal hernia",
    "knee replacement",
    "hysterectomy",
    "kidney stone",
)


@dataclass(frozen=True)
class PolicyRuleConfig:
    plan_code: str
    normal_room_limit_per_day: Decimal | None = None
    icu_room_limit_per_day: Decimal | None = None
    normal_room_limit_pct_si: Decimal | None = None
    icu_room_limit_pct_si: Decimal | None = None
    cataract_sub_limit: Decimal = Decimal("35000")
    copay_pct: Decimal = Decimal("0")
    copay_min_age: int | None = None
    # M7 extensible claim-type co-pay overrides: {"claim_type": Decimal("0.10")}
    claim_type_copay_overrides: dict[str, Decimal] = field(default_factory=dict)


POLICY_CONFIGS: dict[str, PolicyRuleConfig] = {
    "FAMILY": PolicyRuleConfig(
        plan_code="FAMILY",
        normal_room_limit_per_day=Decimal("6000"),
        icu_room_limit_per_day=Decimal("12000"),
        cataract_sub_limit=Decimal("35000"),
        copay_pct=Decimal("0"),
    ),
    "SENIOR": PolicyRuleConfig(
        plan_code="SENIOR",
        normal_room_limit_per_day=Decimal("5000"),
        icu_room_limit_per_day=Decimal("10000"),
        cataract_sub_limit=Decimal("30000"),
        copay_pct=Decimal("0.20"),
    ),
    "SMART": PolicyRuleConfig(
        plan_code="SMART",
        normal_room_limit_pct_si=Decimal("0.01"),
        icu_room_limit_pct_si=Decimal("0.02"),
        cataract_sub_limit=Decimal("40000"),
        copay_pct=Decimal("0.10"),
        copay_min_age=61,
    ),
}


@dataclass
class LineItemInput:
    description: str
    category: str
    billed_amount: Decimal
    is_icu: bool = False


@dataclass
class AdjudicationInput:
    plan_code: str
    sum_insured: Decimal
    member_age_at_admission: int | None
    first_policy_start_date: date | None
    admission_date: date | None
    discharge_date: date | None
    diagnosis: str | None
    claim_type: str
    room_rate_per_day: Decimal | None
    room_days: int | None
    is_icu_stay: bool
    line_items: list[LineItemInput]
    has_blocking_fraud_or_conflict: bool = False
    blocking_reasons: list[str] = field(default_factory=list)


@dataclass
class LineResultOutput:
    description: str
    category: str
    billed_amount: Decimal
    eligible_amount_before_limits: Decimal
    non_payable_amount: Decimal
    room_rent_proportional_deduction: Decimal
    sub_limit_deduction: Decimal
    copay_amount: Decimal
    payable_amount: Decimal
    reason_codes: list[str]
    rule_ids: list[str]
    policy_citations: list[dict]
    calculation_trace: dict


@dataclass
class AdjudicationOutput:
    decision: str
    reason: str
    total_billed: Decimal
    eligible_amount: Decimal
    total_deductions: Decimal
    payable_amount: Decimal
    policy_clauses: list[str]
    line_results: list[LineResultOutput]


def classify_line_category(description: str) -> str:
    low = description.lower()
    if any(kw in low for kw in NON_PAYABLE_KEYWORDS):
        return "non_payable"
    if "room" in low or "icu" in low or "bed" in low:
        return "room_rent"
    if "nursing" in low:
        return "nursing"
    if "doctor" in low or "consultation" in low or "visit" in low:
        return "doctor_visit"
    if "surgeon" in low or "surgery" in low:
        return "surgeon"
    if "anaesth" in low or "anesth" in low:
        return "anaesthetist"
    if "ot " in low or "operation theatre" in low or "theatre" in low:
        return "ot_charges"
    if "pharmacy" in low or "medicine" in low or "drug" in low:
        return "pharmacy"
    if "implant" in low or "iol" in low or "lens" in low:
        return "implants"
    if "consumable" in low or "surgical" in low:
        return "consumables"
    if "diagnostic" in low or "lab" in low or "x-ray" in low or "scan" in low or "investigation" in low:
        return "diagnostics"
    return "other"


def _months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + (end.month - start.month) - (1 if end.day < start.day else 0)


def adjudicate_claim(inp: AdjudicationInput) -> AdjudicationOutput:
    config = POLICY_CONFIGS.get(inp.plan_code.upper())
    if config is None:
        return AdjudicationOutput(
            decision="query",
            reason=f"Unknown policy plan '{inp.plan_code}'",
            total_billed=sum((li.billed_amount for li in inp.line_items), ZERO),
            eligible_amount=ZERO,
            total_deductions=ZERO,
            payable_amount=ZERO,
            policy_clauses=[],
            line_results=[],
        )

    total_billed = sum((li.billed_amount for li in inp.line_items), ZERO)
    clauses: list[str] = []
    reasons: list[str] = []

    if inp.has_blocking_fraud_or_conflict:
        reasons.extend(inp.blocking_reasons)

    # Waiting periods check (3.1 and 3.2)
    is_accident = "accident" in (inp.diagnosis or "").lower() or "fracture" in (inp.diagnosis or "").lower()
    if inp.first_policy_start_date and inp.admission_date:
        days_since_start = (inp.admission_date - inp.first_policy_start_date).days
        if days_since_start < 30 and not is_accident:
            clauses.append("3.1")
            return AdjudicationOutput(
                decision="reject",
                reason="Initial 30-day waiting period not met (clause 3.1)",
                total_billed=total_billed,
                eligible_amount=ZERO,
                total_deductions=total_billed,
                payable_amount=ZERO,
                policy_clauses=sorted(set(clauses)),
                line_results=[],
            )
        diag_low = (inp.diagnosis or "").lower()
        if any(cond in diag_low for cond in SPECIFIC_WAITING_DIAGNOSES):
            if _months_between(inp.first_policy_start_date, inp.admission_date) < 24:
                clauses.append("3.2")
                return AdjudicationOutput(
                    decision="reject",
                    reason="24-month specific waiting period not met (clause 3.2)",
                    total_billed=total_billed,
                    eligible_amount=ZERO,
                    total_deductions=total_billed,
                    payable_amount=ZERO,
                    policy_clauses=sorted(set(clauses)),
                    line_results=[],
                )

    # Room rent limit (4.1) and proportionate factor (4.2)
    if config.normal_room_limit_pct_si is not None:
        normal_limit = inp.sum_insured * config.normal_room_limit_pct_si
        icu_limit = inp.sum_insured * (config.icu_room_limit_pct_si or Decimal("0.02"))
    else:
        normal_limit = config.normal_room_limit_per_day or Decimal("6000")
        icu_limit = config.icu_room_limit_per_day or Decimal("12000")

    room_limit = icu_limit if inp.is_icu_stay else normal_limit
    prop_ratio = Decimal("1")
    room_exceeded = False
    if inp.room_rate_per_day and inp.room_rate_per_day > room_limit and inp.room_rate_per_day > ZERO:
        room_exceeded = True
        prop_ratio = room_limit / inp.room_rate_per_day
        clauses.extend(["4.1", "4.2"])

    # Step 1 & 2: Non-payables (5.1) + Room Rent (4.1/4.2)
    line_results: list[LineResultOutput] = []
    has_non_payable = False
    for li in inp.line_items:
        cat = li.category or classify_line_category(li.description)
        billed = li.billed_amount
        non_pay = ZERO
        room_ded = ZERO
        line_reasons: list[str] = []
        rule_ids: list[str] = []
        citations: list[dict] = []

        if cat == "non_payable":
            non_pay = billed
            eligible_before = ZERO
            after_room = ZERO
            has_non_payable = True
            line_reasons.append("NON_PAYABLE_ITEM")
            rule_ids.append("RULE_5_1_NON_PAYABLE")
            citations.append({"clause_id": "5.1", "summary": "Non-payable item excluded"})
        else:
            eligible_before = billed
            if room_exceeded and cat == "room_rent":
                after_room = billed * prop_ratio
                room_ded = billed - after_room
                line_reasons.append("ROOM_RENT_CAP")
                rule_ids.append("RULE_4_1_ROOM_LIMIT")
                citations.append({"clause_id": "4.1", "summary": f"Room rent capped at {room_limit}/day"})
            elif room_exceeded and cat in PROPORTIONAL_CATEGORIES:
                after_room = billed * prop_ratio
                room_ded = billed - after_room
                line_reasons.append("PROPORTIONAL_DEDUCTION")
                rule_ids.append("RULE_4_2_PROPORTIONAL")
                citations.append({"clause_id": "4.2", "summary": "Proportionate deduction applied"})
            else:
                after_room = billed

        line_results.append(
            LineResultOutput(
                description=li.description,
                category=cat,
                billed_amount=billed,
                eligible_amount_before_limits=eligible_before,
                non_payable_amount=non_pay,
                room_rent_proportional_deduction=round_paise(room_ded),
                sub_limit_deduction=ZERO,
                copay_amount=ZERO,
                payable_amount=after_room,
                reason_codes=line_reasons,
                rule_ids=rule_ids,
                policy_citations=citations,
                calculation_trace={
                    "billed": str(billed),
                    "prop_ratio": str(prop_ratio) if room_exceeded else "1",
                    "after_room": str(round_paise(after_room)),
                },
            )
        )

    if has_non_payable:
        clauses.append("5.1")

    admissible_after_room = sum((lr.payable_amount for lr in line_results), ZERO)

    # Step 3: Cataract sub-limit (4.3)
    sub_limit_applied = False
    is_cataract = "cataract" in (inp.diagnosis or "").lower()
    if is_cataract and admissible_after_room > config.cataract_sub_limit:
        sub_limit_applied = True
        clauses.append("4.3")
        excess = admissible_after_room - config.cataract_sub_limit
        scale = config.cataract_sub_limit / admissible_after_room
        for lr in line_results:
            if lr.payable_amount > ZERO:
                new_val = lr.payable_amount * scale
                lr.sub_limit_deduction = round_paise(lr.payable_amount - new_val)
                lr.payable_amount = new_val
                lr.reason_codes.append("CATARACT_SUB_LIMIT")
                lr.rule_ids.append("RULE_4_3_CATARACT")
                lr.policy_citations.append({"clause_id": "4.3", "summary": f"Cataract sub-limit INR {config.cataract_sub_limit}"})
        reasons.append(f"Cataract sub-limit INR {int(config.cataract_sub_limit):,} (clause 4.3)")
        admissible_after_sublimit = config.cataract_sub_limit
        _ = excess
    else:
        admissible_after_sublimit = admissible_after_room

    # Step 4: Co-pay (6.1 + M7 claim_type override)
    copay_pct = config.claim_type_copay_overrides.get(inp.claim_type, config.copay_pct)
    if config.copay_min_age is not None and inp.claim_type not in config.claim_type_copay_overrides:
        if inp.member_age_at_admission is not None and inp.member_age_at_admission >= config.copay_min_age:
            copay_pct = config.copay_pct
        else:
            copay_pct = ZERO

    copay_applied = False
    if copay_pct > ZERO and admissible_after_sublimit > ZERO:
        copay_applied = True
        clauses.append("6.1")
        for lr in line_results:
            if lr.payable_amount > ZERO:
                cp = lr.payable_amount * copay_pct
                lr.copay_amount = round_paise(cp)
                lr.payable_amount = lr.payable_amount - cp
                lr.reason_codes.append("COPAY_APPLIED")
                lr.rule_ids.append("RULE_6_1_COPAY")
                lr.policy_citations.append({"clause_id": "6.1", "summary": f"Co-pay {int(copay_pct * 100)}%"})
        reasons.append(f"Co-pay {int(copay_pct * 100)}% (clause 6.1)")

    raw_payable = sum((lr.payable_amount for lr in line_results), ZERO)
    # Clamp to Sum Insured
    if raw_payable > inp.sum_insured:
        raw_payable = inp.sum_insured

    final_payable = max(ZERO, round_rupees(raw_payable))
    for lr in line_results:
        lr.payable_amount = max(ZERO, round_paise(lr.payable_amount))

    eligible_amount = round_rupees(sum((lr.eligible_amount_before_limits for lr in line_results), ZERO))
    total_deductions = max(ZERO, total_billed - final_payable)

    # Decision mapping matching gold_set_20.json
    if inp.has_blocking_fraud_or_conflict:
        decision = "query"
    elif final_payable == ZERO:
        decision = "reject"
    elif room_exceeded or sub_limit_applied or copay_applied or final_payable < eligible_amount:
        decision = "partial"
    else:
        decision = "approve"

    if not reasons:
        reasons.append("Payable as per policy")
    elif inp.has_blocking_fraud_or_conflict:
        reasons.append("Payable as per policy")

    return AdjudicationOutput(
        decision=decision,
        reason="; ".join(reasons),
        total_billed=total_billed,
        eligible_amount=eligible_amount,
        total_deductions=total_deductions,
        payable_amount=final_payable,
        policy_clauses=sorted(set(clauses)),
        line_results=line_results,
    )
