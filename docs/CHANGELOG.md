# Changelog

## 2026-12-25 — M7 Official Change Request (`rules-2027.1`)
- **Date-versioned policy rules (`2027-01-01`):** Claims admitted before `2027-01-01` retain `rules-2026.1`; claims admitted on or after `2027-01-01` use `rules-2027.1`. Queued/historical claims preserve their pinned `policy_rule_version`.
- **Day-care claim type (`daycare` | `inpatient`):** For admissions on or after `2027-01-01`, claims with `"day care"` / `"day-care"` in the discharge summary or `admission_date == discharge_date` are classified as `daycare`, exempting room-rent capping and proportional room-rent deductions while preserving clause `5.1` non-payables, waiting periods, cataract sub-limits, and co-pay.
- **Non-network hospital co-pay (`+15%`, capped at `30%`):** For admissions on or after `2027-01-01`, `is_network_hospital=false` adds a 15% co-pay after all other deductions/sub-limits, added to age/plan co-pay and capped at 30%. Unknown network status routes to `query` (`MISSING_NETWORK_STATUS`) until resolved by an officer via `PATCH /api/claims/{claim_id}/network`.
- **Evaluation endpoint:** `POST /api/eval/claims` accepts both `network=true` and `network=false` as hospital network statuses while always downloading supplied files; ready status payload includes `"claim_type": "inpatient" | "daycare"`.
- **Schema migration:** Added Alembic revision `0003_m7_daycare_network_rules`.

## Unreleased
- Initial product blueprint for JeevanVerse — Starr Claims Copilot.
- Pre-submission security, adjudication safety, durable queue, evidence provenance, SOAP reliability, fraud/audit, and frontend remediation (`remediation/pre-submission`).
