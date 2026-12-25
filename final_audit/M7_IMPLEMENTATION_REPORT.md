# M7 Implementation Report — Starr Health Claims Copilot

**Implementation date:** 2026-12-25  
**Branch:** `remediation/pre-submission`  
**Status:** **FIXED + TESTED** (deterministic engine, database migration, API/evaluator contracts, officer workbench UI, and 18 regression tests covering all 19 M7 scenarios).

---

## A. Date-Versioned Policy Rules (`rules-2026.1` vs `rules-2027.1`)

- **Effective date:** `2027-01-01` (`M7_EFFECTIVE_DATE = date(2027, 1, 1)` in `backend/app/services/adjudication/engine.py`).
- **Rule version resolution (`resolve_rule_version`):**
  - Admissions before `2027-01-01` retain `rules-2026.1`.
  - Admissions on or after `2027-01-01` use `rules-2027.1`.
  - `Claim.policy_rule_version` pins the rule version at claim creation/processing so queued or historical claims are never silently reinterpreted under new policy-year rules.

## B. Day-Care Claim Type (`inpatient` | `daycare`)

- **Classification (`determine_claim_type`):**
  - Applies **only** under `rules-2027.1` (`admission_date >= 2027-01-01`). Historical claims before `2027-01-01` remain `inpatient`.
  - Classified as `daycare` when the discharge summary contains `"day care"` or `"day-care"` (case-insensitive) OR when `admission_date == discharge_date`.
- **Adjudication rules for `daycare` under `rules-2027.1`:**
  - Exempts normal room-rent capping (clause `4.1`) and proportional room-rent deductions (clause `4.2`).
  - Preserves clause `5.1` non-payables, waiting periods (`3.1`, `3.2`), cataract sub-limits (`4.3`), co-pay (`6.1`, `6.2`), and sum-insured caps.
  - Claim type is surfaced in the officer workbench and included in the final decision reason (`Claim type: daycare; ...`).

## C. Non-Network Hospital Co-Pay (`+15%`, capped at `30%`)

- **Official `network` boolean (`Claim.is_network_hospital`):**
  - `True` = network hospital (`0%` additional co-pay).
  - `False` = non-network hospital (`+15%` additional co-pay under `rules-2027.1`, applied after all other deductions and sub-limits, added to age/plan co-pay, and capped at `30%` total).
  - `None` = unknown. Under `rules-2027.1`, unknown network status never defaults to in-network; it routes to `query` (`MISSING_NETWORK_STATUS`) for officer resolution.
- **Structured breakdown (`AdjudicationRun.copay_breakdown_json`):** Records `rule_version`, `claim_type`, `is_network_hospital`, `base_copay_pct`, `non_network_copay_pct`, `combined_copay_pct`, `final_copay_pct`, and `capped_at_30_pct`.

## D. Evaluation Endpoint (`POST /api/eval/claims` & `GET /api/eval/claims/{claim_id}/status`)

- Accepts both `network=true` and `network=false` as hospital network statuses while continuing to download all supplied remote files via `download_remote_file` (SSRF/DNS-rebinding/size/MIME protections unchanged).
- Persists `is_network_hospital = body.network` on the isolated evaluator `Claim`.
- Includes `"claim_type": "inpatient" | "daycare"` in the `ready` result payload alongside `decision`, `payable_amount`, `fields`, and `fraud_flags`.

## E. Officer Workbench & Schema

- **Migration:** Added Alembic revision `0003_m7_daycare_network_rules` (`claims.is_network_hospital`, `claims.policy_rule_version`, `claims.network_updated_by`, `claims.network_updated_at`, `claims.network_update_reason`, `adjudication_runs.copay_breakdown_json`).
- **API:** Added `PATCH /api/claims/{claim_id}/network` (for `officer`, `senior_reviewer`, `ops_manager`) to set hospital network status with actor identity, timestamp, reason, `hospital_network_updated` audit event, and immediate deterministic re-adjudication.
- **UI (`frontend/src/app/claims/[claimId]/page.tsx`):** Displays claim type, admission date, policy rule version, hospital network status, full co-pay breakdown (age/plan, non-network, combined, final applied after 30% cap), and the officer network-status resolution form.

## Unresolved / External Items

- Local Python environment does not have `ruff` installed (`No module named ruff`).
- Live Docker Compose / PostgreSQL / Redis / Render deployment smoke test and live Starr SOAP sandbox calls were not executed in this local environment.
