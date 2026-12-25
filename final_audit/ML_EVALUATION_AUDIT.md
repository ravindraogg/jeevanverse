# ML & Evaluation Audit — Document Intelligence and Claim Evaluation

Audit date: 2026-12-24 · Baseline `498e9d7` · Read-only inspection; `validate_dataset.py` was executed against `dataset/` with the generated manifest restored to its committed state. No training or inference run was executed (heavy ML dependencies/untracked checkpoint; not required for destructive verification).

**Verdict:** **Evaluation trustworthiness: LOW / NOT SUITABLE AS GENERALISATION EVIDENCE.** Dataset structure validation passes, and the page-classifier pipeline has real code/artifacts locally, but the reported 100% validation accuracy is a reused-validation-split result with no independent test set and is contradicted by the model card. Good-to-have G1 (claim-level field/amount/decision/cost/latency evaluation) is **MISSING**. Production deployment would not load the V2 checkpoint or policy data as packaged.

---

## 1. Dataset validation (executed)

Command (from repo root):

```powershell
python ml/validate_dataset.py --dataset-dir ./dataset --labels-csv ./dataset/labels.csv
```

Observed output (summarised):

| Field | Value |
|---|---|
| total_pages | 286 |
| total_claims | 60 |
| label_mode | verified_csv |
| class_distribution | bill 72, discharge 60, prescription 60, id 60, other 34 |
| source_distribution | pdf 144, jpg 142 |
| missing_classes | [] |
| unlabeled_page_count | 0 |
| missing_files | [] |
| duplicate_hashes_across_claims | {} |
| issues | [] |
| is_valid_for_production | true (script's structural flag only) |

Files present: `dataset/claims/`, `dataset/policies/` (3 PDFs), `dataset/claims_index.json`, `dataset/gold_set_20.json` (20 claims), `dataset/labels.csv` (287 lines = header + 286 pages), `dataset/README.md`.

**What this proves:** file/label structural completeness and no exact duplicate hashes across claims under the script's check. **What it does not prove:** label correctness/provenance, no near-duplicate/template leakage, realistic class balance/out-of-distribution robustness, or model generalisation. `labels.csv` rows appear structured (`claim_id,filename,page_index,label`) but "verified_csv" provenance cannot be independently confirmed from the repo; the dataset is only 60 claims (0.15% of stated 40k monthly claim volume) and appears template/synthetic. No audit trail of annotator/verifier or label-quality sampling is present.

---

## 2. Page-classifier evaluation report

`ml/artifacts_v2/evaluation_report.json` (`model_version doccls-v2.0.0`) reports:

| Metric | Value |
|---|---|
| Selected model | `single:visual_efficientnet_b0` |
| n_samples | 61 |
| accuracy / macro_f1 / weighted_f1 / roc_auc_ovr_macro | 1.0 / 1.0 / 1.0 / 1.0 |
| ECE / Brier | 0.12936 / 0.04302 |
| Confusion matrix | all 61 correct across 5 classes (support 18/12/12/12/7), zero off-diagonal |
| Branch comparisons | visual_efficientnet_b0 61/1.0; visual_convnext_tiny 61/1.0; layout_logreg 61/0.80328 |
| Fusion | `fusion_config.json`: `selected_mode single:visual_efficientnet_b0`, convnext/layout weights 0.0, temperature 0.5 for visual, `fusion_improved_over_best_single=false` |

### Why these numbers cannot be trusted as generalisation evidence

1. **No test split:** `ml/config.yaml:19-20` sets `val_ratio: 0.2`, `test_ratio: 0.0`; `train_cloud.py:122-130` splits into train/val/test but test is empty. All reported numbers are on 61 validation pages from 60 claims (group split) out of 286 total.
2. **Validation reused for all tuning decisions:** early stopping on validation macro-F1 (`train_cloud.py` docstring/config `early_stopping_patience`), branch/checkpoint selection, temperature calibration, fusion weight optimization, and final `selected_model` metrics are all computed on the same 61 validation predictions (`train_cloud.py:142-170,252-273`; `fusion.py`). This yields optimistic, leaky estimates.
3. **Implausible perfection vs calibration:** 100% accuracy/F1 while ECE is 0.129 (visual branch) and no independent holdout suggests memorisation of a small/template dataset; two visual backbones both hit 100% with all-zero confusion off-diagonals. No confidence intervals, per-class error analysis, robustness tests (rotations, blur, scans, handwriting, regional scripts), or OOD tests.
4. **Documentation contradiction:** `ml/MODEL_CARD.md:21-23` says "Measured V2 production metrics: *Not yet populated.* Populate only from reproducible runs using manually verified labels.csv (`ml/artifacts_v2/evaluation_report.json`). Never report training accuracy or silver-label accuracy as production performance." The committed report gives 100% on validation, aligning with the warning; model card and report are inconsistent. The model card also claims low-confidence routing (`confidence < 0.65` or top1-top2 margin < 0.15 flags human review), but no such margin/needs-review flag appears in `v2_classifier.py` or `processor.py` (processor only compares text fallback if `cls_conf < 0.70`; no margin/flag persisted).
5. **Label provenance:** "verified_csv" mode is reported by the validator, but no human-verification record, label audit sample, or agreement rate is available. `labels.csv` is tracked; `README.md`/dataset docs should be checked against actual provenance. `MODEL_CARD` target "99% accuracy on independently audited, group-held-out data" is not met by a 100% validation score.
6. **Class/task trade-off:** `other` support is only 7 val pages (34 total); rare class uncertainty is high despite 1.0 metrics.

---

## 3. Production inference and packaging

- **Wrapper:** `backend/app/services/classification/v2_classifier.py` lazily loads `ml/artifacts_v2/visual_efficientnet_b0_best.pt`, temperature/fusion config, EfficientNet-B0; returns `None` if checkpoint missing so processor falls back to keyword text classification (`pipeline.py:29-41`, `processor.py:88-89`). The wrapper does not use fusion despite `fusion_config.json` listing branches/weights.
- **Packaging blockers:**
  - `.gitignore:21` ignores `*.pt`; only `layout_logreg.joblib` and JSONs are tracked. The local checkpoint exists untracked, so a fresh clone/container lacks it.
  - `backend/Dockerfile` copies only `app`/`scripts` — no `ml/artifacts_v2` or `dataset`.
  - `backend/pyproject.toml` has no `torch`, `torchvision`, `joblib`, `scikit-learn`, `scipy`, `numpy`, `pandas`, or PaddleOCR dependencies, so even if the checkpoint were copied, `import torch/torchvision` fails and falls back to keywords.
  - `ml/requirements.txt` exists separately for training/eval; no reproducible model-serving image.
- **OCR path:** `run_ocr_on_page` defaults to Gemini via HTTP when `gemini_api_key` is set (present locally), otherwise OpenAI if configured, else PaddleOCR only when `ocr_backend=="paddle"`, else empty text `"none"`. This external dependency is both a residency/privacy issue (P1-06) and a reliability/generalisation issue: no local default OCR is guaranteed, and no OCR accuracy evaluation exists. The V2 `ocr_classifier.py`/layout branches use PaddleOCR offline, different from production Gemini OCR.
- **Inference tests:** none. `get_model_status` reads evaluation report selected model without proving checkpoint load; no unit test for `classify_page_image_v2` fallback/loading/confidence threshold.

---

## 4. Claim-level evaluation (G1) and gold set

`dataset/gold_set_20.json` contains 20 gold claims with `claim_id`, `decision`, `payable_amount`, `reason`, `policy_clauses`, `patient_name`, `admission_date`, `discharge_date`, `diagnosis`, `total_billed` (keys inspected; patient values not reproduced). The seed script loads these values and writes them directly into `backend/starr_claims.db` for 5 claims (`CLM001`, `CLM003`, `CLM008`, `CLM009`, `CLM012`), together with hand-authored line results/fraud signals/synthetic OCR text.

Read-only DB inspection confirmed all five seeded claims match gold decisions/payables exactly because they were copied by the seed script, not produced by the running pipeline. This **must not** be presented as pipeline gold-set performance.

Missing G1 components:
- No evaluation runner comparing pipeline outputs against `gold_set_20.json` (or the full 60 claims) for decision accuracy, payable MAE/percentage error, field extraction precision/recall/F1.
- No per-stage latency measurement (`ProcessingJob` stores stage names, no timestamps/durations per stage) or token/API cost tracking.
- No reproducible test split/evaluation report at claim level; no model/policy version recorded in evaluation runs; no `/api/evaluations/run` implementation despite docs mention.
- No evaluation of OCR/extraction/fraud false positives/false negatives on the dataset (only 2 fraud unit tests).
- The test suite has no ML tests (`pytest` 14 tests are backend rules/fraud/RBAC/SOAP/eval contract).

**G1 status:** all five sub-requirements (field F1, amount MAE/error, decision accuracy, cost/claim, stage latency) are **MISSING**.

---

## 5. Required corrections (priority)

1. **Independent evaluation:** claim-grouped split with an untouched test set (or nested CV); never use test for early stopping/calibration/model selection. Report test metrics with support/confidence intervals/ECE/Brier and calibration plots.
2. **Audit labels:** document label source/verifiers/inter-annotator agreement; sample audit; test near-duplicate/template leakage (perceptual hashes/text similarity), not just exact SHA.
3. **Claim-level evaluator:** build a reproducible runner over gold set/full dataset producing decision accuracy/confusion, payable MAE/percentage error, field-level precision/recall/F1, fraud precision/recall/FPR, stage latency, token/API cost, model/policy versions; integrate into CI and docs. Never seed gold decisions into demo DB as if pipeline output; if demo data is needed, label it clearly and keep separate from evaluation.
4. **Production packaging:** version/publish checkpoint and config (checksums/object store), include runtime inference dependencies or host model service, include OCR dependencies/local default, add load/inference tests, align fallback confidence routing.
5. **Model card/docs:** reconcile `MODEL_CARD.md` and `evaluation_report.json`, state limitations honestly, remove any unsubstantiated "production" metrics, document target vs measured.
6. **Residency:** replace/deprecate external Gemini OCR/clause calls by default or obtain approval and publish retention/region evidence; record provider/model version in audit.

## 6. Trust verdict summary

| Question | Answer |
|---|---|
| Dataset structurally valid? | Yes — 286 pages, 60 claims, all classes, no missing/unlabeled files, 0 exact duplicate hashes (validator executed) |
| Are 100% metrics credible generalisation evidence? | **No** — 61 val pages from 60 claims, `test_ratio=0`, same val used for selection/calibration/metrics; model card says metrics not populated |
| Is there a reproducible claim-level gold evaluation? | **No** — G1 missing; seeded DB values are copied gold labels |
| Does the model run in the packaged backend? | **No** — checkpoint untracked, artifacts/dataset not in Docker, torch/torchvision absent; falls back to keyword classification |
| Was any live OCR/LLM inference tested in audit? | No — external calls avoided; code path/static analysis only |
