"""Calibrated probability fusion for Starr Claims Document Intelligence V2.

Compares every individual branch fairly against weighted soft-voting fusion
and retains the genuinely best model by validation macro-F1 (never assumes
fusion beats individual branches).
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import f1_score


def temperature_scale(probs: np.ndarray, temperature: float) -> np.ndarray:
    eps = 1e-12
    log_p = np.log(np.clip(probs, eps, 1.0)) / max(0.05, temperature)
    log_p -= log_p.max(axis=1, keepdims=True)
    exp_p = np.exp(log_p)
    return exp_p / exp_p.sum(axis=1, keepdims=True)


def fit_temperature(probs: np.ndarray, y_true: np.ndarray) -> float:
    """Grid-search temperature minimizing multi-class NLL."""
    eps = 1e-12
    best_t = 1.0
    best_nll = float("inf")
    for t in np.linspace(0.5, 3.0, 26):
        scaled = temperature_scale(probs, float(t))
        nll = -np.log(np.clip(scaled[np.arange(len(y_true)), y_true], eps, 1.0)).mean()
        if nll < best_nll:
            best_nll = float(nll)
            best_t = float(t)
    return round(best_t, 3)


def fuse_probabilities(
    branch_probs: dict[str, np.ndarray],
    weights: dict[str, float],
    temperatures: dict[str, float] | None = None,
) -> np.ndarray:
    total_w = sum(weights.values())
    if total_w <= 0:
        raise ValueError("Fusion weights must sum to > 0")
    fused = None
    for name, probs in branch_probs.items():
        w = weights.get(name, 0.0)
        if w <= 0:
            continue
        p = temperature_scale(probs, temperatures[name]) if (temperatures and name in temperatures) else probs
        fused = (w / total_w) * p if fused is None else fused + (w / total_w) * p
    assert fused is not None
    return fused / np.clip(fused.sum(axis=1, keepdims=True), 1e-12, None)


def optimize_fusion(
    branch_val_probs: dict[str, np.ndarray],
    y_val: np.ndarray,
    output_path: Path | None = None,
    step: float = 0.1,
) -> dict[str, Any]:
    """Compare all single branches and weighted fusion candidates on validation macro-F1."""
    branch_names = list(branch_val_probs.keys())
    temperatures = {name: fit_temperature(probs, y_val) for name, probs in branch_val_probs.items()}

    single_scores: dict[str, float] = {}
    best_single_name = ""
    best_single_f1 = -1.0
    for name, probs in branch_val_probs.items():
        preds = probs.argmax(axis=1)
        f1 = float(f1_score(y_val, preds, average="macro", zero_division=0))
        single_scores[name] = round(f1, 5)
        if f1 > best_single_f1:
            best_single_f1 = f1
            best_single_name = name

    best_weights: dict[str, float] = {n: (1.0 if n == best_single_name else 0.0) for n in branch_names}
    best_f1 = best_single_f1
    best_probs = branch_val_probs[best_single_name]
    selected_mode = f"single:{best_single_name}"

    if len(branch_names) >= 2:
        grid = np.arange(0.0, 1.0 + 1e-9, step)
        for combo in itertools.product(grid, repeat=len(branch_names)):
            s = sum(combo)
            if abs(s - 1.0) > 1e-6:
                continue
            weights = {n: round(float(w), 3) for n, w in zip(branch_names, combo)}
            fused = fuse_probabilities(branch_val_probs, weights, temperatures=temperatures)
            preds = fused.argmax(axis=1)
            f1 = float(f1_score(y_val, preds, average="macro", zero_division=0))
            if f1 > best_f1 + 1e-6:
                best_f1 = f1
                best_weights = weights
                best_probs = fused
                selected_mode = "fusion"

    result = {
        "selected_mode": selected_mode,
        "best_val_macro_f1": round(best_f1, 5),
        "single_branch_macro_f1": single_scores,
        "weights": best_weights,
        "temperatures": temperatures,
        "fusion_improved_over_best_single": selected_mode == "fusion",
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return {**result, "val_probs": best_probs}
