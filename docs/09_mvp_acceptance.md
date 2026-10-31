# 09 — MVP Acceptance Criteria

Status: **draft for review**. "MVP" = Phases 3–7 done and deployed on CPU hosting. Numeric targets marked
*(target)* are goals to be confirmed by measurement; they are not results.

## Functional
1. A logged-in user uploads a text-based PDF (≤ 50 MB, ≤ 100 pages); invalid/encrypted/image-only files get a
   clear error or `needs_ocr` flag.
2. After ingestion the user sees the section tree, tables (with captions) and can open any page; every item
   shows its page number.
3. QA: answers include page-linked citations; clicking a citation highlights the quote in the PDF viewer.
   For questions the paper does not answer, the system says so instead of answering.
4. Extraction produces an `ExperimentSpec` covering architecture/components, datasets + splits,
   preprocessing/augmentation, optimizer (+ params), LR, scheduler/warmup, epochs/iterations, batch size,
   losses (+ weights), evaluation metrics — grouped per experiment where the paper differs by dataset/ablation.
5. Every field shows a status; `missing`, `ambiguous`, `contradictory`, `referenced_elsewhere` appear in a
   Gaps list with severity and a suggested question to the authors.
6. Users can override a field; original value and evidence stay visible.
7. Checklist export in Markdown, JSON and YAML.
8. Users see their usage/credits; actions are blocked with a clear message when quota or global budget is exhausted.
9. Changing the LLM provider (e.g. hosted API ↔ OpenAI-compatible endpoint) requires only env/config changes.

## Integrity (hard requirements, enforced by tests)
10. **0 `stated` fields without a verified evidence quote** (property test + runtime assertion).
11. No API keys in the repository (secret scan passes); all config documented in `docs/configuration.md`.
12. A user cannot access another user's papers, specs, QA or files (integration tests).

## Quality *(targets, measured in Phase 8 on a gold set of ≥ 20 annotated CV/ML papers)*
13. Precision of `stated` values ≥ 0.90; recall of gold-stated fields ≥ 0.75.
14. Recall of gold-`missing` fields ≥ 0.80 (the system flags what humans find missing).
15. QA abstention: ≥ 0.80 correct "not stated" on unanswerable questions.

## Performance and cost *(targets)*
16. Ingestion of a 20-page paper ≤ 60 s on 1 vCPU; QA p50 ≤ 8 s; full extraction ≤ 3 min.
17. Per-paper extraction cost stays under the configured per-paper budget; re-running on an already-processed
    PDF costs ~0 (cache).

## Operations
18. Deployed API, worker and frontend on CPU-only hosting; health/readiness checks green.
19. CI green (lint, types, unit, integration, frontend build); README lets a new developer run the stack locally.
20. No dependency on the remote GPU server for any user-facing feature.
