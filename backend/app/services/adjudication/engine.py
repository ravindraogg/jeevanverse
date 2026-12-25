from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

ZERO = Decimal("0.00")
PAISE = Decimal("0.01")
POLICY_DOCUMENT_VERSION = "v1"
POLICY_RULE_VERSION = "rules-2026.1"
POLICY_RULE_VERSION_2026 = "rules-2026.1"
POLICY_RULE_VERSION_2027 = "rules-2027.1"
M7_EFFECTIVE_DATE = date(2027, 1, 1)
NON_NETWORK_COPAY_PCT = Decimal("0.15")
MAX_COMBINED_COPAY_PCT = Decimal("0.30")


def round_money(value: Decimal) -> Decimal:
    """Single monetary rounding policy: paise precision, ROUND_HALF_UP."""
    return Decimal(value).quantize(PAISE, rounding=ROUND_HALF_UP)


# Backwards-compatible aliases used by older callers/tests.
def round_paise(value: Decimal) -> Decimal:
    return round_money(value)


def round_rupees(value: Decimal) -> Decimal:
    return round_money(value)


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
    policy_lookup_error: str | None = None
    is_network_hospital: bool | None = None
    discharge_summary_text: str | None = None
    pinned_rule_version: str | None = None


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
    policy_version: str = POLICY_DOCUMENT_VERSION
    rule_version: str = POLICY_RULE_VERSION
    claim_type: str = "inpatient"
    copay_breakdown: dict = field(default_factory=dict)


def resolve_rule_version(admission_date: date | None, pinned_rule_version: str | None = None) -> str:
    """Resolve date-versioned rule set; pinned version takes precedence."""
    if pinned_rule_version in {POLICY_RULE_VERSION_2026, POLICY_RULE_VERSION_2027}:
        return pinned_rule_version
    if admission_date is not None and admission_date >= M7_EFFECTIVE_DATE:
        return POLICY_RULE_VERSION_2027
    return POLICY_RULE_VERSION_2026


def determine_claim_type(
    admission_date: date | None,
    discharge_date: date | None,
    discharge_summary_text: str | None,
    requested_claim_type: str | None,
    rule_version: str,
) -> str:
    """Determine claim type (`inpatient` | `daycare`).

    Day-care classification applies only under `rules-2027.1` for admissions
    on or after 2027-01-01 when discharge summary mentions day care/day-care
    or admission_date == discharge_date.
    """
    if rule_version != POLICY_RULE_VERSION_2027 or admission_date is None or admission_date < M7_EFFECTIVE_DATE:
        return "inpatient"
    summary_low = (discharge_summary_text or "").lower()
    if "day care" in summary_low or "day-care" in summary_low:
        return "daycare"
    if admission_date is not None and discharge_date is not None and admission_date == discharge_date:
        return "daycare"
    if (requested_claim_type or "").strip().lower() == "daycare":
        return "daycare"
    return "inpatient"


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


def _zero_line(li: LineItemInput, *, reason_codes: list[str], rule_ids: list[str], citations: list[dict], trace: dict) -> LineResultOutput:
    cat = li.category or classify_line_category(li.description)
    return LineResultOutput(
        description=li.description,
        category=cat,
        billed_amount=round_money(li.billed_amount),
        eligible_amount_before_limits=ZERO,
        non_payable_amount=ZERO,
        room_rent_proportional_deduction=ZERO,
        sub_limit_deduction=ZERO,
        copay_amount=ZERO,
        payable_amount=ZERO,
        reason_codes=list(reason_codes),
        rule_ids=list(rule_ids),
        policy_citations=[dict(c) for c in citations],
        calculation_trace=dict(trace),
    )


