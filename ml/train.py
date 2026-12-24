"""Consolidated Single-File Kaggle GPU Training Script — Starr Claims Document Intelligence V2.

Drop this single file into a Kaggle GPU notebook (T4 / P100) or run from CLI.
Zero local module imports required.

Kaggle Quick Start (Run All button ready):
    !pip install -q pymupdf scikit-learn opencv-python-headless joblib
    # Optional for OCR text branch:
    # !pip install -q paddlepaddle paddleocr
    # Then paste this file into a code cell (or run `%run train.py`) and click Run All.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Kaggle "Run All" Config Block (edit here if needed)
# ---------------------------------------------------------------------------
KAGGLE_DATASET_DIR = "/kaggle/input/datasets/ravindraog/dataset/1797832538736-starr_claims_v1"
KAGGLE_LABELS_CSV = "/kaggle/input/datasets/ravindraog/dataset/labels_template.csv"
KAGGLE_OUTPUT_DIR = "/kaggle/working/artifacts_v2"
KAGGLE_CACHE_DIR = "/kaggle/working/cache_v2"
DEFAULT_EPOCHS = 20
DEFAULT_FREEZE_EPOCHS = 3
DEFAULT_BATCH_SIZE = 32
DEFAULT_IMAGE_SIZE = 256
DEFAULT_NUM_WORKERS = 2
DEFAULT_DPI = 150
DEFAULT_VAL_RATIO = 0.2
DEFAULT_SEED = 42
DEFAULT_COMPARE_CONVNEXT = True
DEFAULT_ENABLE_PADDLE_OCR = False
DEFAULT_EXPERIMENTAL_SILVER_LABELS = False

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict, dataclass
import hashlib
import itertools
import json
from pathlib import Path
import random
import re
import time
from typing import Any

import cv2
import pymupdf as fitz  # PyMuPDF
import joblib
import numpy as np
from PIL import Image, ImageOps
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    roc_auc_score,
)
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
MODEL_VERSION = "doccls-v2.0.0"
CLASSES = ["bill", "discharge", "prescription", "id", "other"]
CLASS_TO_IDX = {c: i for i, c in enumerate(CLASSES)}
ALLOWED_EXTS = {".pdf", ".jpg", ".jpeg", ".png"}

_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b")
_CURRENCY_RE = re.compile(r"(?:\bRs\.?\s*|\bINR\s*)\d[\d,]*(?:\.\d{1,2})?", re.I)
_DECIMAL_AMT_RE = re.compile(r"\b\d{1,3}(?:,\d{3})*(?:\.\d{2})\b")
_POLICY_ID_RE = re.compile(r"\bSTH\d{5,}\b|\bIP\d{4,}\b|\bGSTIN\b", re.I)
_BILL_KW_RE = re.compile(r"\b(invoice|final bill|particulars|total|amount|room rent)\b", re.I)
_DISCHARGE_KW_RE = re.compile(r"\b(discharge summary|course in hospital|diagnosis|admitted|treating doctor)\b", re.I)
_RX_KW_RE = re.compile(r"\b(rx|tab|cap|mbbs|clinic|sos|od|bd|tds)\b", re.I)
_ID_KW_RE = re.compile(r"\b(starr health insurance|member|dob|sum insured|plan)\b", re.I)

LAYOUT_FEATURE_NAMES = [
    "aspect_ratio", "ink_ratio_total", "ink_ratio_header", "ink_ratio_body",
    "ink_ratio_footer", "horiz_line_density", "vert_line_density", "text_block_count",
    "mean_block_y_norm", "std_block_y_norm", "char_count", "line_count",
    "date_count", "currency_count", "decimal_amt_count", "policy_id_count",
    "bill_kw_count", "discharge_kw_count", "rx_kw_count", "id_kw_count",
]


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


# ---------------------------------------------------------------------------
# 1. Dataset Validation, Caching & Stratified Group Split
# ---------------------------------------------------------------------------
@dataclass
class PageRecord:
    claim_id: str
    filename: str
    page_index: int
    file_path: str
    source_type: str
    label: str
    label_idx: int
    label_source: str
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
    return "id" if file_path.stat().st_size < 120_000 else "prescription"


def get_num_pages(file_path: Path) -> int:
    if file_path.suffix.lower() == ".pdf":
        doc = fitz.open(file_path)
        try:
            return len(doc)
        finally:
            doc.close()
    return 1


def render_page_cached(file_path: Path, page_index: int, cache_dir: Path, dpi: int = 150) -> Path:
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
        missing_cols = required_cols - set(reader.fieldnames or [])
        if missing_cols:
            raise ValueError(f"labels.csv missing required columns: {sorted(missing_cols)}")
        for row_num, row in enumerate(reader, start=2):
            cid = (row.get("claim_id") or "").strip()
            fname = (row.get("filename") or "").strip()
            lbl = (row.get("label") or "").strip().lower()
            try:
                pidx = int((row.get("page_index") or "0").strip())
            except ValueError:
                issues.append(f"Row {row_num}: invalid page_index")
                continue
            if not cid or not fname or lbl not in CLASS_TO_IDX:
                issues.append(f"Row {row_num}: invalid entry ({cid}, {fname}, {lbl})")
                continue
            key = (cid, fname, pidx)
            if key in labels:
                issues.append(f"Row {row_num}: duplicate/inconsistent label for {key}")
                continue
            labels[key] = lbl
    return labels, issues


def build_records(
    dataset_dir: Path,
    labels_csv: Path | None,
    experimental_silver_labels: bool = False,
) -> tuple[list[PageRecord], dict[str, Any]]:
    claims_index_path = dataset_dir / "claims_index.json"
    if not claims_index_path.exists():
        raise FileNotFoundError(f"Missing {claims_index_path}")

    issues: list[str] = []
    explicit_labels: dict[tuple[str, str, int], str] = {}
    if not experimental_silver_labels:
        assert labels_csv is not None
        explicit_labels, label_issues = load_verified_labels(labels_csv)
        issues.extend(label_issues)

    claims_index = json.loads(claims_index_path.read_text(encoding="utf-8"))
    records: list[PageRecord] = []
    unlabeled: list[str] = []
    missing_files: list[str] = []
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
            sha = compute_sha256(fpath)
            hash_to_claims[sha].add(cid)
            source_type = "pdf" if ext == ".pdf" else ("jpg" if ext in {".jpg", ".jpeg"} else "png")
            for pidx in range(get_num_pages(fpath)):
                key = (cid, fname, pidx)
                if experimental_silver_labels:
                    lbl, src, verified = experimental_silver_label(fpath), "experimental_silver", False
                elif key in explicit_labels:
                    lbl, src, verified = explicit_labels[key], "verified_csv", True
                else:
                    unlabeled.append(f"{cid}/{fname}#p{pidx}")
                    continue
                records.append(
                    PageRecord(
                        claim_id=cid, filename=fname, page_index=pidx,
                        file_path=str(fpath.resolve()), source_type=source_type,
                        label=lbl, label_idx=CLASS_TO_IDX[lbl],
                        label_source=src, sha256=sha, verified=verified,
                    )
                )

    counts = Counter(r.label for r in records)
    missing_classes = [c for c in CLASSES if counts.get(c, 0) == 0]
    dups = {h: sorted(cs) for h, cs in hash_to_claims.items() if len(cs) > 1}
    if missing_classes:
        issues.append(f"Missing classes: {missing_classes}")
    if unlabeled:
        issues.append(f"{len(unlabeled)} pages missing from labels.csv")
    if missing_files:
        issues.append(f"{len(missing_files)} files missing on disk")
    if dups:
        issues.append(f"{len(dups)} duplicate file hashes across claims")

    report = {
        "total_pages": len(records),
        "total_claims": len({r.claim_id for r in records}),
        "label_mode": "experimental_silver" if experimental_silver_labels else "verified_csv",
        "class_distribution": {c: counts.get(c, 0) for c in CLASSES},
        "source_distribution": dict(Counter(r.source_type for r in records)),
        "missing_classes": missing_classes,
        "unlabeled_page_count": len(unlabeled),
        "missing_files": missing_files,
        "duplicate_hashes_across_claims": dups,
        "issues": issues,
        "is_valid_for_production": (not experimental_silver_labels and len(issues) == 0 and len(records) > 0),
    }
    return records, report


def stratified_group_split(
    records: list[PageRecord], val_ratio: float = 0.2, seed: int = 42
) -> tuple[list[PageRecord], list[PageRecord]]:
    by_claim: dict[str, list[PageRecord]] = defaultdict(list)
    for r in records:
        by_claim[r.claim_id].append(r)
    claim_ids = sorted(by_claim.keys())
    random.Random(seed).shuffle(claim_ids)
    target_val = max(1, int(round(len(claim_ids) * val_ratio))) if len(claim_ids) > 1 else 0

    global_counts = Counter(r.label for r in records)
    desired = {c: (global_counts[c] * target_val) / max(1, len(claim_ids)) for c in CLASSES}
    current: Counter[str] = Counter()
    val_claims: set[str] = set()
    remaining = list(claim_ids)

    while len(val_claims) < target_val and remaining:
        best_cid, best_score = None, float("inf")
        for cid in remaining:
            cc = Counter(r.label for r in by_claim[cid])
            score = sum(((current[c] + cc[c]) - desired[c]) ** 2 for c in CLASSES)
            if score < best_score:
                best_score, best_cid = score, cid
        assert best_cid is not None
        val_claims.add(best_cid)
        remaining.remove(best_cid)
        for r in by_claim[best_cid]:
            current[r.label] += 1

    train_recs, val_recs = [], []
    for r in records:
        if r.claim_id in val_claims:
            r.split = "val"
            val_recs.append(r)
        else:
            r.split = "train"
            train_recs.append(r)
    assert not ({r.claim_id for r in train_recs} & {r.claim_id for r in val_recs})
    return train_recs, val_recs


# ---------------------------------------------------------------------------
# 2. Visual Branch (EfficientNet-B0 / ConvNeXt-Tiny, Letterbox, No Flips)
# ---------------------------------------------------------------------------
class LetterboxResize:
    def __init__(self, size: int = 256, fill: tuple[int, int, int] = (255, 255, 255)) -> None:
        self.size = size
        self.fill = fill

    def __call__(self, img: Image.Image) -> Image.Image:
        img = img.convert("RGB")
        w, h = img.size
        if w == 0 or h == 0:
            return Image.new("RGB", (self.size, self.size), self.fill)
        scale = min(self.size / w, self.size / h)
        nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
        resized = img.resize((nw, nh), Image.Resampling.BILINEAR)
        pl, pt = (self.size - nw) // 2, (self.size - nh) // 2
        return ImageOps.expand(resized, border=(pl, pt, self.size - nw - pl, self.size - nh - pt), fill=self.fill)


def build_transforms(image_size: int = 256):
    # Explicitly NO horizontal or vertical flips for document pages
    train_tf = transforms.Compose([
        LetterboxResize(image_size),
        transforms.RandomAffine(degrees=4, translate=(0.03, 0.03), scale=(0.95, 1.05), fill=(255, 255, 255)),
        transforms.ColorJitter(brightness=0.15, contrast=0.18, saturation=0.08),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])
    eval_tf = transforms.Compose([
        LetterboxResize(image_size),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])
    return train_tf, eval_tf


class CachedPageDataset(Dataset):
    def __init__(self, records: list[PageRecord], cache_dir: Path, tf, dpi: int = 150) -> None:
        self.records, self.cache_dir, self.tf, self.dpi = records, cache_dir, tf, dpi

    def __len__(self) -> int:
        return len(self.records)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, int]:
        rec = self.records[idx]
        png = render_page_cached(Path(rec.file_path), rec.page_index, self.cache_dir, dpi=self.dpi)
        with Image.open(png) as img:
            return self.tf(img.convert("RGB")), rec.label_idx


def build_backbone(name: str, num_classes: int, pretrained: bool = True) -> nn.Module:
    if name == "efficientnet_b0":
        m = models.efficientnet_b0(weights=models.EfficientNet_B0_Weights.DEFAULT if pretrained else None)
        m.classifier[-1] = nn.Linear(m.classifier[-1].in_features, num_classes)
        return m
    if name == "convnext_tiny":
        m = models.convnext_tiny(weights=models.ConvNeXt_Tiny_Weights.DEFAULT if pretrained else None)
        m.classifier[-1] = nn.Linear(m.classifier[-1].in_features, num_classes)
        return m
    raise ValueError(f"Unsupported backbone: {name}")


def train_visual(
    train_recs: list[PageRecord],
    val_recs: list[PageRecord],
    *,
    backbone: str,
    cache_dir: Path,
    output_dir: Path,
    epochs: int,
    freeze_epochs: int,
    batch_size: int,
    image_size: int,
    num_workers: int,
    dpi: int,
    patience: int = 5,
    pretrained: bool = True,
) -> dict[str, Any]:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda"
    print(f"[Visual/{backbone}] Device={device} | AMP={use_amp} | train={len(train_recs)} val={len(val_recs)}")

    train_tf, eval_tf = build_transforms(image_size)
    train_loader = DataLoader(CachedPageDataset(train_recs, cache_dir, train_tf, dpi), batch_size=batch_size, shuffle=True, num_workers=num_workers)
    val_loader = DataLoader(CachedPageDataset(val_recs, cache_dir, eval_tf, dpi), batch_size=batch_size, shuffle=False, num_workers=num_workers)

    model = build_backbone(backbone, len(CLASSES), pretrained=pretrained).to(device)
    for n, p in model.named_parameters():
        p.requires_grad = "classifier" in n

    counts = Counter(r.label_idx for r in train_recs)
    cw = torch.tensor([len(train_recs) / (len(CLASSES) * max(1, counts.get(i, 1))) for i in range(len(CLASSES))], dtype=torch.float32, device=device)
    criterion = nn.CrossEntropyLoss(weight=cw)
    optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-3, weight_decay=1e-2)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs))
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)

    ckpt_path = output_dir / f"visual_{backbone}_best.pt"
    best_f1, no_improve = -1.0, 0
    best_probs = np.zeros((len(val_recs), len(CLASSES)), dtype=np.float32)
    history: list[dict[str, Any]] = []

    for epoch in range(1, epochs + 1):
        if epoch == freeze_epochs + 1:
            prefixes = ("features.5", "features.6", "features.7", "features.8") if backbone == "efficientnet_b0" else ("features.5", "features.6", "features.7")
            for n, p in model.named_parameters():
                if "classifier" in n or n.startswith(prefixes):
                    p.requires_grad = True
            head_p = [p for n, p in model.named_parameters() if p.requires_grad and "classifier" in n]
            body_p = [p for n, p in model.named_parameters() if p.requires_grad and "classifier" not in n]
            optimizer = torch.optim.AdamW([{"params": body_p, "lr": 1e-4}, {"params": head_p, "lr": 5e-4}], weight_decay=1e-2)
            scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs - freeze_epochs))

        t0 = time.time()
        model.train()
        total_loss = 0.0
        for x, y in train_loader:
            x, y = x.to(device), y.to(device)
            optimizer.zero_grad()
            with torch.amp.autocast("cuda", enabled=use_amp):
                loss = criterion(model(x), y)
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
            total_loss += loss.item() * x.size(0)
        scheduler.step()

        model.eval()
        vp_list, vy_list = [], []
        with torch.no_grad():
            for x, y in val_loader:
                x = x.to(device)
                vp_list.append(torch.softmax(model(x), dim=1).cpu().numpy())
                vy_list.extend(y.numpy().tolist())
        val_probs = np.vstack(vp_list)
        val_y = np.array(vy_list, dtype=np.int64)
        val_pred = val_probs.argmax(axis=1)
        val_acc = float((val_pred == val_y).mean())
        val_f1 = float(f1_score(val_y, val_pred, average="macro", zero_division=0))
        avg_loss = total_loss / max(1, len(train_recs))
        elapsed = round(time.time() - t0, 2)
        phase = "frozen_head" if epoch <= freeze_epochs else "fine_tune"
        print(f"[Visual/{backbone}] Ep {epoch:02d}/{epochs} ({phase}) | loss={avg_loss:.4f} | val_acc={val_acc:.4f} | val_macro_f1={val_f1:.4f} | {elapsed}s", flush=True)
        history.append({"epoch": epoch, "phase": phase, "train_loss": avg_loss, "val_acc": val_acc, "val_macro_f1": val_f1, "seconds": elapsed})

        if val_f1 > best_f1:
            best_f1, best_probs, no_improve = val_f1, val_probs, 0
            torch.save({
                "model_version": MODEL_VERSION, "backbone": backbone, "classes": CLASSES,
                "image_size": image_size, "epoch": epoch, "best_val_macro_f1": best_f1,
                "model_state_dict": model.state_dict(), "optimizer_state_dict": optimizer.state_dict(),
                "history": history,
            }, ckpt_path)
        else:
            no_improve += 1
            if no_improve >= patience and epoch > freeze_epochs:
                print(f"[Visual/{backbone}] Early stopping at epoch {epoch}", flush=True)
                break

    return {"val_probs": best_probs, "best_val_macro_f1": best_f1, "checkpoint_path": str(ckpt_path), "history": history}


# ---------------------------------------------------------------------------
# 3. OCR Text Branch & Layout Branch
# ---------------------------------------------------------------------------
def extract_ocr_cached(png_path: Path, ocr_cache_dir: Path, enable_paddle: bool = False) -> dict[str, Any]:
    ocr_cache_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(str(png_path.resolve()).encode("utf-8")).hexdigest()[:16]
    cf = ocr_cache_dir / f"{png_path.stem}_{key}.json"
    if cf.exists():
        return json.loads(cf.read_text(encoding="utf-8"))
    if not enable_paddle:
        return {"text": "", "blocks": []}
    from paddleocr import PaddleOCR
    global _OCR_OBJ
    if "_OCR_OBJ" not in globals():
        _OCR_OBJ = PaddleOCR(use_angle_cls=False, lang="en")
    res = _OCR_OBJ.predict(str(png_path))
    texts, blocks = [], []
    for item in res or []:
        if isinstance(item, dict):
            rt = item.get("rec_texts", [])
            rs = item.get("rec_scores", [0.0] * len(rt))
            rp = item.get("rec_polys", [None] * len(rt))
            for t, s, poly in zip(rt, rs, rp):
                texts.append(str(t))
                box = None
                if poly is not None:
                    a = np.asarray(poly, dtype=float)
                    box = [float(a[:, 0].min()), float(a[:, 1].min()), float(a[:, 0].max()), float(a[:, 1].max())]
                blocks.append({"text": str(t), "confidence": float(s), "bbox": box})
    payload = {"text": "\n".join(texts), "blocks": blocks}
    cf.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return payload


def extract_layout_feats(png_path: Path, ocr_payload: dict[str, Any]) -> np.ndarray:
    gray = cv2.imread(str(png_path), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return np.zeros(len(LAYOUT_FEATURE_NAMES), dtype=np.float32)
    h, w = gray.shape[:2]
    _, th = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
    b = (th > 0).astype(np.float32)
    h1, h2 = int(h * 0.2), int(h * 0.8)
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, w // 25), 1))
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(15, h // 25)))
    hd = float((cv2.morphologyEx(th, cv2.MORPH_OPEN, hk) > 0).mean())
    vd = float((cv2.morphologyEx(th, cv2.MORPH_OPEN, vk) > 0).mean())
    text = ocr_payload.get("text", "")
    blocks = ocr_payload.get("blocks", [])
    ys = [((bl["bbox"][1] + bl["bbox"][3]) / 2.0) / max(1.0, float(h)) for bl in blocks if bl.get("bbox")]
    return np.array([
        float(w) / max(1.0, float(h)), float(b.mean()), float(b[:h1].mean()) if h1 > 0 else 0.0,
        float(b[h1:h2].mean()) if h2 > h1 else 0.0, float(b[h2:].mean()) if h > h2 else 0.0,
        hd, vd, float(len(blocks)), float(np.mean(ys)) if ys else 0.0, float(np.std(ys)) if ys else 0.0,
        float(len(text)), float(len(text.splitlines())), len(_DATE_RE.findall(text)),
        len(_CURRENCY_RE.findall(text)), len(_DECIMAL_AMT_RE.findall(text)), len(_POLICY_ID_RE.findall(text)),
        len(_BILL_KW_RE.findall(text)), len(_DISCHARGE_KW_RE.findall(text)),
        len(_RX_KW_RE.findall(text)), len(_ID_KW_RE.findall(text)),
    ], dtype=np.float32)


def _expand_probs(probs: np.ndarray, classes: np.ndarray) -> np.ndarray:
    out = np.zeros((probs.shape[0], len(CLASSES)), dtype=np.float32)
    for col, c in enumerate(classes):
        out[:, int(c)] = probs[:, col]
    return out


# ---------------------------------------------------------------------------
# 4. Calibrated Fusion & Comprehensive Evaluation
# ---------------------------------------------------------------------------
def temperature_scale(probs: np.ndarray, temp: float) -> np.ndarray:
    lp = np.log(np.clip(probs, 1e-12, 1.0)) / max(0.05, temp)
    lp -= lp.max(axis=1, keepdims=True)
    ep = np.exp(lp)
    return ep / ep.sum(axis=1, keepdims=True)


def fit_temperature(probs: np.ndarray, y_true: np.ndarray) -> float:
    best_t, best_nll = 1.0, float("inf")
    for t in np.linspace(0.5, 3.0, 26):
        sc = temperature_scale(probs, float(t))
        nll = -np.log(np.clip(sc[np.arange(len(y_true)), y_true], 1e-12, 1.0)).mean()
        if nll < best_nll:
            best_nll, best_t = float(nll), float(t)
    return round(best_t, 3)


def evaluate_predictions(probs: np.ndarray, y_true: np.ndarray, sources: list[str], name: str) -> dict[str, Any]:
    y_pred = probs.argmax(axis=1)
    labels_all = list(range(len(CLASSES)))
    ece = 0.0
    confs = probs.max(axis=1)
    accs = (y_pred == y_true).astype(np.float64)
    bins = np.linspace(0.0, 1.0, 11)
    for lo, hi in zip(bins[:-1], bins[1:]):
        m = (confs > lo) & (confs <= hi)
        if m.any():
            ece += abs(accs[m].mean() - confs[m].mean()) * (m.sum() / len(y_true))
    oh = np.zeros((len(y_true), len(CLASSES)), dtype=np.float64)
    oh[np.arange(len(y_true)), y_true] = 1.0
    brier = float(np.mean(np.sum((probs - oh) ** 2, axis=1)))
    auc = None
    if len(set(y_true.tolist())) >= 2:
        try:
            auc = round(float(roc_auc_score(y_true, probs, multi_class="ovr", average="macro", labels=labels_all)), 5)
        except ValueError:
            pass
    by_src = {}
    for s in sorted(set(sources)):
        idx = [i for i, x in enumerate(sources) if x == s]
        by_src[s] = {
            "n_samples": len(idx),
            "accuracy": round(float(accuracy_score(y_true[idx], y_pred[idx])), 5),
            "macro_f1": round(float(f1_score(y_true[idx], y_pred[idx], average="macro", zero_division=0)), 5),
        }
    return {
        "model_name": name, "n_samples": int(len(y_true)),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 5),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 5),
        "weighted_f1": round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 5),
        "roc_auc_ovr_macro": auc, "ece": round(float(ece), 5), "brier_score": round(brier, 5),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=labels_all).tolist(),
        "classification_report": classification_report(y_true, y_pred, labels=labels_all, target_names=CLASSES, output_dict=True, zero_division=0),
        "by_source_type": by_src,
    }


def main() -> None:
    default_ds = KAGGLE_DATASET_DIR if Path(KAGGLE_DATASET_DIR).exists() else "./dataset"
    default_labels = KAGGLE_LABELS_CSV if Path(KAGGLE_LABELS_CSV).exists() else ""
    default_out = KAGGLE_OUTPUT_DIR if Path("/kaggle/working").exists() else "./artifacts_v2"
    default_cache = KAGGLE_CACHE_DIR if Path("/kaggle/working").exists() else "./cache_v2"

    p = argparse.ArgumentParser(description="Kaggle GPU Consolidated V2 Trainer")
    p.add_argument("--dataset-dir", type=str, default=default_ds)
    p.add_argument("--labels-csv", type=str, default=default_labels)
    p.add_argument("--output-dir", type=str, default=default_out)
    p.add_argument("--cache-dir", type=str, default=default_cache)
    p.add_argument("--backbone", type=str, default="efficientnet_b0", choices=["efficientnet_b0", "convnext_tiny"])
    p.add_argument("--compare-convnext", action="store_true", default=DEFAULT_COMPARE_CONVNEXT)
    p.add_argument("--epochs", type=int, default=DEFAULT_EPOCHS)
    p.add_argument("--freeze-epochs", type=int, default=DEFAULT_FREEZE_EPOCHS)
    p.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    p.add_argument("--image-size", type=int, default=DEFAULT_IMAGE_SIZE)
    p.add_argument("--num-workers", type=int, default=DEFAULT_NUM_WORKERS)
    p.add_argument("--dpi", type=int, default=DEFAULT_DPI)
    p.add_argument("--val-ratio", type=float, default=DEFAULT_VAL_RATIO)
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p.add_argument("--enable-paddle-ocr", action="store_true", default=DEFAULT_ENABLE_PADDLE_OCR)
    p.add_argument("--skip-visual", action="store_true")
    p.add_argument("--skip-layout", action="store_true")
    p.add_argument("--experimental-silver-labels", action="store_true", default=DEFAULT_EXPERIMENTAL_SILVER_LABELS)
    p.add_argument("--no-pretrained", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    # parse_known_args() prevents Jupyter/Kaggle kernel `-f` flags from failing Run All
    args, _ = p.parse_known_args()

    set_seed(args.seed)
    dataset_dir = Path(args.dataset_dir)
    labels_csv = Path(args.labels_csv) if args.labels_csv else (dataset_dir / "labels.csv")
    output_dir = Path(args.output_dir)
    page_cache = Path(args.cache_dir) / "pages"
    ocr_cache = Path(args.cache_dir) / "ocr"

    if args.experimental_silver_labels:
        print("WARNING: --experimental-silver-labels active. NOT valid for production evaluation!")

    records, ds_report = build_records(dataset_dir, None if args.experimental_silver_labels else labels_csv, args.experimental_silver_labels)
    train_recs, val_recs = stratified_group_split(records, val_ratio=args.val_ratio, seed=args.seed)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "dataset_manifest.json").write_text(
        json.dumps({"report": ds_report, "records": [asdict(r) for r in records]}, indent=2),
        encoding="utf-8",
    )
    print(f"Dataset ready ({ds_report['label_mode']}): {len(train_recs)} train, {len(val_recs)} val across {ds_report['total_claims']} claims")
    print("Class distribution:", ds_report["class_distribution"])
    if args.dry_run:
        print("Dry run complete.")
        return
    if len(train_recs) == 0 or len(val_recs) == 0:
        raise ValueError(
            f"Loaded {len(train_recs)} train and {len(val_recs)} val samples. "
            f"Your labels CSV ({labels_csv}) appears to have empty/invalid labels. "
            "Fill in the 'label' column (bill|discharge|prescription|id|other), "
            "or set DEFAULT_EXPERIMENTAL_SILVER_LABELS = True for a smoke test."
        )

    y_train = np.array([r.label_idx for r in train_recs], dtype=np.int64)
    y_val = np.array([r.label_idx for r in val_recs], dtype=np.int64)
    val_sources = [r.source_type for r in val_recs]
    branch_probs: dict[str, np.ndarray] = {}
    branch_evals: dict[str, Any] = {}

    # A. Visual Branch
    if not args.skip_visual:
        bbs = [args.backbone]
        if args.compare_convnext and "convnext_tiny" not in bbs:
            bbs.append("convnext_tiny")
        for bb in bbs:
            res = train_visual(
                train_recs, val_recs, backbone=bb, cache_dir=page_cache, output_dir=output_dir,
                epochs=args.epochs, freeze_epochs=args.freeze_epochs, batch_size=args.batch_size,
                image_size=args.image_size, num_workers=args.num_workers, dpi=args.dpi, pretrained=not args.no_pretrained,
            )
            k = f"visual_{bb}"
            branch_probs[k] = res["val_probs"]
            branch_evals[k] = evaluate_predictions(res["val_probs"], y_val, val_sources, k)

    # B. OCR Text Branch + C. Layout Branch
    if args.enable_paddle_ocr or not args.skip_layout:
        tr_ocr = [extract_ocr_cached(render_page_cached(Path(r.file_path), r.page_index, page_cache, args.dpi), ocr_cache, args.enable_paddle_ocr) for r in train_recs]
        va_ocr = [extract_ocr_cached(render_page_cached(Path(r.file_path), r.page_index, page_cache, args.dpi), ocr_cache, args.enable_paddle_ocr) for r in val_recs]

        if args.enable_paddle_ocr:
            tr_txt, va_txt = [x["text"] for x in tr_ocr], [x["text"] for x in va_ocr]
            if any(t.strip() for t in tr_txt):
                cv_k = 3 if min(np.bincount(y_train)[np.bincount(y_train) > 0]) >= 3 else 2
                for name, clf in {
                    "linear_svm": CalibratedClassifierCV(LinearSVC(class_weight="balanced", random_state=args.seed), cv=cv_k),
                    "logreg": LogisticRegression(max_iter=2000, class_weight="balanced", C=2.0, random_state=args.seed),
                }.items():
                    vec = FeatureUnion([
                        ("word", TfidfVectorizer(ngram_range=(1, 2), max_features=8000, sublinear_tf=True)),
                        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), max_features=12000, sublinear_tf=True)),
                    ])
                    pipe = Pipeline([("tfidf", vec), ("clf", clf)]).fit(tr_txt, y_train)
                    vp = _expand_probs(pipe.predict_proba(va_txt), pipe.named_steps["clf"].classes_)
                    joblib.dump({"pipeline": pipe, "classes": CLASSES}, output_dir / f"ocr_{name}.joblib")
                    k = f"ocr_{name}"
                    branch_probs[k] = vp
                    branch_evals[k] = evaluate_predictions(vp, y_val, val_sources, k)
                    print(f"[OCR/{name}] val_acc={branch_evals[k]['accuracy']} | val_macro_f1={branch_evals[k]['macro_f1']}")

        if not args.skip_layout:
            X_tr = np.vstack([extract_layout_feats(render_page_cached(Path(r.file_path), r.page_index, page_cache, args.dpi), o) for r, o in zip(train_recs, tr_ocr)])
            X_va = np.vstack([extract_layout_feats(render_page_cached(Path(r.file_path), r.page_index, page_cache, args.dpi), o) for r, o in zip(val_recs, va_ocr)])
            lpipe = Pipeline([("scaler", StandardScaler()), ("clf", LogisticRegression(max_iter=2000, class_weight="balanced", random_state=args.seed))]).fit(X_tr, y_train)
            vp = _expand_probs(lpipe.predict_proba(X_va), lpipe.named_steps["clf"].classes_)
            joblib.dump({"pipeline": lpipe, "feature_names": LAYOUT_FEATURE_NAMES, "classes": CLASSES}, output_dir / "layout_logreg.joblib")
            branch_probs["layout_logreg"] = vp
            branch_evals["layout_logreg"] = evaluate_predictions(vp, y_val, val_sources, "layout_logreg")
            print(f"[Layout/logreg] val_acc={branch_evals['layout_logreg']['accuracy']} | val_macro_f1={branch_evals['layout_logreg']['macro_f1']}")

    # D. Fair Calibrated Fusion Comparison
    names = list(branch_probs.keys())
    temps = {n: fit_temperature(branch_probs[n], y_val) for n in names}
    best_name = max(names, key=lambda n: branch_evals[n]["macro_f1"])
    best_f1 = branch_evals[best_name]["macro_f1"]
    best_weights = {n: (1.0 if n == best_name else 0.0) for n in names}
    best_probs = branch_probs[best_name]
    selected_mode = f"single:{best_name}"

    if len(names) >= 2:
        grid = np.arange(0.0, 1.0 + 1e-9, 0.1)
        for combo in itertools.product(grid, repeat=len(names)):
            if abs(sum(combo) - 1.0) > 1e-6:
                continue
            w = {n: round(float(v), 3) for n, v in zip(names, combo)}
            fused = sum(w[n] * temperature_scale(branch_probs[n], temps[n]) for n in names if w[n] > 0)
            f1 = float(f1_score(y_val, fused.argmax(axis=1), average="macro", zero_division=0))
            if f1 > best_f1 + 1e-6:
                best_f1, best_weights, best_probs, selected_mode = f1, w, fused, "fusion"

    fusion_cfg = {
        "model_version": MODEL_VERSION, "classes": CLASSES,
        "selected_mode": selected_mode, "weights": best_weights,
        "temperatures": temps, "fusion_improved_over_best_single": selected_mode == "fusion",
    }
    (output_dir / "fusion_config.json").write_text(json.dumps(fusion_cfg, indent=2), encoding="utf-8")
    selected_eval = evaluate_predictions(best_probs, y_val, val_sources, selected_mode)
    full_report = {
        "model_version": MODEL_VERSION, "dataset_report": ds_report,
        "selected_model": selected_eval, "branch_comparisons": branch_evals,
        "fusion_config": fusion_cfg,
    }
    (output_dir / "evaluation_report.json").write_text(json.dumps(full_report, indent=2), encoding="utf-8")
    print(f"\nDONE! Saved to {output_dir}")
    print(f"Selected: {selected_mode} | val_acc={selected_eval['accuracy']} | val_macro_f1={selected_eval['macro_f1']} | ECE={selected_eval['ece']} | Brier={selected_eval['brier_score']}")


if __name__ == "__main__":
    main()
