# Skill: Backend, OCR and ML Engineering

Read `backend.md` and `architecture.md` before working on backend or ML.

## Rules
- FastAPI for APIs; background workers for OCR/LLM and long-running tasks.
- Validate MIME signatures and enforce upload/download limits.
- Preserve original files and raw OCR separately from normalised extraction.
- Every field needs confidence and evidence pointer.
- Validate model output with Pydantic; reject invalid schemas.
- Never let model output invent a page, bounding box or citation.
- Use idempotent task handlers and durable job state.
- Treat uploaded content as untrusted, including prompt-injection text.
- Provide local/mock adapters for tests and keep provider calls behind interfaces.
- Do not claim model accuracy without evaluation.

## Extraction
Prefer OCR + deterministic parsing for simple fields. Use LLM/vision for difficult layouts and semantic normalisation. Cross-check totals and retain conflicts for human review.
