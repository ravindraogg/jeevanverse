"""Production batch inference module for Starr Claims Document Intelligence V2.

Returns per-page:
- Predicted label & confidence
- Full per-class probability distribution
- Extracted OCR text (when OCR branch is enabled)
- Human review routing flag (uncertainty + top-2 margin)
- Model version tracking
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from PIL import Image
import torch

from fusion import fuse_probabilities
from layout_features import extract_page_layout_features
from ocr_classifier import extract_ocr_cached
from validate_dataset import CLASSES, get_num_pages, render_page_cached
from visual_model import build_transforms, build_visual_backbone


@dataclass
class PagePrediction:
    file_path: str
    page_index: int
    predicted_label: str
    confidence: float
    margin_top2: float
    needs_human_review: bool
    review_reason: str | None
    probabilities: dict[str, float]
    ocr_text: str
    model_version: str


class DocumentClassifierV2:
    def __init__(
        self,
        artifacts_dir: Path,
        *,
        uncertainty_threshold: float = 0.65,
        margin_threshold: float = 0.15,
        enable_paddle_ocr: bool = False,
        cache_dir: Path | None = None,
    ) -> None:
        self.artifacts_dir = Path(artifacts_dir)
        self.uncertainty_threshold = uncertainty_threshold
        self.margin_threshold = margin_threshold
        self.enable_paddle_ocr = enable_paddle_ocr
        self.cache_dir = cache_dir or (self.artifacts_dir / "_infer_cache")
        self.ocr_cache_dir = self.cache_dir / "ocr"

        self.fusion_cfg = json.loads((self.artifacts_dir / "fusion_config.json").read_text(encoding="utf-8"))
        self.weights: dict[str, float] = self.fusion_cfg.get("weights", {})
        self.temperatures: dict[str, float] = self.fusion_cfg.get("temperatures", {})
        self.model_version: str = self.fusion_cfg.get("model_version", "doccls-v2.0.0")
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

        self.visual_models: dict[str, tuple[torch.nn.Module, Any]] = {}
        for name, weight in self.weights.items():
            if weight <= 0:
                continue
            if name.startswith("visual_"):
                backbone = name.removeprefix("visual_")
                ckpt = torch.load(
                    self.artifacts_dir / f"visual_{backbone}_best.pt",
                    map_location=self.device,
                    weights_only=False,
                )
                model = build_visual_backbone(backbone, len(CLASSES), pretrained=False).to(self.device)
                model.load_state_dict(ckpt["model_state_dict"])
                model.eval()
                _, eval_tf = build_transforms(int(ckpt["config"].get("image_size", 256)))
                self.visual_models[name] = (model, eval_tf)

        self.ocr_models: dict[str, Any] = {}
        for name in ("ocr_linear_svm", "ocr_logreg"):
            path = self.artifacts_dir / f"{name}.joblib"
            if path.exists() and self.weights.get(name, 0.0) > 0:
                self.ocr_models[name] = joblib.load(path)["pipeline"]

        self.layout_model = None
        layout_path = self.artifacts_dir / "layout_logreg.joblib"
        if layout_path.exists() and self.weights.get("layout_logreg", 0.0) > 0:
            self.layout_model = joblib.load(layout_path)["pipeline"]

    @torch.no_grad()
    def predict_files(self, file_paths: list[Path], dpi: int = 150) -> list[PagePrediction]:
        results: list[PagePrediction] = []
        for fpath in file_paths:
            for pidx in range(get_num_pages(fpath)):
                png_path = render_page_cached(fpath, pidx, self.cache_dir / "pages", dpi=dpi)
                ocr_payload = extract_ocr_cached(
                    png_path,
                    self.ocr_cache_dir,
                    enable_paddle=self.enable_paddle_ocr,
                )
                ocr_text = ocr_payload.get("text", "")

                branch_probs: dict[str, np.ndarray] = {}
                for name, (model, eval_tf) in self.visual_models.items():
                    with Image.open(png_path) as img:
                        x = eval_tf(img.convert("RGB")).unsqueeze(0).to(self.device)
                    probs = torch.softmax(model(x), dim=1).cpu().numpy()
                    branch_probs[name] = probs

                for name, pipe in self.ocr_models.items():
                    raw = pipe.predict_proba([ocr_text])
                    full = np.zeros((1, len(CLASSES)), dtype=np.float32)
                    for col, cls_idx in enumerate(pipe.named_steps["clf"].classes_):
                        full[:, int(cls_idx)] = raw[:, col]
                    branch_probs[name] = full

                if self.layout_model is not None:
                    feats = extract_page_layout_features(png_path, ocr_payload).reshape(1, -1)
                    raw = self.layout_model.predict_proba(feats)
                    full = np.zeros((1, len(CLASSES)), dtype=np.float32)
                    for col, cls_idx in enumerate(self.layout_model.named_steps["clf"].classes_):
                        full[:, int(cls_idx)] = raw[:, col]
                    branch_probs["layout_logreg"] = full

                fused = fuse_probabilities(branch_probs, self.weights, self.temperatures)[0]
                order = np.argsort(fused)[::-1]
                top_idx, second_idx = int(order[0]), int(order[1])
                conf = float(fused[top_idx])
                margin = float(fused[top_idx] - fused[second_idx])

                reasons = []
                if conf < self.uncertainty_threshold:
                    reasons.append(f"low_confidence({conf:.3f}<{self.uncertainty_threshold})")
                if margin < self.margin_threshold:
                    reasons.append(f"low_margin({margin:.3f}<{self.margin_threshold})")

                results.append(
                    PagePrediction(
                        file_path=str(fpath),
                        page_index=pidx,
                        predicted_label=CLASSES[top_idx],
                        confidence=round(conf, 5),
                        margin_top2=round(margin, 5),
                        needs_human_review=len(reasons) > 0,
                        review_reason="; ".join(reasons) if reasons else None,
                        probabilities={cls: round(float(fused[i]), 5) for i, cls in enumerate(CLASSES)},
                        ocr_text=ocr_text,
                        model_version=self.model_version,
                    )
                )
        return results


def main() -> None:
    p = argparse.ArgumentParser(description="Batch page inference with DocumentClassifierV2")
    p.add_argument("--artifacts-dir", type=str, default="./ml/artifacts_v2")
    p.add_argument("--inputs", nargs="+", required=True)
    p.add_argument("--enable-paddle-ocr", action="store_true")
    p.add_argument("--uncertainty-threshold", type=float, default=0.65)
    p.add_argument("--margin-threshold", type=float, default=0.15)
    args = p.parse_args()

    clf = DocumentClassifierV2(
        Path(args.artifacts_dir),
        uncertainty_threshold=args.uncertainty_threshold,
        margin_threshold=args.margin_threshold,
        enable_paddle_ocr=args.enable_paddle_ocr,
    )
    preds = clf.predict_files([Path(x) for x in args.inputs])
    print(json.dumps([asdict(x) for x in preds], indent=2))


if __name__ == "__main__":
    main()
