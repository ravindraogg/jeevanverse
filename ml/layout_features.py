"""Layout & structural feature branch for Starr Claims Document Intelligence V2.

Extracts:
- Page aspect ratio and normalized dimensions.
- Header/body/footer ink density.
- Horizontal and vertical table/line density (OpenCV morphological kernels).
- OCR text block position statistics.
- Date, currency, and identity regex pattern counts.
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

import cv2
import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from validate_dataset import CLASSES, PageRecord, render_page_cached

_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b")
_CURRENCY_RE = re.compile(r"(?:\bRs\.?\s*|\bINR\s*)\d[\d,]*(?:\.\d{1,2})?", re.I)
_DECIMAL_AMT_RE = re.compile(r"\b\d{1,3}(?:,\d{3})*(?:\.\d{2})\b")
_POLICY_ID_RE = re.compile(r"\bSTH\d{5,}\b|\bIP\d{4,}\b|\bGSTIN\b", re.I)
_BILL_KW_RE = re.compile(r"\b(invoice|final bill|particulars|total|amount|room rent)\b", re.I)
_DISCHARGE_KW_RE = re.compile(r"\b(discharge summary|course in hospital|diagnosis|admitted|treating doctor)\b", re.I)
_RX_KW_RE = re.compile(r"\b(rx|tab|cap|mbbs|clinic|sos|od|bd|tds)\b", re.I)
_ID_KW_RE = re.compile(r"\b(starr health insurance|member|dob|sum insured|plan)\b", re.I)

FEATURE_NAMES = [
    "aspect_ratio",
    "ink_ratio_total",
    "ink_ratio_header",
    "ink_ratio_body",
    "ink_ratio_footer",
    "horiz_line_density",
    "vert_line_density",
    "text_block_count",
    "mean_block_y_norm",
    "std_block_y_norm",
    "char_count",
    "line_count",
    "date_count",
    "currency_count",
    "decimal_amt_count",
    "policy_id_count",
    "bill_kw_count",
    "discharge_kw_count",
    "rx_kw_count",
    "id_kw_count",
]


def extract_page_layout_features(png_path: Path, ocr_payload: dict[str, Any] | None = None) -> np.ndarray:
    gray = cv2.imread(str(png_path), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return np.zeros(len(FEATURE_NAMES), dtype=np.float32)

    h, w = gray.shape[:2]
    aspect_ratio = float(w) / max(1.0, float(h))

    # Threshold dark pixels (text/lines)
    _, thresh = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
    binary = (thresh > 0).astype(np.float32)
    ink_total = float(binary.mean())
    h1, h2 = int(h * 0.2), int(h * 0.8)
    ink_header = float(binary[:h1, :].mean()) if h1 > 0 else 0.0
    ink_body = float(binary[h1:h2, :].mean()) if h2 > h1 else 0.0
    ink_footer = float(binary[h2:, :].mean()) if h > h2 else 0.0

    # Horizontal and vertical line density for table detection
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, w // 25), 1))
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(15, h // 25)))
    horiz = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, hk)
    vert = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, vk)
    horiz_density = float((horiz > 0).mean())
    vert_density = float((vert > 0).mean())

    text = (ocr_payload or {}).get("text", "")
    blocks = (ocr_payload or {}).get("blocks", [])
    y_centers = []
    for b in blocks:
        box = b.get("bbox")
        if box and len(box) == 4:
            y_centers.append(((box[1] + box[3]) / 2.0) / max(1.0, float(h)))

    return np.array(
        [
            aspect_ratio,
            ink_total,
            ink_header,
            ink_body,
            ink_footer,
            horiz_density,
            vert_density,
            float(len(blocks)),
            float(np.mean(y_centers)) if y_centers else 0.0,
            float(np.std(y_centers)) if y_centers else 0.0,
            float(len(text)),
            float(len(text.splitlines())),
            float(len(_DATE_RE.findall(text))),
            float(len(_CURRENCY_RE.findall(text))),
            float(len(_DECIMAL_AMT_RE.findall(text))),
            float(len(_POLICY_ID_RE.findall(text))),
            float(len(_BILL_KW_RE.findall(text))),
            float(len(_DISCHARGE_KW_RE.findall(text))),
            float(len(_RX_KW_RE.findall(text))),
            float(len(_ID_KW_RE.findall(text))),
        ],
        dtype=np.float32,
    )


def extract_layout_matrix(
    records: list[PageRecord],
    ocr_payloads: list[dict[str, Any]],
    cache_dir: Path,
    dpi: int = 150,
) -> np.ndarray:
    rows = []
    for rec, ocr in zip(records, ocr_payloads):
        png_path = render_page_cached(Path(rec.file_path), rec.page_index, cache_dir, dpi=dpi)
        rows.append(extract_page_layout_features(png_path, ocr))
    return np.vstack(rows) if rows else np.zeros((0, len(FEATURE_NAMES)), dtype=np.float32)


def train_layout_branch(
    X_train: np.ndarray,
    y_train: list[int],
    X_val: np.ndarray,
    y_val: list[int],
    *,
    output_dir: Path,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    y_tr = np.array(y_train, dtype=np.int64)
    y_va = np.array(y_val, dtype=np.int64)

    pipe = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=2000, class_weight="balanced", random_state=42)),
        ]
    )
    pipe.fit(X_train, y_tr)
    raw_probs = pipe.predict_proba(X_val)
    full_probs = np.zeros((raw_probs.shape[0], len(CLASSES)), dtype=np.float32)
    for col_idx, cls_idx in enumerate(pipe.named_steps["clf"].classes_):
        full_probs[:, int(cls_idx)] = raw_probs[:, col_idx]

    preds = full_probs.argmax(axis=1)
    macro_f1 = float(f1_score(y_va, preds, average="macro", zero_division=0))
    acc = float((preds == y_va).mean())
    model_path = output_dir / "layout_logreg.joblib"
    joblib.dump({"pipeline": pipe, "feature_names": FEATURE_NAMES, "classes": CLASSES}, model_path)
    print(f"[Layout/logreg] val_acc={acc:.4f} | val_macro_f1={macro_f1:.4f}")
    return {
        "model_path": str(model_path),
        "val_acc": acc,
        "val_macro_f1": macro_f1,
        "val_probs": full_probs,
    }
