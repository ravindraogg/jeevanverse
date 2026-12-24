# Skill: Adjudication, Fraud and Evaluation

Read `spec.md` section 11 and `backend.md` sections 7–8 and 13.

## Adjudication rules
- Implement pure deterministic functions.
- Use Decimal and a central rounding policy.
- Every deduction must have a reason code, rule ID, policy citation and calculation trace.
- Rule order must be policy-configurable and tested.
- Never infer missing coverage or waiting-period terms.
- Never use an LLM to add, subtract, cap or choose the final payable amount.

## Fraud
- Implement exact hash duplicate detection first, then similarity candidate generation.
- Use explainable thresholds.
- Compare dates, totals and identity fields with tolerance/normalisation.
- Signals require evidence and human review; never label someone fraudulent automatically.

## Evaluation
- Use the supplied gold set as ground truth.
- Report field-level precision/recall/F1, decision accuracy, payable MAE and percentage error.
- Report latency by stage, failure/retry rates and cost per claim.
- Record model, prompt, policy and rule versions.
- Keep train/dev/test or calibration splits clear; do not tune on hidden evaluation data.
- Never fabricate metrics or manually edit result files.
