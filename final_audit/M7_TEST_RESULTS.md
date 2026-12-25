# M7 Test Results — Starr Health Claims Copilot

**Execution date:** 2026-12-25  
**Branch:** `remediation/pre-submission`

---

## 1. Full Backend Suite (`pytest`)

- **Command:** `cd backend; pytest -q --tb=short`
- **Result:** **96 passed in 136.48s (0:02:16)** — exit code `0`, 0 failed, 0 skipped.
- **M7 Regression Suite (`backend/tests/test_m7_rules.py` — 18 tests covering all 19 mandatory M7 scenarios):**
  1. `test_01_inpatient_admitted_2026_12_31_uses_2026_rules` — `rules-2026.1`, room-rent cap applied, no 15% non-network co-pay (`INR 15,000.00`).
  2. `test_02_inpatient_admitted_2027_01_01_uses_2027_rules` — `rules-2027.1`, Family non-network 15% co-pay (`INR 8,500.00`).
  3. `test_03_daycare_cataract_claim` — `daycare` classification, room-rent exempted (`INR 30,000.00`).
  4. `test_04_daycare_dialysis_claim` — `"day-care"` in discharge summary -> `daycare`, room-rent exempted (`INR 14,000.00`).
  5. `test_05_same_day_admission_and_discharge_classified_daycare` — `admission_date == discharge_date` -> `daycare` (`INR 5,000.00`).
  6. `test_06_daycare_room_rent_exemption` — zero proportional room-rent deduction (`INR 22,000.00`).
  7. `test_07_daycare_non_payables_still_applied` — clause `5.1` non-payables deducted (`INR 10,000.00`).
  8. `test_08_daycare_waiting_period_rejection` — clause `3.1` 30-day waiting period rejects (`INR 0.00`).
  9. `test_09_daycare_cataract_sub_limit` — clause `4.3` cataract sub-limit applied (`INR 35,000.00`).
  10. `test_10_family_network_hospital_zero_copay` — `0%` co-pay (`INR 10,000.00`).
  11. `test_11_family_non_network_hospital_15_pct_copay` — `15%` co-pay (`INR 8,500.00`).
  12. `test_12_senior_non_network_capped_at_30_pct` — `20% + 15%` capped at `30%` (`INR 7,000.00`).
  13. `test_13_smart_61_plus_non_network_25_pct` — `10% + 15% = 25%` (`INR 7,500.00`).
  14. `test_14_smart_below_61_non_network_15_pct` — `0% + 15% = 15%` (`INR 8,500.00`).
  15. `test_15_missing_network_status_queries_and_officer_resolution` — `None` routes to `query` (`MISSING_NETWORK_STATUS`); `PATCH /api/claims/{id}/network` records actor/timestamp/reason and re-adjudicates (`INR 8,500.00`).
  16. `test_16_historical_claim_rules_unaffected_by_m7` — `2026-12-31` same-day non-network claim remains `inpatient` on `rules-2026.1` (`INR 6,000.00`).
  17. `test_17_queued_claim_preserves_pinned_policy_version` — pre-queued claim with `pinned_rule_version="rules-2026.1"` retains `rules-2026.1` (`INR 10,000.00`).
  18. `test_18_and_19_eval_returns_claim_type_and_accepts_network_false_with_downloads` — `POST /api/eval/claims` with `network=false` downloads supplied PDF, processes claim, and returns `claim_type="daycare"` and `payable_amount=17000.0` (`partial`).
- **Line-item reconciliation:** Verified (`sum(line.payable_amount) == payable_amount`) across every adjudication test.
- **Migration tests (`test_migrations.py`):** Verified fresh and legacy SQLite databases migrate cleanly to head revision `0003_m7_daycare_network_rules`.

---

## 2. Frontend Lint, Typecheck & Production Build

- **ESLint (`npm run lint`):** **PASSED** (`✔ No ESLint warnings or errors`, exit code `0`).
- **TypeScript (`npx tsc --noEmit`):** **PASSED** (exit code `0`).
- **Production Build (`npm run build`):** **PASSED** (exit code `0`, Next.js `15.5.31`, 14 routes compiled).
