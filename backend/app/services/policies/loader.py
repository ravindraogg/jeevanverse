import hashlib
from pathlib import Path
import re

import fitz
from sqlalchemy.orm import Session

from app.models.claims import PolicyChunk

POLICY_FILES = {
    "FAMILY": ("Starr Family Floater", "family_policy_wording.pdf"),
    "SENIOR": ("Starr Senior Care", "senior_policy_wording.pdf"),
    "SMART": ("Starr Smart Health", "smart_policy_wording.pdf"),
}

_CLAUSE_RE = re.compile(r"(?m)^(\d+\.\d+)\s+([^\n.]+)\.")


def _find_dataset_policies_dir() -> Path | None:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "dataset" / "policies"
        if candidate.exists():
            return candidate
    return None


def parse_policy_clauses(text: str) -> list[tuple[str, str, str]]:
    """Split policy wording text into (clause_id, heading, clause_text) tuples."""
    matches = list(_CLAUSE_RE.finditer(text))
    if not matches:
        return [("1.0", "General", text.strip())]
    clauses: list[tuple[str, str, str]] = []
    for idx, match in enumerate(matches):
        start = match.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        clause_id = match.group(1)
        heading = match.group(2).strip()
        body = " ".join(text[start:end].split())
        clauses.append((clause_id, heading, body))
    return clauses


def ensure_policies_loaded(db: Session) -> int:
    existing = db.query(PolicyChunk).count()
    if existing > 0:
        return existing

    policies_dir = _find_dataset_policies_dir()
    if policies_dir is None:
        return 0

    inserted = 0
    for plan_code, (policy_name, filename) in POLICY_FILES.items():
        pdf_path = policies_dir / filename
        if not pdf_path.exists():
            continue
        doc = fitz.open(pdf_path)
        full_text = "\n".join(page.get_text() for page in doc)
        uin_match = re.search(r"UIN\s+([A-Z0-9]+)", full_text)
        uin = uin_match.group(1) if uin_match else "UNKNOWN"
        for page_num, page in enumerate(doc, start=1):
            page_text = page.get_text()
            for clause_id, heading, body in parse_policy_clauses(page_text):
                chunk = PolicyChunk(
                    plan_code=plan_code,
                    policy_name=policy_name,
                    uin=uin,
                    version="v1",
                    page_number=page_num,
                    clause_id=clause_id,
                    section_heading=heading,
                    text=body,
                    content_hash=hashlib.sha256(body.encode("utf-8")).hexdigest(),
                )
                db.add(chunk)
                inserted += 1
    db.commit()
    return inserted


def verify_citation(db: Session, plan_code: str, clause_id: str, quote: str) -> PolicyChunk | None:
    chunk = (
        db.query(PolicyChunk)
        .filter(PolicyChunk.plan_code == plan_code, PolicyChunk.clause_id == clause_id)
        .first()
    )
    if chunk is None:
        return None
    norm_chunk = " ".join(chunk.text.split()).lower()
    norm_quote = " ".join(quote.split()).lower()
    if norm_quote and norm_quote in norm_chunk:
        return chunk
    return None
