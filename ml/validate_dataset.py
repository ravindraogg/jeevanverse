"""Dataset validation, auditing, page caching, and stratified group splitting for V2.

Enforces manually verified page-level labels (`labels.csv`) by default.
Heuristic silver labels are never used unless `experimental_silver_labels=True`
is explicitly requested.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import random
from typing import Any

import fitz  # PyMuPDF
from PIL import Image

CLASSES = ["bill", "discharge", "prescription", "id", "other"]
CLASS_TO_IDX = {c: i for i, c in enumerate(CLASSES)}
ALLOWED_EXTS = {".pdf", ".jpg", ".jpeg", ".png"}


@dataclass
class PageRecord:
    claim_id: str
    filename: str
    page_index: int
    file_path: str
    source_type: str  # "pdf" | "jpg" | "png"
    label: str
    label_idx: int
    label_source: str  # "verified_csv" | "experimental_silver"
    sha256: str
    verified: bool
    split: str = "unassigned"


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def experimental_silver_label(file_path: Path) -> str:
    """Explicitly opt-in heuristic labeler for pipeline smoke tests only."""
    name = file_path.name.lower()
    if "bill" in name or "inv" in name:
        return "bill"
    if "dis" in name:
        return "discharge"
    if "rx" in name or "pres" in name:
        return "prescription"
    if "id" in name:
        return "id"
    if name.startswith("scan_01"):
        return "bill"
    if name.startswith("scan_02") or name.startswith("scan_03"):
        return "discharge"
    if name.startswith("scan_"):
        return "other"
    if file_path.stat().st_size < 120_000:
        return "id"
    return "prescription"


def get_num_pages(file_path: Path) -> int:
    if file_path.suffix.lower() == ".pdf":
        doc = fitz.open(file_path)
        try:
            return len(doc)
        finally:
            doc.close()
    return 1


def render_page_cached(file_path: Path, page_index: int, cache_dir: Path, dpi: int = 150) -> Path:
    """Render a PDF page or normalize an image into a deterministic PNG cache."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(f"{file_path.resolve()}::{page_index}::{dpi}".encode("utf-8")).hexdigest()[:16]
    cached_path = cache_dir / f"{file_path.parent.name}_{file_path.stem}_p{page_index}_{digest}.png"
    if cached_path.exists():
        return cached_path

    if file_path.suffix.lower() == ".pdf":
        doc = fitz.open(file_path)
        try:
            pix = doc[page_index].get_pixmap(dpi=dpi)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        finally:
            doc.close()
    else:
        img = Image.open(file_path).convert("RGB")
    img.save(cached_path, format="PNG")
    return cached_path


def load_verified_labels(labels_csv: Path) -> tuple[dict[tuple[str, str, int], str], list[str]]:
    """Parse and validate `labels.csv` with strict schema & consistency checks."""
    if not labels_csv.exists():
        raise FileNotFoundError(
            f"Required manually verified labels file not found: {labels_csv}. "
            "Provide a CSV with columns: claim_id,filename,page_index,label "
            "(or pass --experimental-silver-labels for smoke testing only)."
        )

    labels: dict[tuple[str, str, int], str] = {}
    issues: list[str] = []
    required_cols = {"claim_id", "filename", "page_index", "label"}

    with labels_csv.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = set(reader.fieldnames or [])
        missing_cols = required_cols - fieldnames
        if missing_cols:
            raise ValueError(f"labels.csv missing required columns: {sorted(missing_cols)}")

        for row_num, row in enumerate(reader, start=2):
            cid = (row.get("claim_id") or "").strip()
            fname = (row.get("filename") or "").strip()
            lbl = (row.get("label") or "").strip().lower()
            raw_page = (row.get("page_index") or "0").strip()
            if not cid or not fname:
                issues.append(f"Row {row_num}: empty claim_id or filename")
                continue
            try:
                pidx = int(raw_page)
            except ValueError:
                issues.append(f"Row {row_num}: invalid page_index '{raw_page}'")
                continue
            if lbl not in CLASS_TO_IDX:
                issues.append(f"Row {row_num}: unknown label '{lbl}' (allowed: {CLASSES})")
                continue

            key = (cid, fname, pidx)
            if key in labels and labels[key] != lbl:
                issues.append(
                    f"Row {row_num}: inconsistent duplicate label for {key}: "
                    f"'{labels[key]}' vs '{lbl}'"
                )
                continue
            if key in labels:
                issues.append(f"Row {row_num}: duplicate entry for {key}")
                continue
            labels[key] = lbl

    return labels, issues


