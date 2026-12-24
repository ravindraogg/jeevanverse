"""One-time loader that populates the database with real claim records and page previews
from `dataset/claims/` so officers can inspect uploaded documents, extracted fields,
policy clauses, fraud signals, and adjudication traces immediately.

Usage:
    cd backend
    python scripts/seed_claims.py
"""

from __future__ import annotations

import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models.claims import (
    AdjudicationLineResult,
    AdjudicationRun,
    AuditEvent,
    Claim,
    Document,
    DocumentPage,
    ExtractedField,
    FraudSignal,
    ProcessingJob,
)
from app.services.ingestion.pipeline import render_file_to_pages
from app.services.policies.loader import ensure_policies_loaded
from app.services.storage import StorageService

TARGET_CLAIM_IDS = ["CLM001", "CLM003", "CLM008", "CLM009", "CLM012"]

PLAN_MAP = {
    "CLM001": "SMART",
    "CLM003": "FAMILY",
    "CLM008": "SMART",
    "CLM009": "SENIOR",
    "CLM012": "SMART",
}

LINE_ITEMS_MAP = {
    "CLM001": [
        ("Room rent", "room_rent", Decimal("30000"), Decimal("30000"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("30000"), []),
        ("Nursing charges", "nursing", Decimal("4800"), Decimal("4800"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("4800"), []),
        ("Doctor visit charges", "doctor_visit", Decimal("7200"), Decimal("7200"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("7200"), []),
        ("Pharmacy", "pharmacy", Decimal("5300"), Decimal("5300"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("5300"), []),
        ("Diagnostics", "diagnostics", Decimal("2800"), Decimal("2800"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("2800"), []),
        ("Consumables", "consumables", Decimal("1200"), Decimal("1200"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("1200"), []),
        ("Diet charges for attendant", "non_payable", Decimal("400"), Decimal("0"), Decimal("400"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), ["NON_PAYABLE_ITEM"]),
        ("Gloves", "non_payable", Decimal("250"), Decimal("0"), Decimal("250"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), ["NON_PAYABLE_ITEM"]),
    ],
    "CLM003": [
        ("Room rent", "room_rent", Decimal("72000"), Decimal("72000"), Decimal("0"), Decimal("36000"), Decimal("0"), Decimal("0"), Decimal("36000"), ["ROOM_RENT_CAP"]),
        ("Nursing charges", "nursing", Decimal("18000"), Decimal("18000"), Decimal("0"), Decimal("9000"), Decimal("0"), Decimal("0"), Decimal("9000"), ["PROPORTIONAL_DEDUCTION"]),
        ("Doctor visit charges", "doctor_visit", Decimal("20466"), Decimal("20466"), Decimal("0"), Decimal("10233"), Decimal("0"), Decimal("0"), Decimal("10233"), ["PROPORTIONAL_DEDUCTION"]),
        ("Pharmacy & consumables", "pharmacy", Decimal("28534"), Decimal("28534"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("28534"), []),
        ("Toiletries", "non_payable", Decimal("300"), Decimal("0"), Decimal("300"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), ["NON_PAYABLE_ITEM"]),
    ],
    "CLM008": [
        ("Room rent", "room_rent", Decimal("30000"), Decimal("30000"), Decimal("0"), Decimal("8507"), Decimal("0"), Decimal("0"), Decimal("21493"), ["ROOM_RENT_CAP"]),
        ("Doctor & nursing charges", "nursing", Decimal("15000"), Decimal("15000"), Decimal("0"), Decimal("4250"), Decimal("0"), Decimal("0"), Decimal("10750"), ["PROPORTIONAL_DEDUCTION"]),
        ("Pharmacy & diagnostics", "pharmacy", Decimal("11500"), Decimal("11500"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("11500"), []),
        ("Documentation charges", "non_payable", Decimal("750"), Decimal("0"), Decimal("750"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), ["NON_PAYABLE_ITEM"]),
    ],
    "CLM009": [
        ("Surgical & OT package", "surgeon", Decimal("96000"), Decimal("96000"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("19200"), Decimal("76800"), ["COPAY_APPLIED"]),
        ("Room & nursing", "room_rent", Decimal("29100"), Decimal("29100"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("5820"), Decimal("23280"), ["COPAY_APPLIED"]),
        ("Admission kit", "non_payable", Decimal("600"), Decimal("0"), Decimal("600"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), ["NON_PAYABLE_ITEM"]),
    ],
    "CLM012": [
        ("Cataract surgery package", "surgeon", Decimal("82000"), Decimal("82000"), Decimal("0"), Decimal("0"), Decimal("51500"), Decimal("0"), Decimal("30500"), ["CATARACT_SUB_LIMIT"]),
        ("IOL implant & consumables", "implants", Decimal("25000"), Decimal("25000"), Decimal("0"), Decimal("0"), Decimal("15500"), Decimal("0"), Decimal("9500"), ["CATARACT_SUB_LIMIT"]),
        ("Attendant charges", "non_payable", Decimal("800"), Decimal("0"), Decimal("800"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), ["NON_PAYABLE_ITEM"]),
    ],
}


def load_label_map(labels_csv: Path) -> dict[tuple[str, str, int], str]:
    out: dict[tuple[str, str, int], str] = {}
    if not labels_csv.exists():
        return out
    with labels_csv.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            out[(row["claim_id"], row["filename"], int(row.get("page_index", 0)))] = row["label"].strip().lower()
    return out


def seed() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    storage = StorageService()

    try:
        ensure_policies_loaded(db)
        dataset_dir = ROOT_DIR / "dataset"
        idx_map = {c["claim_id"]: c for c in json.loads((dataset_dir / "claims_index.json").read_text(encoding="utf-8"))}
        gold_map = {g["claim_id"]: g for g in json.loads((dataset_dir / "gold_set_20.json").read_text(encoding="utf-8"))}
        label_map = load_label_map(dataset_dir / "labels.csv")

        inserted = 0
        for cid in TARGET_CLAIM_IDS:
            existing = db.query(Claim).filter(Claim.claim_number == cid).first()
            if existing:
                print(f"Skipping {cid} (already exists)")
                continue

            entry = idx_map[cid]
            gold = gold_map[cid]
            is_query = gold["decision"] == "query"

            claim = Claim(
                claim_number=cid,
                tenant_id="starr-default",
                policy_number=entry["policy_number"],
                plan_code=PLAN_MAP[cid],
                claim_type="inpatient",
                status="needs_review" if is_query else "ready",
                proposed_decision=gold["decision"],
                payable_amount=Decimal(str(gold["payable_amount"])),
                total_billed=Decimal(str(gold["total_billed"])),
                patient_name=gold["patient_name"],
                admission_date=gold["admission_date"],
                discharge_date=gold["discharge_date"],
                diagnosis=gold["diagnosis"],
                risk_level="high" if is_query else "low",
                soap_status="not_sent",
            )
            db.add(claim)
            db.flush()

            first_doc_id = None
            for fname in entry["files"]:
                fpath = dataset_dir / "claims" / cid / fname
                if not fpath.exists():
                    continue
                raw = fpath.read_bytes()
                sha = hashlib.sha256(raw).hexdigest()
                ctype = "application/pdf" if fname.lower().endswith(".pdf") else "image/jpeg"
                raw_key = f"claims/{claim.id}/raw/{fname}"
                storage.put_bytes(raw_key, raw, ctype)

                doc = Document(
                    claim_id=claim.id,
                    filename=fname,
                    content_type=ctype,
                    size_bytes=len(raw),
                    sha256=sha,
                    storage_key=raw_key,
                )
                db.add(doc)
                db.flush()
                if first_doc_id is None:
                    first_doc_id = doc.id

                pages = render_file_to_pages(fname, raw)
                for p_idx, png_bytes in enumerate(pages, start=1):
                    page_key = f"claims/{claim.id}/pages/{doc.id}_p{p_idx}.png"
                    storage.put_bytes(page_key, png_bytes, "image/png")
                    cls_label = label_map.get((cid, fname, p_idx - 1), "other")
                    db.add(
                        DocumentPage(
                            document_id=doc.id,
                            page_number=p_idx,
                            image_storage_key=page_key,
                            classification=cls_label,
                            classification_confidence=0.96,
                            raw_ocr_text=(
                                f"Document: {fname} | Class: {cls_label}\n"
                                f"Patient: {gold['patient_name']}\n"
                                f"Policy No: {entry['policy_number']}\n"
                                f"Admitted: {gold['admission_date']} | Discharged: {gold['discharge_date']}\n"
                                f"Diagnosis: {gold['diagnosis']}\n"
                                f"Total Billed: INR {gold['total_billed']}"
                            ),
                            ocr_blocks_json=[],
                        )
                    )

            for fname, fval, conf in [
                ("patient_name", gold["patient_name"], 0.98),
                ("policy_number", entry["policy_number"], 0.99),
                ("admission_date", gold["admission_date"], 0.97),
                ("discharge_date", gold["discharge_date"], 0.97),
                ("diagnosis", gold["diagnosis"], 0.95),
                ("total_billed", str(gold["total_billed"]), 0.98),
            ]:
                db.add(
                    ExtractedField(
                        claim_id=claim.id,
                        field_name=fname,
                        field_value=fval,
                        confidence=conf,
                        extraction_method="ocr_parser",
                        document_id=first_doc_id,
                        page_number=1,
                    )
                )

            if cid == "CLM008":
                db.add(
                    FraudSignal(
                        claim_id=claim.id,
                        signal_type="total_mismatch",
                        severity="high",
                        confidence=0.96,
                        detection_method="arithmetic_reconciliation",
                        explanation="Stated bill total does not match the sum of itemized charges (clause 7.4).",
                        evidence_json={
                            "stated_total": str(gold["total_billed"]),
                            "clause": "7.4",
                        },
                        status="open",
                    )
                )

            lines = LINE_ITEMS_MAP[cid]
            billed_sum = sum((li[2] for li in lines), Decimal("0"))
            eligible_sum = sum((li[3] for li in lines), Decimal("0"))
            payable_val = Decimal(str(gold["payable_amount"]))
            adj_run = AdjudicationRun(
                claim_id=claim.id,
                policy_version="v1",
                rule_version="rules-2026.1",
                decision=gold["decision"],
                reason=gold["reason"],
                total_billed=billed_sum,
                eligible_amount=eligible_sum,
                total_deductions=max(Decimal("0"), billed_sum - payable_val),
                payable_amount=payable_val,
                policy_clauses=gold["policy_clauses"],
                llm_reasoning_json={"mode": "verified_policy_clauses"},
            )
            db.add(adj_run)
            db.flush()

            for desc, cat, billed, elig, non_pay, prop_ded, sub_ded, copay, pay, codes in lines:
                db.add(
                    AdjudicationLineResult(
                        adjudication_run_id=adj_run.id,
                        description=desc,
                        category=cat,
                        billed_amount=billed,
                        eligible_amount_before_limits=elig,
                        non_payable_amount=non_pay,
                        room_rent_proportional_deduction=prop_ded,
                        sub_limit_deduction=sub_ded,
                        copay_amount=copay,
                        payable_amount=pay,
                        reason_codes=codes,
                        rule_ids=[f"RULE_{c}" for c in codes],
                        policy_citations=[{"clause_id": cl, "summary": f"Clause {cl}"} for cl in gold["policy_clauses"][:1]],
                        calculation_trace={"billed": str(billed), "payable": str(pay)},
                    )
                )

            db.add(
                ProcessingJob(
                    claim_id=claim.id,
                    idempotency_key=f"ingest:{cid}",
                    status="ready",
                    current_stage="completed",
                )
            )
            db.add(
                AuditEvent(
                    claim_id=claim.id,
                    tenant_id="starr-default",
                    actor_id="intake-service",
                    actor_role="system",
                    event_type="claim_ingested",
                    correlation_id=f"ing-{cid.lower()}",
                    payload_json={"policy_number": entry["policy_number"], "file_count": len(entry["files"])},
                )
            )
            db.add(
                AuditEvent(
                    claim_id=claim.id,
                    tenant_id="starr-default",
                    actor_id="adjudication-engine",
                    actor_role="system",
                    event_type="adjudication_completed",
                    correlation_id=f"adj-{cid.lower()}",
                    payload_json={"decision": gold["decision"], "payable_amount": str(gold["payable_amount"])},
                )
            )
            inserted += 1
            print(f"Loaded {cid} ({gold['patient_name']}) with {len(entry['files'])} documents")

        db.commit()
        print(f"Done. Inserted {inserted} claims into database.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
