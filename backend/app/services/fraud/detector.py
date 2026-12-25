from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher
import re


@dataclass
class FraudSignalCandidate:
    signal_type: str
    severity: str
    confidence: float
    detection_method: str
    explanation: str
    evidence_json: dict


def _normalize_name(name: str | None) -> str:
    if not name:
        return ""
    cleaned = re.sub(r"[^a-z\s]", "", name.lower())
    return " ".join(cleaned.split())


def _ocr_canonical(name: str) -> str:
    """Fold common single-character OCR confusables (l/I/1, rn/m, 0/o)."""
    return name.replace("1", "i").replace("l", "i").replace("0", "o")


def _format_source(src: str) -> str:
    if ":p" in src:
        fname, pnum = src.rsplit(":p", 1)
        return f"{fname} (Page {pnum})"
    if src == "soap_core":
        return "SOAP Core policy record"
    return src


def _names_match(a: str | None, b: str | None) -> bool:
    na, nb = _normalize_name(a), _normalize_name(b)
    if not na or not nb:
        return True
    if na == nb or _ocr_canonical(na) == _ocr_canonical(nb):
        return True
    if SequenceMatcher(None, na, nb).ratio() >= 0.88:
        return True
    ta, tb = set(na.split()), set(nb.split())
    if not ta or not tb:
        return True
    overlap = len(ta & tb) / max(len(ta), len(tb))
    return overlap >= 0.6


