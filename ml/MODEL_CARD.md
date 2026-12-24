# Model Card — Starr Claims Document Classifier V2 (`doccls-v2.0.0`)

## Model Details
- **Task:** Five-class health-insurance claim document page classification.
- **Classes:** `bill`, `discharge`, `prescription`, `id`, `other`.
- **Architecture:** Multi-branch ensemble with calibrated probability fusion:
  - **Visual branch:** Pretrained `efficientnet_b0` (primary) and optional `convnext_tiny` comparison, using aspect-ratio-preserving letterbox resize and document-safe augmentations (no horizontal/vertical flips).
  - **OCR text branch:** PaddleOCR (cached) + combined word `(1,2)` and character `(3,5)` TF-IDF features with calibrated `LinearSVC` and `LogisticRegression` baselines.
  - **Layout branch:** Aspect ratio, header/body/footer ink density, morphological table line density, OCR block position statistics, and date/currency/ID regex counts with standardized `LogisticRegression`.
  - **Fusion & selection:** Temperature-scaled soft voting optimized on validation `macro_f1`. Fusion is retained **only** if it outperforms the best single branch.

## Intended Use & Routing
- Routes incoming scanned PDF pages and phone photos into downstream extraction parsers (`bill` → line items, `discharge` → diagnosis/dates, `id` → member verification, `prescription` → clinical context).
- Pages with `confidence < 0.65` or `top1 - top2 margin < 0.15` are flagged `needs_human_review=true`.

## Dataset & Ground-Truth Policy
- Production training requires manually verified page-level labels (`labels.csv`: `claim_id,filename,page_index,label`).
- All pages belonging to a given `claim_id` are placed in the same split (group split with greedy class balancing) to prevent data leakage.
- Heuristic silver labels are **disabled by default** and require `--experimental-silver-labels`.

## Evaluation Status
- **Target optimization goal:** 99% accuracy on independently audited, group-held-out data.
- **Measured V2 production metrics:** *Not yet populated.* Populate only from reproducible runs using manually verified `labels.csv` (`ml/artifacts_v2/evaluation_report.json`). Never report training accuracy or silver-label accuracy as production performance.

## Known Limitations
- Performance depends heavily on scan quality, handwritten prescriptions (especially Hindi/regional scripts), and verified label coverage for rare classes.
- Always retain human review for low-confidence or borderline predictions.
