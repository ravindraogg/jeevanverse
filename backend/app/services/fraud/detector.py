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
