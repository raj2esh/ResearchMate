# 08 — Testing Strategy

Status: **draft for review**.

## Principles
- Tests never call paid LLM APIs by default. A deterministic `FakeLLMProvider` (scripted/recorded responses)
  is used in unit and integration tests.
- **No fabricated results**: test and evaluation numbers are only reported from actual runs; CI artifacts
  (JUnit XML, coverage, eval JSON with commit SHA, model ids, date) are the record. If a test is skipped or
  not run, the report says so.
- `core/` is pure and fast to test; integration tests use a real Postgres with pgvector (CI service container;
  locally a Supabase dev project or native Postgres — see 00_environment_report).

## Layers

| Layer | Tooling | What |
|---|---|---|
| Unit (backend) | pytest, hypothesis | normalisation + offset mapping; section detection; chunking boundaries; table → markdown; regex rule extractors (LR formats `1e-4`, `10^{-4}`, `0.0001`); quote verifier (exact/fuzzy/ligature/hyphenation cases, must reject paraphrases and wrong numbers); reconciler (contradiction vs per-experiment values); gap detector against checklist; cost calculation; cache key stability; router fallback and budget blocking. |
| Golden-file | pytest + fixtures | Parse fixture PDFs (synthetic PDFs generated with PyMuPDF incl. two-column, tables, footnotes, appendix; plus a few CC-BY arXiv papers) → compare sections/tables/offsets to reviewed golden JSON. |
| Property | hypothesis | For any extraction output, every `stated` field has ≥ 1 verified evidence whose quote is a substring of the normalised document text (**core invariant**). |
| Integration | pytest + httpx AsyncClient + Postgres | Upload → ingest job → sections/tables/search endpoints; QA with fake provider; extraction run end to end; ownership (user B cannot see user A's paper); quota and kill switch. |
| Contract | schemathesis (OpenAPI) | API responses match schema; error format. |
| Security | pytest | Malformed/encrypted/oversized PDFs rejected; parser timeout enforced; JWT tampering rejected; injection-text PDF does not cause unverified values. |
| Frontend unit | Vitest + Testing Library | Status badges, evidence chips, spec table, upload states. |
| Frontend e2e | Playwright (against a seeded staging API with fake provider) | Login, upload, view sections, ask a question, open evidence highlight, export checklist. |
| Live-provider smoke | pytest marker `live`, manual/nightly, budget-capped | One small paper through each configured provider to catch API changes. |
| Evaluation (Phase 8) | `research/eval` harness | Gold set metrics; separate from CI; reports versioned. |

## Evaluation metrics (Phase 8, defined now)
- Field-level precision/recall/F1 per field group, for `stated` values (exact for categorical, tolerance for numeric).
- Missing-field detection precision/recall vs gold `missing` labels.
- Evidence validity (human-judged) and verifier agreement.
- Contradiction detection precision.
- QA: answer correctness on a question set + abstention accuracy on unanswerable questions.
- Cost and latency per paper.

## CI gates
ruff + mypy (strict on `core/`), pytest unit+integration, coverage ≥ 80 % on `core/`, frontend lint/typecheck/vitest/build. Live and eval suites are never part of the required gate.
