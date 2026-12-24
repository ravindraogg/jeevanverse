"""OCR text classification branch for Starr Claims Document Intelligence V2.

- Lazy PaddleOCR integration with persistent JSON cache per rendered page.
- Combined Word (1-2) and Character (3-5) TF-IDF features.
- Independent baselines: Calibrated Linear SVM and Logistic Regression.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

from validate_dataset import CLASSES, PageRecord, render_page_cached

_PADDLE_INSTANCE = None


def _get_paddle_ocr(lang: str = "en"):
    global _PADDLE_INSTANCE
    if _PADDLE_INSTANCE is None:
        from paddleocr import PaddleOCR  # lazy import

        _PADDLE_INSTANCE = PaddleOCR(use_angle_cls=False, lang=lang)
    return _PADDLE_INSTANCE


def extract_ocr_cached(
    png_path: Path,
    ocr_cache_dir: Path,
    lang: str = "en",
    enable_paddle: bool = True,
) -> dict[str, Any]:
    """Extract OCR text + bounding blocks with disk caching."""
    ocr_cache_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(str(png_path.resolve()).encode("utf-8")).hexdigest()[:16]
    cache_file = ocr_cache_dir / f"{png_path.stem}_{key}.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    if not enable_paddle:
        return {"text": "", "blocks": [], "engine": "disabled"}

    ocr = _get_paddle_ocr(lang=lang)
    result = ocr.predict(str(png_path))
    texts: list[str] = []
    blocks: list[dict[str, Any]] = []
    for item in result or []:
        if isinstance(item, dict):
            rec_texts = item.get("rec_texts", [])
            rec_scores = item.get("rec_scores", [0.0] * len(rec_texts))
            rec_polys = item.get("rec_polys", [None] * len(rec_texts))
            for txt, score, poly in zip(rec_texts, rec_scores, rec_polys):
                texts.append(str(txt))
                box = None
                if poly is not None:
                    arr = np.asarray(poly, dtype=float)
                    box = [float(arr[:, 0].min()), float(arr[:, 1].min()), float(arr[:, 0].max()), float(arr[:, 1].max())]
                blocks.append({"text": str(txt), "confidence": float(score), "bbox": box})

    payload = {"text": "\n".join(texts), "blocks": blocks, "engine": "paddleocr"}
    cache_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return payload


def extract_ocr_for_records(
    records: list[PageRecord],
    page_cache_dir: Path,
    ocr_cache_dir: Path,
    dpi: int = 150,
    lang: str = "en",
    enable_paddle: bool = True,
) -> list[dict[str, Any]]:
    outputs: list[dict[str, Any]] = []
    for rec in records:
        png_path = render_page_cached(Path(rec.file_path), rec.page_index, page_cache_dir, dpi=dpi)
        outputs.append(extract_ocr_cached(png_path, ocr_cache_dir, lang=lang, enable_paddle=enable_paddle))
    return outputs


def build_tfidf_vectorizer(cfg: dict[str, Any]) -> FeatureUnion:
    word_range = tuple(cfg.get("word_ngram_range", [1, 2]))
    char_range = tuple(cfg.get("char_ngram_range", [3, 5]))
    max_word = int(cfg.get("max_word_features", 8000))
    max_char = int(cfg.get("max_char_features", 12000))
    min_df = int(cfg.get("min_df", 1))
    return FeatureUnion(
        [
            (
                "word",
                TfidfVectorizer(
                    ngram_range=word_range,
                    max_features=max_word,
                    min_df=min_df,
                    sublinear_tf=True,
                ),
            ),
            (
                "char",
                TfidfVectorizer(
                    analyzer="char_wb",
                    ngram_range=char_range,
                    max_features=max_char,
                    min_df=min_df,
                    sublinear_tf=True,
                ),
            ),
        ]
    )


def _expand_probs(probs: np.ndarray, present_classes: np.ndarray, num_classes: int) -> np.ndarray:
    full = np.zeros((probs.shape[0], num_classes), dtype=np.float32)
    for col_idx, cls_idx in enumerate(present_classes):
        full[:, int(cls_idx)] = probs[:, col_idx]
    return full


def train_ocr_branch(
    train_texts: list[str],
    train_labels: list[int],
    val_texts: list[str],
    val_labels: list[int],
    *,
    output_dir: Path,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    """Train and independently compare Linear SVM and Logistic Regression OCR baselines."""
    output_dir.mkdir(parents=True, exist_ok=True)
    y_train = np.array(train_labels, dtype=np.int64)
    y_val = np.array(val_labels, dtype=np.int64)

    models_spec = {
        "linear_svm": CalibratedClassifierCV(
            LinearSVC(class_weight="balanced", random_state=42),
            cv=3 if min(np.bincount(y_train)[np.bincount(y_train) > 0]) >= 3 else 2,
        ),
        "logreg": LogisticRegression(
            max_iter=2000,
            class_weight="balanced",
            C=2.0,
            random_state=42,
        ),
    }

    results: dict[str, Any] = {}
    best_name = None
    best_f1 = -1.0

    for name, clf in models_spec.items():
        pipe = Pipeline([("tfidf", build_tfidf_vectorizer(cfg)), ("clf", clf)])
        pipe.fit(train_texts, y_train)
        raw_val_probs = pipe.predict_proba(val_texts)
        val_probs = _expand_probs(raw_val_probs, pipe.named_steps["clf"].classes_, len(CLASSES))
        val_preds = val_probs.argmax(axis=1)
        macro_f1 = float(f1_score(y_val, val_preds, average="macro", zero_division=0))
        acc = float((val_preds == y_val).mean())
        model_path = output_dir / f"ocr_{name}.joblib"
        joblib.dump({"pipeline": pipe, "classes": CLASSES, "model_name": name}, model_path)
        print(f"[OCR/{name}] val_acc={acc:.4f} | val_macro_f1={macro_f1:.4f}")
        results[name] = {
            "model_path": str(model_path),
            "val_acc": acc,
            "val_macro_f1": macro_f1,
            "val_probs": val_probs,
        }
        if macro_f1 > best_f1:
            best_f1 = macro_f1
            best_name = name

    return {
        "best_model_name": best_name,
        "best_val_macro_f1": best_f1,
        "models": results,
    }
