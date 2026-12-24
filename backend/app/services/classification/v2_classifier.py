"""Lazy production inference wrapper for the trained V2 EfficientNet-B0 page classifier."""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

_MODEL_STATE: dict[str, Any] = {"loaded": False, "model": None, "transform": None, "classes": [], "version": None, "temperature": 1.0}


def _find_artifacts_dir() -> Path | None:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "ml" / "artifacts_v2"
        if (candidate / "visual_efficientnet_b0_best.pt").exists():
            return candidate
    return None


class _LetterboxResize:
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


def _ensure_loaded() -> bool:
    if _MODEL_STATE["loaded"]:
        return _MODEL_STATE["model"] is not None

    _MODEL_STATE["loaded"] = True
    art_dir = _find_artifacts_dir()
    if art_dir is None:
        logger.info("V2 visual checkpoint not found; falling back to OCR keyword classifier.")
        return False

    try:
        import torch
        import torch.nn as nn
        from torchvision import models, transforms

        fusion_cfg = json.loads((art_dir / "fusion_config.json").read_text(encoding="utf-8"))
        classes = fusion_cfg.get("classes", ["bill", "discharge", "prescription", "id", "other"])
        temp = float(fusion_cfg.get("temperatures", {}).get("visual_efficientnet_b0", 1.0))
        ckpt = torch.load(art_dir / "visual_efficientnet_b0_best.pt", map_location="cpu", weights_only=False)
        image_size = int(ckpt.get("image_size", 256))

        model = models.efficientnet_b0(weights=None)
        model.classifier[-1] = nn.Linear(model.classifier[-1].in_features, len(classes))
        model.load_state_dict(ckpt["model_state_dict"])
        model.eval()

        tf = transforms.Compose([
            _LetterboxResize(image_size),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
        ])

        _MODEL_STATE.update({
            "model": model,
            "transform": tf,
            "classes": classes,
            "version": fusion_cfg.get("model_version", "doccls-v2.0.0"),
            "temperature": max(0.05, temp),
            "torch": torch,
            "artifacts_dir": str(art_dir),
        })
        logger.info("Loaded V2 EfficientNet-B0 classifier from %s", art_dir)
        return True
    except Exception as exc:
        logger.warning("Failed to load V2 visual classifier: %s", exc)
        return False


def classify_page_image_v2(png_bytes: bytes) -> tuple[str, float, dict[str, float], str] | None:
    """Return (label, confidence, per_class_probs, model_version) or None if unavailable."""
    if not _ensure_loaded():
        return None
    torch = _MODEL_STATE["torch"]
    model = _MODEL_STATE["model"]
    tf = _MODEL_STATE["transform"]
    classes = _MODEL_STATE["classes"]
    temp = _MODEL_STATE["temperature"]

    with Image.open(io.BytesIO(png_bytes)) as img:
        x = tf(img.convert("RGB")).unsqueeze(0)
    with torch.no_grad():
        logits = model(x) / temp
        probs = torch.softmax(logits, dim=1)[0].tolist()

    top_idx = int(max(range(len(probs)), key=lambda i: probs[i]))
    prob_map = {cls: round(float(probs[i]), 5) for i, cls in enumerate(classes)}
    return classes[top_idx], float(probs[top_idx]), prob_map, str(_MODEL_STATE["version"])


def get_model_status() -> dict[str, Any]:
    loaded = _ensure_loaded()
    art_dir = _find_artifacts_dir()
    eval_report = None
    if art_dir and (art_dir / "evaluation_report.json").exists():
        data = json.loads((art_dir / "evaluation_report.json").read_text(encoding="utf-8"))
        eval_report = data.get("selected_model")
    return {
        "loaded": loaded,
        "model_version": _MODEL_STATE["version"] if loaded else None,
        "backbone": "efficientnet_b0" if loaded else None,
        "classes": _MODEL_STATE["classes"] if loaded else [],
        "selected_evaluation": eval_report,
    }
