# 01 — Product Requirements Document (PRD)

Status: **draft for review** (Phase 1). Version 0.1, 2026-10-31.

## 1. Problem

ML/CV researchers who reproduce a paper spend hours hunting for the training configuration: which
optimizer, which learning-rate schedule, what augmentation, which split. The details are spread across
the method section, an implementation-details paragraph, table footnotes and the appendix — and often are
simply not stated. Generic "chat with PDF" tools summarise well but (a) do not produce a structured
configuration, (b) fill gaps with plausible defaults ("Adam, lr 1e-4") without saying so, and (c) rarely
point to the exact page/sentence that supports each value.

## 2. Product vision

ResearchMate turns a research paper into a **reproducible experimental specification** in which every value
is either backed by a verifiable quote from the paper or explicitly marked *missing*, *ambiguous* or
*contradictory*. It never invents experimental information.

## 3. Target users

| Persona | Need |
|---|---|
| P1 — Grad student / MTech-PhD researcher (primary) | Reproduce a baseline quickly; know what to ask the authors. |
| P2 — Industry ML engineer | Decide whether a paper is implementable; estimate effort. |
| P3 — Reviewer / reading group | Check reproducibility claims; see what is under-specified. |

## 4. Scope

### In scope for MVP (Phases 3–7)

| ID | Feature | Phase |
|---|---|---|
| F1 | Upload PDF (single paper; ≤ 50 MB; ≤ 100 pages) | 3 |
| F2 | Extract text, section hierarchy, tables, captions, page numbers, bounding boxes | 3 |
| F3 | Question answering over a paper, every claim cited to page + quote | 4 |
| F4 | Methodology explanation (structured summary with citations) | 4 |
| F5 | Architecture / model-component extraction | 5 |
| F6 | Dataset + split + preprocessing + augmentation extraction | 5 |
| F7 | Training config: optimizer (+ params), LR, scheduler, warmup, epochs/iterations, batch size, loss functions (+ weights), init/pretraining, hardware, seeds | 5 |
| F8 | Missing / ambiguous / contradictory field detection | 6 |
| F9 | Evidence reference for every extracted value (page, quote, bbox for highlight) | 3–6 |
| F10 | Reproduction checklist (export Markdown / JSON / YAML) | 6 |
| F11 | Dashboard: paper list, PDF viewer with evidence highlights, spec editor | 7 |

### Out of scope for MVP (later candidates)

- OCR of scanned PDFs (CPU Tesseract is possible later; MVP rejects/flags image-only PDFs).
- Equation understanding beyond extracted text.
- Paper-to-code verification against a GitHub repo (research objective; design hooks only).
- Multi-paper comparison, team workspaces, citation-graph search.
- Running any experiment for the user.

## 5. Core product rules (non-negotiable)

1. **No fabrication.** A field value is shown as *stated* only when a quote that supports it is found
   verbatim (after whitespace/ligature normalisation) in the paper text. Otherwise it is *missing*,
   *ambiguous* or *inferred* — and *inferred* is visually distinct and always carries a reason.
2. **Evidence is first-class.** Every value carries ≥ 1 evidence span (page, quote, char offsets, bbox).
3. **Multiple experiments per paper.** A paper often trains differently per dataset or per ablation;
   the spec is a list of experiment settings, not one flat config.
4. **Defaults are not facts.** "PyTorch default" or "same as [12]" is recorded as such (status
   *referenced_elsewhere*), not resolved silently.
5. **User corrections are kept** as overrides with provenance; the original extraction is never overwritten.

## 6. User stories (MVP)

- US1: As a researcher I upload a PDF and within ~1 minute see its sections and tables with page numbers.
- US2: I ask "what loss is used for the boundary branch?" and get an answer with clickable citations; if
  the paper does not say, the answer says so.
- US3: I open the *Experiment Spec* tab and see optimizer, LR, schedule, epochs, batch size, losses,
  datasets, preprocessing — each with a status chip and a citation.
- US4: I see a *Gaps* list: "Weight decay not stated", "Batch size 16 (p.5) vs 32 (Table 7) —
  contradictory", "Augmentation 'standard' — ambiguous".
- US5: I export a reproduction checklist (Markdown/YAML) with TODOs for every gap.
- US6: I correct a value; my correction is saved and marked as user-provided.
- US7: I can see how many credits/tokens my actions used and my remaining quota.

## 7. Non-functional requirements

| Area | Requirement |
|---|---|
| Compute | All server components run on CPU-only instances; no local LLM hosting. |
| Latency | Ingest a 20-page arXiv paper in ≤ 60 s on 1 vCPU (excluding queue wait). QA answer p50 ≤ 8 s. Full extraction ≤ 3 min. |
| Cost | Per-paper LLM cost bounded by a configurable budget; duplicate PDFs are processed once (hash cache). |
| Provider independence | Switching LLM or embedding provider = config change + adapter, no domain-code change. |
| Reliability | Ingestion/extraction are idempotent, resumable background jobs. |
| Privacy | Papers are private to the uploader. No training on user data by us; provider data-retention settings documented. |
| Observability | Every LLM call logged with model, prompt version, tokens, cost, latency, cache hit. |
| Reproducibility of our own outputs | Every extraction run stores model id, prompt version, schema version, input chunk ids. |

## 8. Success metrics (to measure, not assumed)

- Field-level precision of *stated* values on an annotated gold set (Phase 8).
- Recall of truly-missing fields (does the system flag what a human finds missing?).
- Evidence validity rate (fraction of shown evidence that a human agrees supports the value).
- Time-to-spec vs manual reading (small user study).
- Cost per paper; cache hit rate.

## 9. Research objectives supported (design hooks, no novelty claims)

Evidence-grounded scientific IE, experiment-config extraction, missing-hyperparameter detection,
paper-to-code verification, uncertainty-aware RAG. The system logs inputs/outputs/feedback in a form
usable as evaluation data. **No novelty is claimed** until a literature review is done; starting points
to review include Qasper (QA over NLP papers), SciREX and AxCell (scientific IE / results extraction),
and agentic reproduction benchmarks such as PaperBench and CORE-Bench.

## 10. Open questions for the founder

1. Domain focus for v1: CV only, or general ML? (Affects the field checklist and gold set.)
2. Pricing model: free tier + paid credits, or subscription? (Phase 9, but affects quota design now.)
3. Are you OK with papers being sent to third-party LLM APIs (with zero-retention options where available)?
   This must be disclosed to users.
