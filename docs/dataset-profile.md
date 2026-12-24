# Dataset Profile

## Overview
- **Source:** Starr Health claims pack (`1797832538736-starr_claims_v1.zip`).
- **Total claims:** 60 (`CLM001` through `CLM060`) indexed in `dataset/claims_index.json`.
- **Total files:** 286 files across 60 claims:
  - `144` `.pdf` files (all scanned image PDFs; `0` pages with embedded text).
  - `142` `.jpg` files (phone-style photos of ID cards, prescriptions, bills, etc.).
- **Exact SHA-256 duplicates:** `0` exact binary duplicates across the 286 files, indicating that duplicate-bill fraud cases are near-duplicates (re-scanned/re-photographed/cropped or matching bill number, provider, date, and amount).

## Document Types Observed
1. **Final Bill / Invoice** (e.g., `CLM001/scan_01.pdf`): Hospital header, GSTIN, Bill No, Bill Date, Patient, Age/Sex, Policy No, Admitted, Discharged, Room rate & days, itemized Particulars & Amount (Rs), TOTAL, Authorised signatory.
2. **Discharge Summary** (e.g., `CLM001/scan_03.pdf`): Hospital header, Name, Age, Sex, IP No, Date of admission, Date of discharge, Diagnosis (with ICD code), Procedure, Treating doctor, Course in hospital.
3. **Lab Report** (e.g., `CLM001/scan_05.pdf`): Lab name, Patient, Collected date, test results.
4. **Member ID Card** (e.g., `CLM001/IMG_5569.jpg`): Starr Health Insurance header, Member, Policy No, Plan, DOB, Sum insured.
5. **Prescription** (e.g., `CLM001/IMG_4265.jpg`): Doctor name/clinic, Patient Name, Date, handwritten-style `Rx` medication lines.

## Policy Wordings (`dataset/policies/`)
1. **Starr Family Floater** (`family_policy_wording.pdf`, UIN `STHHLIP26001V06`):
   - Room rent limit (4.1): INR 6,000/day normal, INR 12,000/day ICU.
   - Proportionate deduction (4.2): nursing, doctor visit, surgeon, anaesthetist, OT charges; pharmacy/implants/consumables/diagnostics excluded from reduction.
   - Cataract sub-limit (4.3): INR 35,000 per eye, inclusive of all charges, after other deductions.
   - Non-payable items (5.1): admission kit, toiletries, attendant charges, documentation charges, gloves, diet charges for attendant, telephone charges, cosmetic charges.
   - Co-payment (6.1): None.
2. **Starr Senior Care** (`senior_policy_wording.pdf`, UIN `STHHLIP26001V06`):
   - Room rent limit (4.1): INR 5,000/day normal, INR 10,000/day ICU.
   - Proportionate deduction (4.2): same as above.
   - Cataract sub-limit (4.3): INR 30,000 per eye, inclusive of all charges, after other deductions.
   - Non-payable items (5.1): same as above.
   - Co-payment (6.1): 20% on every admissible claim, after all other deductions and sub-limits.
3. **Starr Smart Health** (`smart_policy_wording.pdf`, UIN `STHHLIP26001V05`):
   - Room rent limit (4.1): 1% of sum insured/day normal, 2% of sum insured/day ICU.
   - Proportionate deduction (4.2): same as above.
   - Cataract sub-limit (4.3): INR 40,000 per eye, inclusive of all charges, after other deductions.
   - Non-payable items (5.1): same as above.
   - Co-payment (6.1): 10% when insured person is aged 61 or above at admission, after all other deductions and sub-limits.

Common across all 3 policies:
- Initial waiting period (3.1): 30 days from first policy start date (except accidents).
- Specific waiting period (3.2): 24 months for cataract, inguinal hernia, knee replacement, hysterectomy, kidney stones.
- Exclusions (5.2): cosmetic treatment, self-inflicted injury, treatment outside India.
- Fraud/misrepresentation (7.4): duplicate, altered, or inconsistent documents.

## Gold Set (`dataset/gold_set_20.json`)
- Contains 20 claims (`CLM001`–`CLM020`) with `decision`, `payable_amount`, `reason`, `policy_clauses`, `patient_name`, `admission_date`, `discharge_date`, `diagnosis`, `total_billed`.
- Notable convention observed in `CLM001`, `CLM004`, `CLM006`, `CLM007`, `CLM011`, `CLM017`: when only non-payable items (clause 5.1) are excluded and no limits/co-pay/fraud apply, `decision` is `"approve"` even though `payable_amount < total_billed`. When limits (4.1/4.2/4.3) or co-pay (6.1) reduce the admissible amount, `decision` is `"partial"`. When fraud/inconsistency signals trigger (e.g., `CLM008` total mismatch, `CLM016` discharge before admission), `decision` is `"query"`.
