# Agent Guide — JeevanVerse Starr Claims Copilot

## Mission
Build the product described in `spec.md`, following `frontend.md`, `backend.md` and `architecture.md`. The competition's M1–M7 requirements take priority over optional product expansion.

## Before implementation
1. Inspect repository state and existing code. Do not overwrite working code blindly.
2. Read all root specifications and the relevant skill file before changing a subsystem.
3. Inspect the claims pack, policy PDFs, gold set and SOAP WSDL. Never invent dataset structure, policy rules or SOAP operation names.
4. Maintain a `docs/assumptions.md` file. Mark unknowns explicitly.

## Operating rules
- Build end-to-end vertical slices and keep the app runnable.
- Make small, reviewable commits. Do not generate a huge untested code dump.
- Use typed contracts between frontend/backend.
- Write tests alongside business logic.
- Keep all money calculations in Python Decimal.
- Keep final payable calculations deterministic.
- LLM output must be schema-validated and citations verified.
- Never fabricate OCR, policy citations, fraud evidence, SOAP success or evaluation metrics.
- Use synthetic/sample data in screenshots and public demo.
- Keep secrets out of source control.
- Implement loading, empty, error and retry states.
- Every important action must be auditable.
- Do not build unrelated JeevanVerse modules until mandatory claims flow works.

## Required agent loop
1. State the task and acceptance criteria.
2. Inspect relevant files and data.
3. Propose the smallest implementation plan.
4. Implement.
5. Run relevant tests, lint and type checks.
6. Report changed files, commands run, results and known limitations.
7. Update docs/changelog when behaviour or contracts change.

## Definition of completion
A task is not complete because code compiles. It must be tested, integrated, documented and usable through the running application.
