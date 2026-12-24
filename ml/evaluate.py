"""Comprehensive evaluation & calibration metrics for Starr Claims Document Intelligence V2."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    roc_auc_score,
)

from validate_dataset import CLASSES


def expected_calibration_error(probs: np.ndarray, y_true: np.ndarray, n_bins: int = 10) -> float:
    confidences = probs.max(axis=1)
    predictions = probs.argmax(axis=1)
    accuracies = (predictions == y_true).astype(np.float64)
    ece = 0.0
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    for lo, hi in zip(bins[:-1], bins[1:]):
        mask = (confidences > lo) & (confidences <= hi)
        if mask.any():
            ece += abs(accuracies[mask].mean() - confidences[mask].mean()) * (mask.sum() / len(y_true))
    return float(ece)


def multiclass_brier_score(probs: np.ndarray, y_true: np.ndarray, num_classes: int) -> float:
    one_hot = np.zeros((len(y_true), num_classes), dtype=np.float64)
    one_hot[np.arange(len(y_true)), y_true] = 1.0
    return float(np.mean(np.sum((probs - one_hot) ** 2, axis=1)))


def evaluate_predictions(
    probs: np.ndarray,
    y_true: np.ndarray,
    *,
    source_types: list[str] | None = None,
    split_name: str = "val",
    model_name: str = "model",
) -> dict[str, Any]:
    """Compute full classification, calibration, ROC-AUC, and per-source metrics."""
    if len(y_true) == 0:
        return {"model_name": model_name, "split": split_name, "n_samples": 0}

    y_pred = probs.argmax(axis=1)
    labels_all = list(range(len(CLASSES)))
    present = sorted(set(y_true.tolist()))

    acc = float(accuracy_score(y_true, y_pred))
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(y_true, y_pred, average="weighted", zero_division=0))
    cm = confusion_matrix(y_true, y_pred, labels=labels_all).tolist()
    report = classification_report(
        y_true,
        y_pred,
        labels=labels_all,
        target_names=CLASSES,
        output_dict=True,
        zero_division=0,
    )

    roc_auc_ovr = None
    if len(present) >= 2:
        try:
            roc_auc_ovr = float(
                roc_auc_score(
                    y_true,
                    probs,
                    multi_class="ovr",
                    average="macro",
                    labels=labels_all,
                )
            )
        except ValueError:
            roc_auc_ovr = None

    ece = expected_calibration_error(probs, y_true)
    brier = multiclass_brier_score(probs, y_true, len(CLASSES))

    by_source: dict[str, Any] = {}
    if source_types is not None and len(source_types) == len(y_true):
        for src in sorted(set(source_types)):
            idx = [i for i, s in enumerate(source_types) if s == src]
            st_true = y_true[idx]
            st_pred = y_pred[idx]
            by_source[src] = {
                "n_samples": len(idx),
                "accuracy": round(float(accuracy_score(st_true, st_pred)), 5),
                "macro_f1": round(float(f1_score(st_true, st_pred, average="macro", zero_division=0)), 5),
            }

    return {
        "model_name": model_name,
        "split": split_name,
        "n_samples": int(len(y_true)),
        "accuracy": round(acc, 5),
        "macro_f1": round(macro_f1, 5),
        "weighted_f1": round(weighted_f1, 5),
        "roc_auc_ovr_macro": round(roc_auc_ovr, 5) if roc_auc_ovr is not None else None,
        "ece": round(ece, 5),
        "brier_score": round(brier, 5),
        "confusion_matrix": cm,
        "class_names": CLASSES,
        "classification_report": report,
        "by_source_type": by_source,
    }


def save_evaluation_report(report: dict[str, Any], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser(description="Inspect a saved V2 evaluation report")
    p.add_argument("--report-json", type=str, required=True)
    args = p.parse_args()
    data = json.loads(Path(args.report_json).read_text(encoding="utf-8"))
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
