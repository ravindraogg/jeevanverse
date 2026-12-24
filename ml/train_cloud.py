"""Starr Claims Document Intelligence V2 — Multi-branch Training Orchestrator.

Trains and fairly compares:
  A. Visual branch: EfficientNet-B0 (and optional ConvNeXt-Tiny) with aspect-ratio
     preserving letterbox resize, document-safe augmentations (NO flips),
     progressive fine-tuning, class-weighted loss, cosine LR, early stopping on macro-F1.
  B. OCR text branch: PaddleOCR (cached) + word/char TF-IDF + Linear SVM & LogReg.
  C. Layout branch: aspect ratio, ink density, morphological table lines, text stats,
     date/currency/ID regex patterns + calibrated LogReg.
  D. Calibrated fusion: temperature scaling + weighted soft voting compared against
     every individual branch; retains the genuinely best model by validation macro-F1.

By default, requires manually verified `labels.csv`. Heuristic silver labels are
disabled unless `--experimental-silver-labels` is explicitly passed.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import sys
from typing import Any

import numpy as np
import torch
import yaml

# Allow direct execution as `python ml/train_cloud.py` from repo root
_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from evaluate import evaluate_predictions, save_evaluation_report
from fusion import optimize_fusion
from layout_features import extract_layout_matrix, train_layout_branch
from ocr_classifier import extract_ocr_for_records, train_ocr_branch
from validate_dataset import (
    CLASSES,
    build_records,
    save_manifest,
    stratified_group_split,
)
from visual_model import train_visual_branch


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def load_config(config_path: Path | None) -> dict[str, Any]:
    if config_path and config_path.exists():
        return yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    return {}


def main() -> None:
    p = argparse.ArgumentParser(description="Train Starr Claims Document Intelligence V2")
    p.add_argument("--config", type=str, default="./ml/config.yaml")
    p.add_argument("--dataset-dir", type=str, default="")
    p.add_argument("--labels-csv", type=str, default="")
    p.add_argument("--output-dir", type=str, default="")
    p.add_argument("--backbone", type=str, default="", choices=["", "efficientnet_b0", "convnext_tiny"])
    p.add_argument("--compare-convnext", action="store_true", help="Also train ConvNeXt-Tiny for visual comparison")
    p.add_argument("--skip-visual", action="store_true")
    p.add_argument("--skip-ocr", action="store_true")
    p.add_argument("--skip-layout", action="store_true")
    p.add_argument("--enable-paddle-ocr", action="store_true", help="Run PaddleOCR for OCR/layout branches")
    p.add_argument("--epochs", type=int, default=0, help="Override visual.total_epochs")
    p.add_argument("--batch-size", type=int, default=0, help="Override visual.batch_size")
    p.add_argument("--num-workers", type=int, default=-1, help="Override visual.num_workers")
    p.add_argument(
        "--experimental-silver-labels",
        action="store_true",
        help="Explicitly allow heuristic silver labels (NEVER for production evaluation)",
    )
    p.add_argument("--dry-run", action="store_true", help="Validate dataset & splits without training")
    args = p.parse_args()

    cfg = load_config(Path(args.config))
    ds_cfg = cfg.get("dataset", {})
    vis_cfg = dict(cfg.get("visual", {}))
    ocr_cfg = dict(cfg.get("ocr", {}))
    fus_cfg = dict(cfg.get("fusion", {}))

    model_version = cfg.get("model_version", "doccls-v2.0.0")
    dataset_dir = Path(args.dataset_dir or ds_cfg.get("dataset_dir", "./dataset"))
    labels_csv = Path(args.labels_csv or ds_cfg.get("labels_csv", str(dataset_dir / "labels.csv")))
    output_dir = Path(args.output_dir or cfg.get("output_dir", "./ml/artifacts_v2"))
    cache_dir = Path(ds_cfg.get("cache_dir", "./ml/cache/pages"))
    ocr_cache_dir = Path(ds_cfg.get("ocr_cache_dir", "./ml/cache/ocr"))
    dpi = int(ds_cfg.get("render_dpi", 150))
    seed = int(ds_cfg.get("seed", 42))
    val_ratio = float(ds_cfg.get("val_ratio", 0.2))
    test_ratio = float(ds_cfg.get("test_ratio", 0.0))
    use_silver = bool(args.experimental_silver_labels or ds_cfg.get("experimental_silver_labels", False))

    if args.backbone:
        vis_cfg["backbone"] = args.backbone
    if args.epochs > 0:
        vis_cfg["total_epochs"] = args.epochs
    if args.batch_size > 0:
        vis_cfg["batch_size"] = args.batch_size
    if args.num_workers >= 0:
        vis_cfg["num_workers"] = args.num_workers

    set_seed(seed)

    if use_silver:
        print("WARNING: Running with --experimental-silver-labels. Metrics are NOT valid for production.")

    records, ds_report = build_records(
        dataset_dir=dataset_dir,
        labels_csv=None if use_silver else labels_csv,
        experimental_silver_labels=use_silver,
    )
    train_recs, val_recs, test_recs = stratified_group_split(
        records, val_ratio=val_ratio, test_ratio=test_ratio, seed=seed
    )
    manifest_path = output_dir / "dataset_manifest.json"
    save_manifest(records, ds_report, manifest_path)

    print(
        f"Dataset validated ({ds_report['label_mode']}): "
        f"{len(train_recs)} train, {len(val_recs)} val, {len(test_recs)} test "
        f"across {ds_report['total_claims']} claims"
    )
    print("Class distribution:", ds_report["class_distribution"])
    if ds_report["issues"]:
        print("Dataset issues:", ds_report["issues"])

    if args.dry_run:
        print(f"Manifest saved to {manifest_path}. Dry run complete.")
        return

    output_dir.mkdir(parents=True, exist_ok=True)
    y_val = np.array([r.label_idx for r in val_recs], dtype=np.int64)
    val_sources = [r.source_type for r in val_recs]

    branch_val_probs: dict[str, np.ndarray] = {}
    branch_reports: dict[str, Any] = {}

    # A. Visual Branch
    if not args.skip_visual:
        backbones = [vis_cfg.get("backbone", "efficientnet_b0")]
        if args.compare_convnext and "convnext_tiny" not in backbones:
            backbones.append("convnext_tiny")
        for bb in backbones:
            bb_cfg = dict(vis_cfg, backbone=bb)
            res = train_visual_branch(
                train_recs,
                val_recs,
                cache_dir=cache_dir,
                output_dir=output_dir,
                cfg=bb_cfg,
                model_version=model_version,
                dpi=dpi,
            )
            key = f"visual_{bb}"
            branch_val_probs[key] = res["val_probs"]
            branch_reports[key] = evaluate_predictions(
                res["val_probs"],
                y_val,
                source_types=val_sources,
                split_name="val",
                model_name=key,
            )

    # Extract OCR payloads once if OCR or layout branch runs
    train_ocr: list[dict[str, Any]] = []
    val_ocr: list[dict[str, Any]] = []
    if not args.skip_ocr or not args.skip_layout:
        train_ocr = extract_ocr_for_records(
            train_recs, cache_dir, ocr_cache_dir, dpi=dpi, lang=ocr_cfg.get("lang", "en"), enable_paddle=args.enable_paddle_ocr
        )
        val_ocr = extract_ocr_for_records(
            val_recs, cache_dir, ocr_cache_dir, dpi=dpi, lang=ocr_cfg.get("lang", "en"), enable_paddle=args.enable_paddle_ocr
        )

    # B. OCR Text Branch
    if not args.skip_ocr:
        train_texts = [x.get("text", "") for x in train_ocr]
        val_texts = [x.get("text", "") for x in val_ocr]
        if any(t.strip() for t in train_texts):
            ocr_res = train_ocr_branch(
                train_texts,
                [r.label_idx for r in train_recs],
                val_texts,
                [r.label_idx for r in val_recs],
                output_dir=output_dir,
                cfg=ocr_cfg,
            )
            for name, mres in ocr_res["models"].items():
                key = f"ocr_{name}"
                branch_val_probs[key] = mres["val_probs"]
                branch_reports[key] = evaluate_predictions(
                    mres["val_probs"],
                    y_val,
                    source_types=val_sources,
                    split_name="val",
                    model_name=key,
                )
        else:
            print("[OCR] Skipped TF-IDF training because OCR text is empty (pass --enable-paddle-ocr).")

    # C. Layout Branch
    if not args.skip_layout:
        X_train = extract_layout_matrix(train_recs, train_ocr, cache_dir, dpi=dpi)
        X_val = extract_layout_matrix(val_recs, val_ocr, cache_dir, dpi=dpi)
        lay_res = train_layout_branch(
            X_train,
            [r.label_idx for r in train_recs],
            X_val,
            [r.label_idx for r in val_recs],
            output_dir=output_dir,
        )
        branch_val_probs["layout_logreg"] = lay_res["val_probs"]
        branch_reports["layout_logreg"] = evaluate_predictions(
            lay_res["val_probs"],
            y_val,
            source_types=val_sources,
            split_name="val",
            model_name="layout_logreg",
        )

    if not branch_val_probs:
        raise RuntimeError("No branch produced validation predictions.")

    # D. Calibrated Fusion & Fair Model Selection
    fusion_res = optimize_fusion(
        branch_val_probs,
        y_val,
        output_path=None,
    )
    fusion_config = {
        "model_version": model_version,
        "classes": CLASSES,
        "selected_mode": fusion_res["selected_mode"],
        "weights": fusion_res["weights"],
        "temperatures": fusion_res["temperatures"],
        "uncertainty_threshold": fus_cfg.get("uncertainty_threshold", 0.65),
        "margin_threshold": fus_cfg.get("margin_threshold", 0.15),
        "fusion_improved_over_best_single": fusion_res["fusion_improved_over_best_single"],
    }
    (output_dir / "fusion_config.json").write_text(json.dumps(fusion_config, indent=2), encoding="utf-8")

    selected_eval = evaluate_predictions(
        fusion_res["val_probs"],
        y_val,
        source_types=val_sources,
        split_name="val",
        model_name=fusion_res["selected_mode"],
    )
    full_report = {
        "model_version": model_version,
        "dataset_report": ds_report,
        "selected_model": selected_eval,
        "branch_comparisons": branch_reports,
        "fusion_summary": {
            k: v for k, v in fusion_res.items() if k != "val_probs"
        },
    }
    save_evaluation_report(full_report, output_dir / "evaluation_report.json")
    print(f"Saved V2 artifacts and evaluation report to {output_dir}")
    print(
        f"Selected: {fusion_res['selected_mode']} | "
        f"val_acc={selected_eval['accuracy']} | val_macro_f1={selected_eval['macro_f1']} | "
        f"ECE={selected_eval['ece']} | Brier={selected_eval['brier_score']}"
    )


if __name__ == "__main__":
    main()
