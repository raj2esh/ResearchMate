# 10 — Founder Decisions (Phase 1 sign-off) and Requirement Addenda

Recorded: 2026-10-31. These decisions are **binding** and take precedence over any conflicting text in
documents 00–09 (which are preserved unchanged as the Phase 1 record).

## 1. Decisions

| # | Decision | Status |
|---|---|---|
| FD1 | All Phase 1 architectural decisions approved: evidence-backed extraction with deterministic quote verification, multiple experiment configurations per paper, hybrid (rules + LLM) extraction, PostgreSQL job queue, cost controls, isolated PDF processing. | APPROVED |
| FD2 | Development DB = free hosted Supabase project. RLS enforced; service-role/secret key backend-only; data export + recovery procedures documented; a local test configuration must not need any hosted/production DB. | APPROVED |
| FD3 | v1 domain = Computer Vision / Deep Learning only: object detection, image segmentation, camouflaged object detection (COD), weakly supervised learning, self-supervised learning, Vision Transformers, video understanding. Architecture stays extensible to general ML. | APPROVED |
| FD4 | External LLM processing only with clear disclosure + explicit user consent; provider retention/privacy/processing policies documented; a switch to disable external LLM processing; never send confidential/unpublished/restricted documents without authorization. | APPROVED with conditions |
| FD5 | Remote GPU integration optional. No commercial workloads on shared IIT Mandi GPUs without explicit institutional + administrator permission. Production never depends on institutional infrastructure. | APPROVED with conditions |

## 2. Requirement addenda

### A. Mandatory content of every extracted experiment parameter

Each parameter record **must** carry:

| Element | Field | Rule |
|---|---|---|
| Exact supporting quotation | `evidence[].quote` | Verbatim (after normalisation) substring of the paper text; verified by code. Required for `stated`, `ambiguous`, `contradictory`, `in_supplementary`, `in_code`, `referenced_elsewhere`. |
| PDF page number | `evidence[].page` | 1-based physical page of the PDF (the printed page label is stored separately if it differs). |
| Experiment / dataset context | `experiment_key`, `context.dataset`, `context.setting` | e.g. `experiment_key="cod10k_main"`, `dataset="COD10K"`, `setting="main"`/`"ablation: w/o boundary loss"`. `"global"` when the paper states it applies to all experiments. |
| Extraction status | `status` | One of the statuses in §B. |
| Confidence (where meaningful) | `confidence` | Only for `stated`/`inferred`/`ambiguous`; null otherwise. Until calibrated (Phase 8) it is shown as a coarse band (high/medium/low) with its source (verifier match score, rule+LLM agreement), never as a calibrated probability. |

A `missing` parameter has no quote by definition; it instead records **where the system looked**
(`searched: [sections, tables, appendix]`) so "missing" is auditable.

### B. Missing vs. located elsewhere

Status set (extends architecture §4):

| Status | Meaning | Evidence |
|---|---|---|
| `stated` | Value given in this PDF | verified quote |
| `inferred` | Derived with a stated reason (e.g. iterations × batch / dataset size → epochs) | quotes of all inputs + reason |
| `ambiguous` | Vague wording ("standard augmentation") | quote |
| `contradictory` | Conflicting verified values in the same context | all quotes |
| `in_supplementary` | Paper says the detail is in supplementary material/appendix **not contained in this PDF** | quote of the pointer ("see supplementary") |
| `in_code` | Paper points to released source code / config for the detail | quote + extracted URL |
| `referenced_elsewhere` | "Following [12]" / "same as prior work" | quote + reference entry |
| `missing` | Not found anywhere in the PDF | none; `searched` list |
| `user_provided` | User override | user + timestamp |

If the PDF already contains the appendix, values there are `stated` (with `source=appendix`). Users can upload
supplementary PDFs and attach them to the paper (v1 scope: attach + re-run; cross-document evidence uses the
same evidence model with `document_id`). Verification against source code is a later phase (research objective).

### C. Document deletion and data cleanup

1. Users can delete a single paper, all their papers, or their account.
2. Deletion is immediate for user-visible access (soft delete), and a purge job completes within **24 h (target)**:
   original PDF in storage, `papers` row, extraction runs/fields/evidence/overrides/issues, QA threads/messages,
   exports, per-user cache entries, consent records retained only as legally required.
3. Shared `documents`/`chunks`/document-level LLM cache derived from the same file are deleted when **no**
   paper references the document anymore (reference counting in the purge job).
