"""Visual classification branch for Starr Claims Document Intelligence V2.

Supports pretrained EfficientNet-B0 (primary) and ConvNeXt-Tiny (comparison) with:
- Aspect-ratio-preserving letterbox resize (no stretching).
- Document-safe augmentations (small rotation, affine jitter, brightness/contrast; NO flips).
- Progressive fine-tuning (freeze backbone -> unfreeze selected top stages).
- Class-weighted loss, AdamW with differential learning rates, cosine LR schedule.
- Early stopping and best checkpoint selection on validation macro-F1.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import time
from typing import Any

import numpy as np
from PIL import Image, ImageOps
from sklearn.metrics import f1_score
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms

from validate_dataset import CLASSES, PageRecord, render_page_cached


class LetterboxResize:
    """Resize preserving aspect ratio and pad to a square canvas."""

    def __init__(self, size: int = 256, fill: tuple[int, int, int] = (255, 255, 255)) -> None:
        self.size = size
        self.fill = fill

    def __call__(self, img: Image.Image) -> Image.Image:
        img = img.convert("RGB")
        w, h = img.size
        if w == 0 or h == 0:
            return Image.new("RGB", (self.size, self.size), self.fill)
        scale = min(self.size / w, self.size / h)
        new_w = max(1, int(round(w * scale)))
        new_h = max(1, int(round(h * scale)))
        resized = img.resize((new_w, new_h), Image.Resampling.BILINEAR)
        pad_l = (self.size - new_w) // 2
        pad_t = (self.size - new_h) // 2
        pad_r = self.size - new_w - pad_l
        pad_b = self.size - new_h - pad_t
        return ImageOps.expand(resized, border=(pad_l, pad_t, pad_r, pad_b), fill=self.fill)


def build_transforms(image_size: int = 256, pad_fill: tuple[int, int, int] = (255, 255, 255)):
    """Document-safe transforms: explicitly excludes horizontal and vertical flips."""
    train_tf = transforms.Compose(
        [
            LetterboxResize(image_size, fill=pad_fill),
            transforms.RandomAffine(degrees=4, translate=(0.03, 0.03), scale=(0.95, 1.05), fill=pad_fill),
            transforms.ColorJitter(brightness=0.15, contrast=0.18, saturation=0.08),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
        ]
    )
    eval_tf = transforms.Compose(
        [
            LetterboxResize(image_size, fill=pad_fill),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
        ]
    )
    return train_tf, eval_tf


class CachedPageImageDataset(Dataset):
    def __init__(
        self,
        records: list[PageRecord],
        cache_dir: Path,
        transform: transforms.Compose,
        dpi: int = 150,
    ) -> None:
        self.records = records
        self.cache_dir = cache_dir
        self.transform = transform
        self.dpi = dpi

    def __len__(self) -> int:
        return len(self.records)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, int]:
        rec = self.records[idx]
        png_path = render_page_cached(Path(rec.file_path), rec.page_index, self.cache_dir, dpi=self.dpi)
        with Image.open(png_path) as img:
            tensor = self.transform(img.convert("RGB"))
        return tensor, rec.label_idx


def build_visual_backbone(backbone: str, num_classes: int, pretrained: bool = True) -> nn.Module:
    if backbone == "efficientnet_b0":
        weights = models.EfficientNet_B0_Weights.DEFAULT if pretrained else None
        model = models.efficientnet_b0(weights=weights)
        in_features = model.classifier[-1].in_features
        model.classifier[-1] = nn.Linear(in_features, num_classes)
        return model
    if backbone == "convnext_tiny":
        weights = models.ConvNeXt_Tiny_Weights.DEFAULT if pretrained else None
        model = models.convnext_tiny(weights=weights)
        in_features = model.classifier[-1].in_features
        model.classifier[-1] = nn.Linear(in_features, num_classes)
        return model
    raise ValueError(f"Unsupported visual backbone: {backbone}. Use 'efficientnet_b0' or 'convnext_tiny'.")


def freeze_backbone(model: nn.Module) -> None:
    for name, param in model.named_parameters():
        if "classifier" in name:
            param.requires_grad = True
        else:
            param.requires_grad = False


def unfreeze_top_layers(model: nn.Module, backbone: str) -> None:
    """Unfreeze upper feature blocks for progressive fine-tuning."""
    if backbone == "efficientnet_b0":
        for name, param in model.named_parameters():
            if "classifier" in name or name.startswith(("features.5", "features.6", "features.7", "features.8")):
                param.requires_grad = True
    elif backbone == "convnext_tiny":
        for name, param in model.named_parameters():
            if "classifier" in name or name.startswith(("features.5", "features.6", "features.7")):
                param.requires_grad = True
    else:
        for param in model.parameters():
            param.requires_grad = True


def compute_class_weights(records: list[PageRecord], num_classes: int) -> torch.Tensor:
    counts = Counter(r.label_idx for r in records)
    total = max(1, len(records))
    weights = []
    for c in range(num_classes):
        cnt = counts.get(c, 0)
        if cnt == 0:
            weights.append(1.0)
        else:
            weights.append(total / (num_classes * cnt))
    return torch.tensor(weights, dtype=torch.float32)


@torch.no_grad()
def predict_probs(model: nn.Module, loader: DataLoader, device: torch.device) -> tuple[np.ndarray, np.ndarray]:
    model.eval()
    all_probs: list[np.ndarray] = []
    all_targets: list[int] = []
    for x, y in loader:
        x = x.to(device)
        probs = torch.softmax(model(x), dim=1).cpu().numpy()
        all_probs.append(probs)
        all_targets.extend(y.numpy().tolist())
    if not all_probs:
        return np.zeros((0, len(CLASSES)), dtype=np.float32), np.zeros((0,), dtype=np.int64)
    return np.vstack(all_probs), np.array(all_targets, dtype=np.int64)


def train_visual_branch(
    train_records: list[PageRecord],
    val_records: list[PageRecord],
    *,
    cache_dir: Path,
    output_dir: Path,
    cfg: dict[str, Any],
    model_version: str = "doccls-v2.0.0",
    dpi: int = 150,
) -> dict[str, Any]:
    backbone = cfg.get("backbone", "efficientnet_b0")
    image_size = int(cfg.get("image_size", 256))
    batch_size = int(cfg.get("batch_size", 16))
    num_workers = int(cfg.get("num_workers", 2))
    freeze_epochs = int(cfg.get("freeze_epochs", 3))
    total_epochs = int(cfg.get("total_epochs", 20))
    head_lr = float(cfg.get("head_lr", 1e-3))
    backbone_lr = float(cfg.get("backbone_lr", 1e-4))
    weight_decay = float(cfg.get("weight_decay", 1e-2))
    patience = int(cfg.get("early_stopping_patience", 5))
    use_class_weights = bool(cfg.get("class_weighted_loss", True))
    pretrained = bool(cfg.get("use_pretrained", True))
    pad_fill = tuple(cfg.get("pad_fill_rgb", [255, 255, 255]))

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    train_tf, eval_tf = build_transforms(image_size, pad_fill=pad_fill)  # type: ignore[arg-type]

    train_loader = DataLoader(
        CachedPageImageDataset(train_records, cache_dir, train_tf, dpi=dpi),
        batch_size=batch_size,
        shuffle=True,
        num_workers=num_workers,
    )
    val_loader = DataLoader(
        CachedPageImageDataset(val_records, cache_dir, eval_tf, dpi=dpi),
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
    )

    model = build_visual_backbone(backbone, len(CLASSES), pretrained=pretrained).to(device)
    freeze_backbone(model)

    if use_class_weights:
        cw = compute_class_weights(train_records, len(CLASSES)).to(device)
        criterion = nn.CrossEntropyLoss(weight=cw)
    else:
        criterion = nn.CrossEntropyLoss()

    optimizer = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad],
        lr=head_lr,
        weight_decay=weight_decay,
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, total_epochs))

    output_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = output_dir / f"visual_{backbone}_best.pt"
    best_val_f1 = -1.0
    best_val_probs = np.zeros((0, len(CLASSES)), dtype=np.float32)
    best_val_targets = np.zeros((0,), dtype=np.int64)
    epochs_no_improve = 0
    history: list[dict[str, Any]] = []

    for epoch in range(1, total_epochs + 1):
        if epoch == freeze_epochs + 1:
            unfreeze_top_layers(model, backbone)
            head_params = [p for n, p in model.named_parameters() if p.requires_grad and "classifier" in n]
            body_params = [p for n, p in model.named_parameters() if p.requires_grad and "classifier" not in n]
            optimizer = torch.optim.AdamW(
                [
                    {"params": body_params, "lr": backbone_lr},
                    {"params": head_params, "lr": head_lr * 0.5},
                ],
                weight_decay=weight_decay,
            )
            remaining = max(1, total_epochs - freeze_epochs)
            scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=remaining)

        t0 = time.time()
        model.train()
        running_loss = 0.0
        for x, y in train_loader:
            x, y = x.to(device), y.to(device)
            optimizer.zero_grad()
            logits = model(x)
            loss = criterion(logits, y)
            loss.backward()
            optimizer.step()
            running_loss += loss.item() * x.size(0)
        scheduler.step()

        train_loss = running_loss / max(1, len(train_records))
        val_probs, val_targets = predict_probs(model, val_loader, device)
        val_preds = val_probs.argmax(axis=1) if len(val_probs) else np.array([])
        val_acc = float((val_preds == val_targets).mean()) if len(val_targets) else 0.0
        val_macro_f1 = float(f1_score(val_targets, val_preds, average="macro", zero_division=0)) if len(val_targets) else 0.0
        elapsed = round(time.time() - t0, 2)

        row = {
            "epoch": epoch,
            "phase": "frozen_head" if epoch <= freeze_epochs else "fine_tune",
            "train_loss": round(train_loss, 5),
            "val_acc": round(val_acc, 5),
            "val_macro_f1": round(val_macro_f1, 5),
            "lr": round(optimizer.param_groups[-1]["lr"], 7),
            "seconds": elapsed,
        }
        history.append(row)
        print(
            f"[Visual/{backbone}] Epoch {epoch:02d}/{total_epochs} ({row['phase']}) | "
            f"loss={train_loss:.4f} | val_acc={val_acc:.4f} | val_macro_f1={val_macro_f1:.4f} | {elapsed}s"
        )

        if val_macro_f1 > best_val_f1:
            best_val_f1 = val_macro_f1
            best_val_probs = val_probs
            best_val_targets = val_targets
            epochs_no_improve = 0
            torch.save(
                {
                    "model_version": model_version,
                    "backbone": backbone,
                    "classes": CLASSES,
                    "config": cfg,
                    "epoch": epoch,
                    "best_val_macro_f1": best_val_f1,
                    "model_state_dict": model.state_dict(),
                    "optimizer_state_dict": optimizer.state_dict(),
                    "history": history,
                },
                ckpt_path,
            )
        else:
            epochs_no_improve += 1
            if epochs_no_improve >= patience and epoch > freeze_epochs:
                print(f"[Visual/{backbone}] Early stopping at epoch {epoch} (patience={patience})")
                break

    return {
        "backbone": backbone,
        "checkpoint_path": str(ckpt_path),
        "best_val_macro_f1": best_val_f1,
        "val_probs": best_val_probs,
        "val_targets": best_val_targets,
        "history": history,
    }