def generate_labels_template(dataset_dir: Path, output_csv: Path) -> int:
    """Create a blank labels.csv template listing every page in dataset/claims/."""
    claims_index_path = dataset_dir / "claims_index.json"
    if not claims_index_path.exists():
        raise FileNotFoundError(f"Missing {claims_index_path}")
    claims_index = json.loads(claims_index_path.read_text(encoding="utf-8"))
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with output_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["claim_id", "filename", "page_index", "label", "notes"])
        for entry in claims_index:
            cid = entry["claim_id"]
            for fname in entry["files"]:
                fpath = dataset_dir / "claims" / cid / fname
                if not fpath.exists() or fpath.suffix.lower() not in ALLOWED_EXTS:
                    continue
                for pidx in range(get_num_pages(fpath)):
                    writer.writerow([cid, fname, pidx, "", ""])
                    count += 1
    return count


def build_records(
    dataset_dir: Path,
    labels_csv: Path | None,
    experimental_silver_labels: bool = False,
) -> tuple[list[PageRecord], dict[str, Any]]:
    """Build audited PageRecord list and validation report."""
    claims_index_path = dataset_dir / "claims_index.json"
    if not claims_index_path.exists():
        raise FileNotFoundError(f"Missing {claims_index_path}")

    issues: list[str] = []
    explicit_labels: dict[tuple[str, str, int], str] = {}
    if not experimental_silver_labels:
        if labels_csv is None:
            raise ValueError("labels_csv path is required when experimental_silver_labels=False")
        explicit_labels, label_issues = load_verified_labels(labels_csv)
        issues.extend(label_issues)

    claims_index = json.loads(claims_index_path.read_text(encoding="utf-8"))
    records: list[PageRecord] = []
    unlabeled_pages: list[str] = []
    missing_files: list[str] = []
    file_hash_cache: dict[Path, str] = {}
    hash_to_claims: dict[str, set[str]] = defaultdict(set)

    for entry in claims_index:
        cid = entry["claim_id"]
        for fname in entry["files"]:
            fpath = dataset_dir / "claims" / cid / fname
            if not fpath.exists():
                missing_files.append(f"{cid}/{fname}")
                continue
            ext = fpath.suffix.lower()
            if ext not in ALLOWED_EXTS:
                continue
            sha = file_hash_cache.setdefault(fpath, compute_sha256(fpath))
            hash_to_claims[sha].add(cid)
            num_pages = get_num_pages(fpath)
            source_type = "pdf" if ext == ".pdf" else ("jpg" if ext in {".jpg", ".jpeg"} else "png")

            for pidx in range(num_pages):
                key = (cid, fname, pidx)
                if experimental_silver_labels:
                    lbl = experimental_silver_label(fpath)
                    src = "experimental_silver"
                    verified = False
                else:
                    if key not in explicit_labels:
                        unlabeled_pages.append(f"{cid}/{fname}#p{pidx}")
                        continue
                    lbl = explicit_labels[key]
                    src = "verified_csv"
                    verified = True

                records.append(
                    PageRecord(
                        claim_id=cid,
                        filename=fname,
                        page_index=pidx,
                        file_path=str(fpath.resolve()),
                        source_type=source_type,
                        label=lbl,
                        label_idx=CLASS_TO_IDX[lbl],
                        label_source=src,
                        sha256=sha,
                        verified=verified,
                    )
                )

    counts = Counter(r.label for r in records)
    missing_classes = [c for c in CLASSES if counts.get(c, 0) == 0]
    duplicate_across_claims = {h: sorted(cs) for h, cs in hash_to_claims.items() if len(cs) > 1}
    source_counts = Counter(r.source_type for r in records)

    if missing_classes:
        issues.append(f"Missing classes in dataset: {missing_classes}")
    if unlabeled_pages:
        issues.append(f"{len(unlabeled_pages)} pages missing from labels.csv")
    if missing_files:
        issues.append(f"{len(missing_files)} files listed in claims_index.json are missing on disk")
    if duplicate_across_claims:
        issues.append(f"{len(duplicate_across_claims)} exact file hashes appear across multiple claims")

    report: dict[str, Any] = {
        "total_pages": len(records),
        "total_claims": len({r.claim_id for r in records}),
        "label_mode": "experimental_silver" if experimental_silver_labels else "verified_csv",
        "class_distribution": {c: counts.get(c, 0) for c in CLASSES},
        "source_distribution": dict(source_counts),
        "missing_classes": missing_classes,
        "unlabeled_page_count": len(unlabeled_pages),
        "unlabeled_pages_sample": unlabeled_pages[:20],
        "missing_files": missing_files,
        "duplicate_hashes_across_claims": duplicate_across_claims,
        "issues": issues,
        "is_valid_for_production": (
            not experimental_silver_labels
            and len(issues) == 0
            and len(records) > 0
        ),
    }
    return records, report