def _query_evidence_output(
    *,
    inp: AdjudicationInput,
    missing_reasons: list[str],
    missing_codes: list[str],
    rule_version: str = POLICY_RULE_VERSION_2026,
    claim_type: str = "inpatient",
    copay_breakdown: dict | None = None,
) -> AdjudicationOutput:
    total_billed = round_money(sum((round_money(li.billed_amount) for li in inp.line_items), ZERO))
    line_results = [
        _zero_line(
            li,
            reason_codes=missing_codes + ["NOT_ADJUDICATED_MISSING_EVIDENCE"],
            rule_ids=["RULE_EVIDENCE_REQUIRED"],
            citations=[{"clause_id": "EVIDENCE_REQUIRED", "summary": "Claim requires policy evidence / human query"}],
            trace={
                "billed": str(round_money(li.billed_amount)),
                "status": "query",
                "missing_evidence": missing_reasons,
                "not_adjudicated": True,
            },
        )
        for li in inp.line_items
    ]
    return AdjudicationOutput(
        decision="query",
        reason=(
            f"Claim type: {claim_type}; Policy evidence incomplete - query required [{', '.join(missing_codes)}]: "
            + "; ".join(missing_reasons)
        ),
        total_billed=total_billed,
        eligible_amount=ZERO,
        total_deductions=ZERO,
        payable_amount=ZERO,
        policy_clauses=["EVIDENCE_REQUIRED"],
        line_results=line_results,
        rule_version=rule_version,
        claim_type=claim_type,
        copay_breakdown=copay_breakdown or {},
    )


def _allocate_cap(
    line_results: list[LineResultOutput],
    cap: Decimal,
    *,
    deduction_attr: str,
    reason_code: str,
    rule_id: str,
    citation: dict,
) -> Decimal:
    """Allocate a cap across positive payable lines with exact reconciliation."""
    active = [lr for lr in line_results if lr.payable_amount > ZERO]
    current_sum = sum((lr.payable_amount for lr in active), ZERO)
    cap = max(ZERO, round_money(cap))
    if not active or cap >= current_sum:
        return current_sum
    remaining_cap = cap
    remaining_sum = current_sum
    for idx, lr in enumerate(active):
        old = lr.payable_amount
        if idx == len(active) - 1:
            new_val = max(ZERO, min(old, remaining_cap))
        else:
            if remaining_sum <= ZERO:
                new_val = ZERO
            else:
                proposed = round_money(remaining_cap * old / remaining_sum)
                new_val = max(ZERO, min(old, remaining_cap, proposed))
        deduction = round_money(old - new_val)
        setattr(lr, deduction_attr, round_money(getattr(lr, deduction_attr) + deduction))
        lr.payable_amount = round_money(new_val)
        if new_val != old:
            lr.reason_codes.append(reason_code)
            lr.rule_ids.append(rule_id)
            lr.policy_citations.append(dict(citation))
        trace = dict(lr.calculation_trace)
        trace[reason_code.lower()] = {
            "before": str(old),
            "deduction": str(deduction),
            "after": str(lr.payable_amount),
        }
        lr.calculation_trace = trace
        remaining_cap = round_money(remaining_cap - lr.payable_amount)
        remaining_sum = round_money(remaining_sum - old)
    return round_money(sum((lr.payable_amount for lr in line_results), ZERO))