4. `llm_calls` ledger rows are kept for billing but **anonymised** (`paper_id` nulled, no content stored in the ledger).
5. Supabase backups may retain data until they age out; the privacy policy states the retention window.
6. Third-party LLM providers' retention follows their policy (documented per provider, §D); we cannot delete
   provider-side copies, which is why consent (FD4) is required first.
7. Tests: integration test asserts no row/file referencing a deleted paper remains after the purge job.

### D. Provider abstraction, consent switch and global spending limit

- Provider abstraction as in architecture §5 (adapters: anthropic, openai, gemini, openai_compatible, fake).
- **External processing switch** at three levels, most restrictive wins:
  `EXTERNAL_LLM_ENABLED` (global env, default `false` in dev/test), user setting (requires recorded consent),
  per-paper flag. Upload asks for a **document classification**: `published/preprint` vs
  `confidential/unpublished/restricted`; the latter never goes to external providers (only CPU features:
  parsing, search, rule-based extraction, gap checklist).
- New table `user_consents (user_id, consent_type, policy_version, granted_at, revoked_at)`; revoking consent
  disables external processing immediately.
- `docs/provider_policies.md` (Phase 2) documents for each provider: data retention, training use, region,
  zero-retention options, link + date checked. Must be re-checked before launch; not filled from memory.
- **Global spending limit**: `GLOBAL_DAILY_SPEND_LIMIT_USD` and `GLOBAL_MONTHLY_SPEND_LIMIT_USD`. Enforced
  atomically in Postgres with a reserve → settle pattern (reserve estimated max cost before the call in a
  `spend_counters` row with `SELECT … FOR UPDATE`; settle with actual cost after). When a limit would be
  exceeded, the call is refused (`budget_exceeded`); the admin kill switch overrides everything. Per-user
  quotas remain in addition.

### E. Reproducible CV paper evaluation benchmark ("RM-CV-Bench", working name)

| Aspect | Design |
|---|---|
| Coverage | The 7 v1 sub-domains; target ≥ 5 papers each (≥ 35), mixing conference templates (CVPR/ICCV/ECCV/NeurIPS/arXiv) and with/without appendix. |
| Licensing | Store **only identifiers** (arXiv ID + version, DOI), SHA-256 of the exact PDF, and a download script; do not redistribute PDFs unless the licence allows. |
| Freezing | Benchmark versions are immutable (`v0.1`, …); PDF hash mismatch fails the run. |
| Annotation | Written guidelines; gold labels per field: value, status (§B), page, quote, experiment context. ≥ 20 % double-annotated → report inter-annotator agreement. |
| Splits | `dev` (prompt/rule development) and `test` (frozen; touched only for reported results). |
| Metrics | Per-field precision/recall/F1 for stated values (numeric tolerance rules defined), status accuracy (incl. missing vs in_supplementary vs in_code), evidence page accuracy + quote validity, contradiction detection, QA accuracy + abstention, cost & latency. Bootstrap 95 % CIs over papers. |
| Reproducibility | Each run stores git SHA, benchmark version, provider + exact model id, prompt/schema/checklist versions, temperature, seed (where supported), cache disabled, date; outputs + scores saved under `research/eval/runs/<id>/`. |
| Baselines | Rule-only extractor; single-pass LLM without verification; full pipeline. |
| Honesty | Numbers are reported only from stored runs; no novelty claims without a literature review. |

### F. Targets vs measurements

Every performance, cost and accuracy number in `09_mvp_acceptance.md` is a **target** until a stored
benchmark/measurement run supports it. When measured, the acceptance doc gets a new "Measured" column with
the run ID; targets are never edited to match results. (Doc 09 already labels quality/performance numbers as
*targets*; the 24 h purge window above is also a target.)

## 3. Schema additions implied (applied in the Phase 2 migration)

- `extracted_fields`: add `context jsonb not null` (dataset, setting), `searched text[]`, widen `status` check to
  the §B set; `field_evidence`: add `document_id` (for supplementary PDFs) and `page_label`.
- `papers`: add `classification text not null` (`public` | `confidential`), `external_llm_allowed boolean`, `parent_paper_id` (supplementary).
- New: `user_consents`, `spend_counters (period_kind, period_start, reserved_usd, settled_usd)`, `deletion_requests`.
- `profiles`: add `external_llm_enabled boolean default false`.
