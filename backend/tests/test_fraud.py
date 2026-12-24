from datetime import date
from decimal import Decimal

from app.services.fraud.detector import run_fraud_checks


def test_detects_all_four_fraud_signals():
    signals = run_fraud_checks(
        claim_id="CLM-TEST",
        admission_date=date(2026, 11, 20),
        discharge_date=date(2026, 11, 18),  # impossible_dates
        stated_total=Decimal("50000"),
        line_item_sum=Decimal("45000"),  # total_mismatch
        patient_names=[("bill", "Ramesh Kumar"), ("id_card", "Suresh Patel")],  # name_age_mismatch
        ages=[("bill", 45), ("soap_core", 62)],
        bill_fingerprint="APO/123:50000",
        existing_fingerprints={"APO/123:50000": "CLM-OTHER"},  # duplicate_bill
        doc_hashes=["abc"],
        existing_doc_hashes={},
    )
    types = {s.signal_type for s in signals}
    assert types == {"duplicate_bill", "impossible_dates", "total_mismatch", "name_age_mismatch"}


def test_ignores_ocr_lookalike_name_I_vs_l():
    signals = run_fraud_checks(
        claim_id="CLM-OCR",
        admission_date=date(2026, 10, 14),
        discharge_date=date(2026, 10, 20),
        stated_total=Decimal("84900"),
        line_item_sum=Decimal("84900"),
        patient_names=[("IMG_7425.jpg:p1", "Naveen Iyer"), ("IMG_9146.jpg:p1", "Naveen lyer")],
        ages=[("IMG_7425.jpg:p1", 40), ("IMG_9146.jpg:p1", 40)],
        bill_fingerprint=None,
        existing_fingerprints={},
        doc_hashes=[],
        existing_doc_hashes={},
    )
    assert signals == []