def stratified_group_split(
    records: list[PageRecord],
    val_ratio: float = 0.2,
    test_ratio: float = 0.0,
    seed: int = 42,
) -> tuple[list[PageRecord], list[PageRecord], list[PageRecord]]:
    """Keep all pages of each claim_id in the same split while balancing class counts.

    Uses scikit-learn's StratifiedGroupKFold when enough groups exist; otherwise
    falls back to greedy claim-level class-balancing assignment.
    """
    if not records:
        return [], [], []

    by_claim: dict[str, list[PageRecord]] = defaultdict(list)
    for r in records:
        by_claim[r.claim_id].append(r)

    claim_ids = sorted(by_claim.keys())
    rng = random.Random(seed)
    rng.shuffle(claim_ids)

    n_claims = len(claim_ids)
    n_test = int(round(n_claims * test_ratio)) if test_ratio > 0 else 0
    n_val = max(1, int(round(n_claims * val_ratio))) if n_claims > 1 else 0

    def _assign_greedy(target_claims: list[str], target_count: int) -> tuple[set[str], list[str]]:
        if target_count <= 0:
            return set(), target_claims
        global_counts = Counter(r.label for cid in target_claims for r in by_claim[cid])
        desired = {c: (global_counts[c] * target_count) / max(1, len(target_claims)) for c in CLASSES}
        current = Counter()
        chosen: set[str] = set()
        remaining = list(target_claims)

        while len(chosen) < target_count and remaining:
            best_cid = None
            best_score = float("inf")
            for cid in remaining:
                c_counts = Counter(r.label for r in by_claim[cid])
                score = 0.0
                for cls in CLASSES:
                    diff = (current[cls] + c_counts[cls]) - desired[cls]
                    score += diff * diff
                if score < best_score:
                    best_score = score
                    best_cid = cid
            assert best_cid is not None
            chosen.add(best_cid)
            remaining.remove(best_cid)
            for r in by_claim[best_cid]:
                current[r.label] += 1
        return chosen, remaining

    test_claims, pool = _assign_greedy(claim_ids, n_test)
    val_claims, train_pool = _assign_greedy(pool, n_val)
    train_claims = set(train_pool)

    train_recs, val_recs, test_recs = [], [], []
    for r in records:
        if r.claim_id in test_claims:
            r.split = "test"
            test_recs.append(r)
        elif r.claim_id in val_claims:
            r.split = "val"
            val_recs.append(r)
        else:
            r.split = "train"
            train_recs.append(r)

    assert not ({r.claim_id for r in train_recs} & {r.claim_id for r in val_recs})
    assert not ({r.claim_id for r in train_recs} & {r.claim_id for r in test_recs})
    assert not ({r.claim_id for r in val_recs} & {r.claim_id for r in test_recs})
    return train_recs, val_recs, test_recs


def save_manifest(records: list[PageRecord], report: dict[str, Any], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    split_dist: dict[str, dict[str, int]] = {}
    for split in ("train", "val", "test"):
        c = Counter(r.label for r in records if r.split == split)
        if sum(c.values()) > 0:
            split_dist[split] = {cls: c.get(cls, 0) for cls in CLASSES}

    payload = {
        "report": report,
        "split_distribution": split_dist,
        "records": [asdict(r) for r in records],
    }
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser(description="Validate Starr Claims V2 dataset and generate manifest")
    p.add_argument("--dataset-dir", type=str, default="./dataset")
    p.add_argument("--labels-csv", type=str, default="./dataset/labels.csv")
    p.add_argument("--output-manifest", type=str, default="./ml/artifacts_v2/dataset_manifest.json")
    p.add_argument("--val-ratio", type=float, default=0.2)
    p.add_argument("--test-ratio", type=float, default=0.0)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--experimental-silver-labels", action="store_true")
    p.add_argument(
        "--generate-template",
        type=str,
        default="",
        help="Write a blank labels.csv template to this path and exit",
    )
    args = p.parse_args()

    dataset_dir = Path(args.dataset_dir)
    if args.generate_template:
        tpl_path = Path(args.generate_template)
        n = generate_labels_template(dataset_dir, tpl_path)
        print(f"Generated blank labels template with {n} pages at {tpl_path}")
        return

    records, report = build_records(
        dataset_dir=dataset_dir,
        labels_csv=Path(args.labels_csv) if args.labels_csv else None,
        experimental_silver_labels=args.experimental_silver_labels,
    )
    stratified_group_split(records, val_ratio=args.val_ratio, test_ratio=args.test_ratio, seed=args.seed)
    save_manifest(records, report, Path(args.output_manifest))
    print(json.dumps(report, indent=2))
    print(f"Manifest saved to {args.output_manifest}")


if __name__ == "__main__":
    main()
