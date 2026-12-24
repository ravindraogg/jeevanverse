# Skill: Health Insurance Claims Domain

Read `spec.md` sections 7, 11, 12 and 19 before working on claim lifecycle or policy logic.

## Rules
- Treat policy wording and effective dates as authoritative. Never assume a universal insurance rule.
- Separate billed amount, eligible amount, non-payable amount, sub-limit deduction, room-rent adjustment, co-pay and payable amount.
- Use Decimal for currency.
- Store policy version and source citations for every rule application.
- If policy or evidence is ambiguous, return query/review rather than guessing.
- Fraud signals are indicators for investigation, not conclusions.
- Keep patient identifiers masked in general dashboards and logs.
- Ensure every extracted field links to a document and page.

## Deliverables
- Domain model and state transitions.
- Rule catalogue with IDs, scope, precedence and tests.
- Decision explanation and line-item trace.
- Edge-case tests for missing dates, conflicting patient identity, zero/negative values, caps and rounding.