def adjudicate_claim(inp: AdjudicationInput) -> AdjudicationOutput:
    rule_version = resolve_rule_version(inp.admission_date, inp.pinned_rule_version)
    is_m7_active = rule_version == POLICY_RULE_VERSION_2027
    effective_claim_type = determine_claim_type(
        inp.admission_date,
        inp.discharge_date,
        inp.discharge_summary_text,
        inp.claim_type,
        rule_version,
    )

    # ------------------------------------------------------------------
    # Required-evidence gate: never infer plan, sum insured, start date,
    # diagnosis, age, or (under M7) hospital network status from defaults.
    # ------------------------------------------------------------------
    missing_reasons: list[str] = []
    missing_codes: list[str] = []
    if inp.policy_lookup_error:
        missing_reasons.append(inp.policy_lookup_error)
        missing_codes.append("POLICY_LOOKUP_FAILED")
    plan_key = (inp.plan_code or "").strip().upper()
    config = POLICY_CONFIGS.get(plan_key)
    if not plan_key:
        missing_reasons.append("missing policy plan")
        missing_codes.append("MISSING_POLICY_PLAN")
    elif config is None:
        missing_reasons.append(f"unknown policy plan '{inp.plan_code}'")
        missing_codes.append("UNKNOWN_POLICY_PLAN")
    if inp.sum_insured is None or Decimal(inp.sum_insured) <= ZERO:
        missing_reasons.append("missing or invalid sum insured")
        missing_codes.append("MISSING_SUM_INSURED")
    if inp.first_policy_start_date is None:
        missing_reasons.append("missing first policy start date")
        missing_codes.append("MISSING_POLICY_START_DATE")
    if inp.admission_date is None:
        missing_reasons.append("missing admission date")
        missing_codes.append("MISSING_ADMISSION_DATE")
    if inp.discharge_date is None:
        missing_reasons.append("missing discharge date")
        missing_codes.append("MISSING_DISCHARGE_DATE")
    if not (inp.diagnosis or "").strip():
        missing_reasons.append("missing diagnosis")
        missing_codes.append("MISSING_DIAGNOSIS")
    if inp.member_age_at_admission is None:
        missing_reasons.append("missing member age at admission")
        missing_codes.append("MISSING_MEMBER_AGE")
    if not (inp.claim_type or "").strip():
        missing_reasons.append("missing claim type")
        missing_codes.append("MISSING_CLAIM_TYPE")
    if is_m7_active and inp.is_network_hospital is None:
        missing_reasons.append("missing hospital network status")
        missing_codes.append("MISSING_NETWORK_STATUS")
    if not inp.line_items:
        missing_reasons.append("missing bill line items / billed amount")
        missing_codes.append("MISSING_LINE_ITEMS")
    if any(Decimal(li.billed_amount) < ZERO for li in inp.line_items):
        missing_reasons.append("negative billed line item amount")
        missing_codes.append("INVALID_NEGATIVE_AMOUNT")
    if missing_reasons or config is None:
        return _query_evidence_output(
            inp=inp,
            missing_reasons=missing_reasons,
            missing_codes=missing_codes,
            rule_version=rule_version,
            claim_type=effective_claim_type,
            copay_breakdown={
                "rule_version": rule_version,
                "claim_type": effective_claim_type,
                "is_network_hospital": inp.is_network_hospital,
                "base_copay_pct": 0.0,
                "non_network_copay_pct": 0.0,
                "combined_copay_pct": 0.0,
                "final_copay_pct": 0.0,
                "capped_at_30_pct": False,
            },
        )

    # Normalize all monetary inputs once.
    normalized_lines: list[LineItemInput] = [
        LineItemInput(
            description=li.description,
            category=li.category or classify_line_category(li.description),
            billed_amount=round_money(max(ZERO, Decimal(li.billed_amount))),
            is_icu=li.is_icu,
        )
        for li in inp.line_items
    ]
    normalized_input = AdjudicationInput(
        **{
            **inp.__dict__,
            "plan_code": plan_key,
            "sum_insured": round_money(Decimal(inp.sum_insured)),
            "line_items": normalized_lines,
        }
    )
    inp = normalized_input
    assert config is not None

    total_billed = round_money(sum((li.billed_amount for li in inp.line_items), ZERO))
    clauses: list[str] = []
    reasons: list[str] = []

    if inp.has_blocking_fraud_or_conflict:
        reasons.extend(inp.blocking_reasons or ["Blocking fraud/conflict signal requires review"])

    # Waiting periods check (3.1 and 3.2) — all dates are known here.
    is_accident = "accident" in (inp.diagnosis or "").lower() or "fracture" in (inp.diagnosis or "").lower()
    reject_reason: str | None = None
    reject_code: str | None = None
    reject_rule: str | None = None
    reject_clause: str | None = None
    if inp.first_policy_start_date and inp.admission_date:
        days_since_start = (inp.admission_date - inp.first_policy_start_date).days
        if days_since_start < 30 and not is_accident:
            reject_reason = "Initial 30-day waiting period not met (clause 3.1) [WAITING_PERIOD_30_DAY]"
            reject_code = "WAITING_PERIOD_30_DAY"
            reject_rule = "RULE_3_1_WAITING_30_DAY"
            reject_clause = "3.1"
        else:
            diag_low = (inp.diagnosis or "").lower()
            if any(cond in diag_low for cond in SPECIFIC_WAITING_DIAGNOSES) and _months_between(
                inp.first_policy_start_date, inp.admission_date
            ) < 24:
                reject_reason = "24-month specific waiting period not met (clause 3.2) [WAITING_PERIOD_24_MONTH]"
                reject_code = "WAITING_PERIOD_24_MONTH"
                reject_rule = "RULE_3_2_WAITING_24_MONTH"
                reject_clause = "3.2"
    if reject_reason and reject_code and reject_rule and reject_clause:
        clauses.append(reject_clause)
        line_results = [
            _zero_line(
                li,
                reason_codes=[reject_code, "WAITING_PERIOD_REJECTION"],
                rule_ids=[reject_rule],
                citations=[{"clause_id": reject_clause, "summary": reject_reason}],
                trace={
                    "billed": str(li.billed_amount),
                    "waiting_period_rejection": True,
                    "rejection_reason": reject_reason,
                    "deduction": str(li.billed_amount),
                    "final_payable": "0.00",
                },
            )
            for li in inp.line_items
        ]
        return AdjudicationOutput(
            decision="reject",
            reason=f"Claim type: {effective_claim_type}; {reject_reason}",
            total_billed=total_billed,
            eligible_amount=ZERO,
            total_deductions=total_billed,
            payable_amount=ZERO,
            policy_clauses=sorted(set(clauses)),
            line_results=line_results,
            rule_version=rule_version,
            claim_type=effective_claim_type,
            copay_breakdown={
                "rule_version": rule_version,
                "claim_type": effective_claim_type,
                "is_network_hospital": inp.is_network_hospital,
                "base_copay_pct": 0.0,
                "non_network_copay_pct": 0.0,
                "combined_copay_pct": 0.0,
                "final_copay_pct": 0.0,
                "capped_at_30_pct": False,
            },
        )

    # Room rent limit (4.1) and proportionate factor (4.2).
    # Under M7 (rules-2027.1), day-care claims skip room-rent capping and
    # proportional room-rent deductions while keeping all other exclusions.
    is_daycare_m7 = is_m7_active and effective_claim_type == "daycare"
    if config.normal_room_limit_pct_si is not None:
        normal_limit = round_money(inp.sum_insured * config.normal_room_limit_pct_si)
        icu_limit = round_money(inp.sum_insured * (config.icu_room_limit_pct_si or Decimal("0.02")))
    else:
        normal_limit = round_money(config.normal_room_limit_per_day or Decimal("6000"))
        icu_limit = round_money(config.icu_room_limit_per_day or Decimal("12000"))

    room_limit = icu_limit if inp.is_icu_stay else normal_limit
    prop_ratio = Decimal("1")
    room_exceeded = False
    if (
        not is_daycare_m7
        and inp.room_rate_per_day
        and inp.room_rate_per_day > room_limit
        and inp.room_rate_per_day > ZERO
    ):
        room_exceeded = True
        prop_ratio = room_limit / Decimal(inp.room_rate_per_day)
        clauses.extend(["4.1", "4.2"])
    elif is_daycare_m7:
        reasons.append("Day-care claim: room-rent cap and proportional deduction exempted (M7)")

    # Step 1 & 2: Non-payables (5.1) + Room Rent (4.1/4.2)
    line_results: list[LineResultOutput] = []
    has_non_payable = False
    for li in inp.line_items:
        cat = li.category or classify_line_category(li.description)
        billed = round_money(li.billed_amount)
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
                after_room = round_money(billed * prop_ratio)
                room_ded = round_money(billed - after_room)
                line_reasons.append("ROOM_RENT_CAP")
                rule_ids.append("RULE_4_1_ROOM_LIMIT")
                citations.append({"clause_id": "4.1", "summary": f"Room rent capped at {room_limit}/day"})
            elif room_exceeded and cat in PROPORTIONAL_CATEGORIES:
                after_room = round_money(billed * prop_ratio)
                room_ded = round_money(billed - after_room)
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
                room_rent_proportional_deduction=room_ded,
                sub_limit_deduction=ZERO,
                copay_amount=ZERO,
                payable_amount=round_money(after_room),
                reason_codes=line_reasons,
                rule_ids=rule_ids,
                policy_citations=citations,
                calculation_trace={
                    "billed": str(billed),
                    "prop_ratio": str(prop_ratio) if room_exceeded else "1",
                    "after_room": str(round_money(after_room)),
                },
            )
        )

    if has_non_payable:
        clauses.append("5.1")

    admissible_after_room = round_money(sum((lr.payable_amount for lr in line_results), ZERO))

    # Step 3: Cataract sub-limit (4.3) — cap allocation scales and reconciles.
    sub_limit_applied = False
    is_cataract = "cataract" in (inp.diagnosis or "").lower()
    if is_cataract and admissible_after_room > config.cataract_sub_limit:
        sub_limit_applied = True
        clauses.append("4.3")
        admissible_after_sublimit = _allocate_cap(
            line_results,
            config.cataract_sub_limit,
            deduction_attr="sub_limit_deduction",
            reason_code="CATARACT_SUB_LIMIT",
            rule_id="RULE_4_3_CATARACT",
            citation={"clause_id": "4.3", "summary": f"Cataract sub-limit INR {config.cataract_sub_limit}"},
        )
        reasons.append(f"Cataract sub-limit INR {int(config.cataract_sub_limit):,} (clause 4.3)")
    else:
        admissible_after_sublimit = admissible_after_room

    # Step 4: Co-pay (6.1 age/plan + M7 non-network 15% capped at 30%).
    base_copay_pct = config.claim_type_copay_overrides.get(effective_claim_type, config.copay_pct)
    if config.copay_min_age is not None and effective_claim_type not in config.claim_type_copay_overrides:
        if inp.member_age_at_admission is not None and inp.member_age_at_admission >= config.copay_min_age:
            base_copay_pct = config.copay_pct
        else:
            base_copay_pct = ZERO

    non_network_copay_pct = (
        NON_NETWORK_COPAY_PCT if (is_m7_active and inp.is_network_hospital is False) else ZERO
    )
    combined_copay_pct = base_copay_pct + non_network_copay_pct
    copay_capped = is_m7_active and combined_copay_pct > MAX_COMBINED_COPAY_PCT
    copay_pct = min(MAX_COMBINED_COPAY_PCT, combined_copay_pct) if is_m7_active else base_copay_pct

    copay_breakdown = {
        "rule_version": rule_version,
        "claim_type": effective_claim_type,
        "is_network_hospital": inp.is_network_hospital,
        "base_copay_pct": float(base_copay_pct),
        "non_network_copay_pct": float(non_network_copay_pct),
        "combined_copay_pct": float(combined_copay_pct),
        "final_copay_pct": float(copay_pct),
        "capped_at_30_pct": copay_capped,
    }

    copay_applied = False
    if copay_pct > ZERO and admissible_after_sublimit > ZERO:
        copay_applied = True
        if base_copay_pct > ZERO:
            clauses.append("6.1")
        if non_network_copay_pct > ZERO:
            clauses.append("6.2")
        for lr in line_results:
            if lr.payable_amount > ZERO:
                before = lr.payable_amount
                cp = round_money(before * copay_pct)
                cp = min(cp, before)
                lr.copay_amount = round_money(cp)
                lr.payable_amount = round_money(max(ZERO, before - cp))
                lr.reason_codes.append("COPAY_APPLIED")
                if non_network_copay_pct > ZERO:
                    lr.reason_codes.append("NON_NETWORK_COPAY")
                    lr.rule_ids.append("RULE_6_2_NON_NETWORK_COPAY")
                    lr.policy_citations.append(
                        {"clause_id": "6.2", "summary": "Non-network hospital +15% co-pay (30% total cap)"}
                    )
                if base_copay_pct > ZERO:
                    lr.rule_ids.append("RULE_6_1_COPAY")
                    lr.policy_citations.append({"clause_id": "6.1", "summary": f"Co-pay {int(base_copay_pct * 100)}%"})
                trace = dict(lr.calculation_trace)
                trace["copay"] = {
                    "before": str(before),
                    "base_pct": str(base_copay_pct),
                    "non_network_pct": str(non_network_copay_pct),
                    "combined_pct": str(combined_copay_pct),
                    "pct": str(copay_pct),
                    "capped_at_30_pct": copay_capped,
                    "copay_amount": str(lr.copay_amount),
                    "after": str(lr.payable_amount),
                }
                lr.calculation_trace = trace
        if non_network_copay_pct > ZERO and base_copay_pct > ZERO:
            cap_note = " (capped at 30%)" if copay_capped else ""
            reasons.append(
                f"Co-pay {int(copay_pct * 100)}% = {int(base_copay_pct * 100)}% age/plan + "
                f"15% non-network{cap_note} (clauses 6.1, 6.2)"
            )
        elif non_network_copay_pct > ZERO:
            reasons.append("Non-network hospital co-pay 15% (clause 6.2)")
        else:
            reasons.append(f"Co-pay {int(copay_pct * 100)}% (clause 6.1)")

    raw_payable = round_money(sum((lr.payable_amount for lr in line_results), ZERO))

    # Clamp to Sum Insured with exact allocation across line items.
    sum_insured_clamped = False
    if raw_payable > inp.sum_insured:
        sum_insured_clamped = True
        _allocate_cap(
            line_results,
            inp.sum_insured,
            deduction_attr="sub_limit_deduction",
            reason_code="SUM_INSURED_CAP",
            rule_id="RULE_SUM_INSURED_CAP",
            citation={"clause_id": "SUM_INSURED_LIMIT", "summary": "Payable capped at policy sum insured"},
        )
        clauses.append("SUM_INSURED_LIMIT")
        reasons.append(f"Sum insured cap INR {inp.sum_insured:,} applied [SUM_INSURED_CAP]")

    # Final reconciliation: every line is paise-rounded and payable equals
    # the exact sum of line payables (never a separately rounded total).
    for lr in line_results:
        lr.payable_amount = round_money(max(ZERO, lr.payable_amount))
        lr.non_payable_amount = round_money(max(ZERO, lr.non_payable_amount))
        lr.room_rent_proportional_deduction = round_money(max(ZERO, lr.room_rent_proportional_deduction))
        lr.sub_limit_deduction = round_money(max(ZERO, lr.sub_limit_deduction))
        lr.copay_amount = round_money(max(ZERO, lr.copay_amount))
    final_payable = round_money(sum((lr.payable_amount for lr in line_results), ZERO))

    eligible_amount = round_money(
        sum((lr.eligible_amount_before_limits for lr in line_results), ZERO)
    )
    total_deductions = round_money(max(ZERO, total_billed - final_payable))

    # Decision mapping matching gold_set_20.json
    if inp.has_blocking_fraud_or_conflict:
        decision = "query"
    elif final_payable == ZERO:
        decision = "reject"
    elif (
        room_exceeded
        or sub_limit_applied
        or copay_applied
        or sum_insured_clamped
        or final_payable < eligible_amount
    ):
        decision = "partial"
    else:
        decision = "approve"

    if not reasons:
        reasons.append("Payable as per policy")

    final_reason = f"Claim type: {effective_claim_type}; " + "; ".join(reasons)

    return AdjudicationOutput(
        decision=decision,
        reason=final_reason,
        total_billed=total_billed,
        eligible_amount=eligible_amount,
        total_deductions=total_deductions,
        payable_amount=final_payable,
        policy_clauses=sorted(set(clauses)),
        line_results=line_results,
        rule_version=rule_version,
        claim_type=effective_claim_type,
        copay_breakdown=copay_breakdown,
    )