def _normalize_bill_no(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _parse_bill_fingerprint(value: str | None) -> tuple[str | None, Decimal | None]:
    if not value or ":" not in value:
        return None, None
    bill_no, amount_raw = value.rsplit(":", 1)
    try:
        return bill_no.strip(), Decimal(amount_raw.replace(",", ""))
    except Exception:
        return bill_no.strip(), None


def _text_shingles(text: str, size: int = 5) -> set[tuple[str, ...]]:
    tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    if len(tokens) < 20:
        return set()
    return {tuple(tokens[i : i + size]) for i in range(len(tokens) - size + 1)}


def find_near_duplicates(
    *,
    claim_id: str,
    bill_fingerprint: str | None,
    admission_date: date | None,
    stated_total: Decimal | None,
    text: str,
    prior_claims: list[dict],
    threshold: float = 0.85,
    max_candidates: int = 3,
) -> list[dict]:
    """Tenant-scoped near-duplicate candidate finder (review signal only).

    Uses fuzzy bill identity and high-threshold 5-token shingle Jaccard text
    similarity. Exact fingerprint/hash matches are handled separately.
    """
    current_bill_no, current_amount = _parse_bill_fingerprint(bill_fingerprint)
    current_norm = _normalize_bill_no(current_bill_no or "")
    current_shingles = _text_shingles(text)
    candidates: list[dict] = []

    for prior in prior_claims:
        other_id = prior.get("claim_id")
        if not other_id or other_id == claim_id:
            continue
        similarity = 0.0
        basis: str | None = None
        details: dict = {"matching_claim_id": other_id}
        prior_fp = prior.get("bill_fingerprint")
        prior_bill_no, prior_amount = _parse_bill_fingerprint(prior_fp)
        if prior_fp and prior_fp != bill_fingerprint and current_norm and prior_bill_no:
            prior_norm = _normalize_bill_no(prior_bill_no)
            if current_amount is not None and prior_amount is not None and prior_amount > 0:
                denom = max(current_amount, prior_amount, Decimal("1"))
                amount_diff_ratio = float(abs(current_amount - prior_amount) / denom)
                if current_norm == prior_norm and amount_diff_ratio <= 0.02:
                    similarity = max(similarity, 1.0 - amount_diff_ratio)
                    basis = "fuzzy_bill_identity"
                    details.update({"bill_number_similarity": 1.0, "amount_diff_ratio": round(amount_diff_ratio, 4)})
                elif amount_diff_ratio <= 0.005:
                    bill_similarity = SequenceMatcher(None, current_norm, prior_norm).ratio()
                    if bill_similarity >= 0.75:
                        similarity = max(similarity, bill_similarity)
                        basis = "similar_bill_identity"
                        details.update(
                            {
                                "bill_number_similarity": round(bill_similarity, 3),
                                "amount_diff_ratio": round(amount_diff_ratio, 4),
                            }
                        )

        if current_shingles and prior.get("text"):
            prior_shingles = _text_shingles(str(prior["text"]))
            if prior_shingles:
                union = current_shingles | prior_shingles
                jaccard = len(current_shingles & prior_shingles) / len(union) if union else 0.0
                prior_total = prior.get("stated_total")
                totals_compatible = True
                if stated_total is not None and prior_total is not None:
                    try:
                        prior_dec = Decimal(str(prior_total))
                        denom = max(abs(stated_total), abs(prior_dec), Decimal("1"))
                        totals_compatible = abs(stated_total - prior_dec) / denom <= Decimal("0.005")
                    except Exception:
                        totals_compatible = False
                effective_threshold = threshold if totals_compatible else 0.95
                if jaccard >= effective_threshold and jaccard > similarity:
                    similarity = jaccard
                    basis = "text_shingle_jaccard"
                    details.update({"text_similarity": round(jaccard, 4), "text_threshold": effective_threshold})

        if basis and similarity >= threshold:
            details.update(
                {
                    "similarity": round(similarity, 4),
                    "threshold": threshold,
                    "match_basis": basis,
                    "candidate_bill_fingerprint": prior_fp,
                    "candidate_claim_id": other_id,
                }
            )
            candidates.append(details)

    candidates.sort(key=lambda c: float(c.get("similarity", 0.0)), reverse=True)
    return candidates[:max_candidates]


def run_fraud_checks(
    *,
    claim_id: str,
    admission_date: date | None,
    discharge_date: date | None,
    stated_total: Decimal | None,
    line_item_sum: Decimal,
    patient_names: list[tuple[str, str]],
    ages: list[tuple[str, int]],
    bill_fingerprint: str | None,
    existing_fingerprints: dict[str, str],
    doc_hashes: list[str],
    existing_doc_hashes: dict[str, str],
    near_duplicate_candidates: list[dict] | None = None,
) -> list[FraudSignalCandidate]:
    signals: list[FraudSignalCandidate] = []

    # 1. duplicate_bill (exact hash or bill fingerprint across other claims)
    for h in doc_hashes:
        other_claim = existing_doc_hashes.get(h)
        if other_claim and other_claim != claim_id:
            signals.append(
                FraudSignalCandidate(
                    signal_type="duplicate_bill",
                    severity="high",
                    confidence=0.99,
                    detection_method="sha256_exact",
                    explanation=f"Document hash matches existing claim {other_claim}.",
                    evidence_json={"matching_claim_id": other_claim, "sha256": h},
                )
            )
            break
    else:
        if bill_fingerprint:
            other_claim = existing_fingerprints.get(bill_fingerprint)
            if other_claim and other_claim != claim_id:
                signals.append(
                    FraudSignalCandidate(
                        signal_type="duplicate_bill",
                        severity="high",
                        confidence=0.92,
                        detection_method="bill_fingerprint",
                        explanation=f"Bill number/provider/amount matches existing claim {other_claim}.",
                        evidence_json={"matching_claim_id": other_claim, "fingerprint": bill_fingerprint},
                    )
                )

    if not any(s.signal_type == "duplicate_bill" for s in signals) and near_duplicate_candidates:
        candidate = near_duplicate_candidates[0]
        similarity = float(candidate.get("similarity", 0.0))
        signals.append(
            FraudSignalCandidate(
                signal_type="duplicate_bill",
                severity="medium",
                confidence=round(min(0.89, max(0.70, similarity * 0.95)), 3),
                detection_method=f"near_duplicate_{candidate.get('match_basis', 'similarity')}",
                explanation=(
                    f"Near-duplicate bill candidate matches existing claim {candidate.get('matching_claim_id')} "
                    f"(similarity {similarity:.3f}; review required, not automatic rejection)."
                ),
                evidence_json={**candidate, "similarity_threshold": candidate.get("threshold")},
            )
        )

    # 2. impossible_dates
    if admission_date and discharge_date and discharge_date < admission_date:
        signals.append(
            FraudSignalCandidate(
                signal_type="impossible_dates",
                severity="high",
                confidence=0.98,
                detection_method="date_chronology",
                explanation=f"Discharge date ({discharge_date}) is before admission date ({admission_date}).",
                evidence_json={
                    "admission_date": admission_date.isoformat(),
                    "discharge_date": discharge_date.isoformat(),
                },
            )
        )

    # 3. total_mismatch
    if stated_total is not None and line_item_sum > Decimal("0"):
        diff = abs(stated_total - line_item_sum)
        if diff > Decimal("1.00"):
            signals.append(
                FraudSignalCandidate(
                    signal_type="total_mismatch",
                    severity="high",
                    confidence=0.96,
                    detection_method="arithmetic_reconciliation",
                    explanation=(
                        f"Stated bill total (INR {stated_total}) does not match "
                        f"sum of line items (INR {line_item_sum})."
                    ),
                    evidence_json={
                        "stated_total": str(stated_total),
                        "line_item_sum": str(line_item_sum),
                        "difference": str(diff),
                    },
                )
            )

    # 4. name_age_mismatch
    unique_names = [(src, n) for src, n in patient_names if n and n.strip()]
    if len(unique_names) >= 2:
        base_src, base_name = unique_names[0]
        for src, name in unique_names[1:]:
            if not _names_match(base_name, name):
                signals.append(
                    FraudSignalCandidate(
                        signal_type="name_age_mismatch",
                        severity="high",
                        confidence=0.90,
                        detection_method="identity_cross_check",
                        explanation=(
                            f"Patient name differs between {_format_source(base_src)} ('{base_name}') "
                            f"and {_format_source(src)} ('{name}')."
                        ),
                        evidence_json={"sources": unique_names},
                    )
                )
                break

    if len(ages) >= 2:
        age_vals = [a for _, a in ages]
        if max(age_vals) - min(age_vals) > 2:
            signals.append(
                FraudSignalCandidate(
                    signal_type="name_age_mismatch",
                    severity="medium",
                    confidence=0.88,
                    detection_method="age_cross_check",
                    explanation=f"Patient age mismatch across documents/core: {ages}.",
                    evidence_json={"ages": ages},
                )
            )

    return signals
