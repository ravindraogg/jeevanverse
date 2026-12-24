# Starr Claims Document Intelligence V2

## Overview
V2 replaces the V1 single-branch silver-labeled baseline with a modular, audited, three-branch page classification pipeline (`bill`, `discharge`, `prescription`, `id`, `other`) designed for fair evaluation and production inference.

## Modules (`ml/`)
| File | Purpose |
| --- | --- |
| `config.yaml` | Reproducible training, augmentation, OCR, and fusion configuration |
| `requirements.txt` | Cloud/local ML dependencies |
| `validate_dataset.py` | Strict `labels.csv` validator, page cache, duplicate detector, stratified group split, manifest & blank template generator |
| `visual_model.py` | EfficientNet-B0 / ConvNeXt-Tiny, letterbox resize, no-flip augmentations, progressive fine-tuning, class-weighted loss, cosine LR, early stopping on macro-F1 |
| `ocr_classifier.py` | Cached PaddleOCR integration + word/char TF-IDF + calibrated Linear SVM & Logistic Regression baselines |
| `layout_features.py` | Aspect ratio, ink density, OpenCV line density, text block stats, date/currency/ID regex counts |
| `fusion.py` | Temperature scaling + grid-searched soft voting; compares fairly against every single branch |
| `evaluate.py` | Accuracy, macro/weighted F1, confusion matrix, classification report, ROC-AUC, ECE, Brier score, per-source breakdown |
| `infer.py` | Batch production inference with confidence, probabilities, OCR text, human-review routing, and model version |
| `train_cloud.py` | End-to-end training & comparison orchestrator |
| `MODEL_CARD.md` | Model card, intended use, and honest evaluation policy |

## Step 1: Create & Audit `labels.csv`
```powershell
python ml/validate_dataset.py --dataset-dir ./dataset --generate-template ./dataset/labels.csv
```
Fill in the verified `label` column (`bill`, `discharge`, `prescription`, `id`, `other`) for every page, then validate:
```powershell
python ml/validate_dataset.py --dataset-dir ./dataset --labels-csv ./dataset/labels.csv
```

## Step 2: Train & Compare in Cloud (GPU)
```bash
pip install -r ml/requirements.txt
# Also install paddlepaddle + paddleocr in your cloud environment for OCR branch:
pip install paddlepaddle paddleocr

python ml/train_cloud.py \
  --config ml/config.yaml \
  --dataset-dir ./dataset \
  --labels-csv ./dataset/labels.csv \
  --output-dir ./ml/artifacts_v2 \
  --enable-paddle-ocr \
  --compare-convnext
```

## Step 3: Batch Production Inference
```bash
python ml/infer.py \
  --artifacts-dir ./ml/artifacts_v2 \
  --inputs ./dataset/claims/CLM001/scan_01.pdf ./dataset/claims/CLM001/IMG_5569.jpg \
  --enable-paddle-ocr
```

## Notes
- By default, `train_cloud.py` refuses to train without a verified `labels.csv`.
- `--experimental-silver-labels` exists strictly for pipeline smoke testing and must never be used to report final evaluation metrics.
