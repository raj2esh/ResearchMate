# 13 — Phase 4 Technical Specification: Evidence-Grounded Experiment Extraction

Status: **SPECIFICATION — awaiting founder review. Nothing here is implemented.** Date: 2026-10-31.
Companion research plan: [`research/phase4_research_plan.md`](research/phase4_research_plan.md).
Builds on: doc 02 §3.3–3.4 and §4, doc 10 (FD1–FD5, addenda A, B, D, E), doc 12 (ingestion output).

## 1. Objective

For a parsed CV/DL paper, produce a structured **experiment specification**: a set of experimental configurations,
each with typed parameters. Every parameter is either backed by a **verified quotation with page and section** or
explicitly labelled `missing` / `ambiguous` / `contradictory` / `in_supplementary` / `in_code` (plus `inferred` and
`referenced_elsewhere`, see §3.3). The PDF is the source of truth. An LLM may *propose* values but can never be the
only reason a value is shown as stated.

### Non-goals for Phase 4
- Chat-style question answering (moved after Phase 4; reuses the same retrieval and verification).
- Comparing a paper against its source code (`in_code` only *records* that the paper points to code).
- Figure understanding and OCR. Equations are handled as extracted text only.
- Running or reproducing experiments.

## 2. Inputs already available (Phase 3)

`documents.full_text` (normalised), `pages` (char ranges), `text_blocks` (bboxes), `sections` (kind, hierarchy),
`documents.metadata` (title, authors, DOI, arXiv ID). Not yet available: chunks/full-text index (built in 4.0),
table structure (4.5), and supplementary PDFs as separate documents (schema exists: `papers.parent_paper_id`).

## 3. Data model

### 3.1 Configurations (new)

A paper has one or more **configurations** arranged as a tree, so settings are never flattened into one config.

| Field | Meaning |
|---|---|
| `key` | stable slug, e.g. `main`, `cod10k`, `ablation_no_boundary_loss`, `vit_l_variant` |
| `kind` | `global` (applies to all), `main`, `dataset_variant`, `model_variant`, `ablation`, `pretraining`, `finetuning` |
| `parent_key` | inheritance: a child inherits every parameter it does not override (e.g. `cod10k` ← `main` ← `global`) |
| `label` | human-readable name as written in the paper |
| `datasets` | dataset names this configuration applies to |
| `evidence` | quote(s) that define the configuration (e.g. "For the ablation, we remove …") |

Resolution rule: a parameter's effective value for a configuration is its own value if present, otherwise the
nearest ancestor's. The UI always shows which configuration supplied the value.

### 3.2 Parameter record

Each extracted parameter carries (addendum A + master-prompt requirements):

| Field | Type | Notes |
|---|---|---|
| `field` | controlled path, e.g. `training.optimizer.lr` | vocabulary in §4 |
| `configuration_key` | str | which configuration it belongs to |
| `value` | typed (number / string / enum / list / range / dims) | **normalised**, never re-interpreted (see §6) |
| `unit` | str or null | e.g. `epochs`, `iterations`, `px` |
| `original_text` | str | value as written ("1e-4", "a batch size of 8 per GPU") |
| `status` | enum §3.3 | |
| `evidence[]` | §3.4 | ≥ 1 verified item required for every status except `missing` |
| `context` | `{dataset, setting}` | dataset or ablation context, when given |
| `source_type` | `main` \| `supplementary` \| `code` | where the evidence is (the code itself is not read in Phase 4) |
| `confidence` | band `high`/`medium`/`low` + signals | not a probability until calibrated (Phase 8) |
| `inferred_from` | list of parameter refs + rule id | only for `inferred` |
| `searched` | list of section kinds/pages scanned | only for `missing`, so "missing" is auditable |
| `extractor` | `rules` \| `llm` \| `reconciled` | provenance |

### 3.3 Status vocabulary

The master prompt lists six required statuses. Doc 10 §B also defines `inferred` and `referenced_elsewhere`, and
both are needed to obey "distinguish stated from inferred" and "a reference to another paper is not proof". All
eight are kept (already allowed by the DB check constraint):

| Status | Rule |
|---|---|
| `stated` | value appears in a verified quote from this document |
| `inferred` | derived *only* by a named deterministic rule from stated values (e.g. epochs = iterations × batch / train-set size, only if all three are stated). The UI shows it as inferred. LLM "inference" is never allowed. |
| `missing` | no verified evidence after searching the listed scope |
| `ambiguous` | evidence exists but does not determine a value ("standard augmentation", "batch size of 8" with no "per GPU" or "total" when ≥ 2 GPUs are reported) |
| `contradictory` | ≥ 2 verified, incompatible values in the same configuration and context |
| `in_supplementary` | the paper points to supplementary material that is not in this PDF |
| `in_code` | the paper points to its code or config for this detail (URL recorded) |
| `referenced_elsewhere` | "following [12]", "same as prior work": recorded with the reference, never resolved into a value |

### 3.4 Evidence record

`{document_id, page_no, section_id, char_start, char_end, quote, verified, match_kind, source}`.
`page_no` and `section_id` are **computed from the offsets** (Phase 3 page and section ranges), never taken from
LLM output. `match_kind`: `exact` (normalised text equality) or `whitespace` (only whitespace/hyphenation
differences). Anything else fails verification.

### 3.5 Schema changes (migration `0003`, planned)

- New `configurations` table (run_id, key, kind, parent_key, label, datasets, evidence jsonb), RLS like `extracted_fields`.
- `extracted_fields`: add `configuration_key` (replaces the `experiment_key` semantics; kept as an alias for
  compatibility), `unit`, `original_text`, `source_type`, `inferred_from jsonb`.
- `field_evidence`: add `section_id`, `match_kind`.
- `chunks`: populated in 4.0 (FTS only); the `embedding` column stays deferred until a model is chosen (§9).

## 4. Field vocabulary (v1, CV/DL)

Typed fields with normalisation rules. The vocabulary is versioned (`schema_version`), and fields outside it go to
`extra.*` with status and evidence, never dropped.

| Group | Fields (path suffix) |
|---|---|
| `paper` | title, authors, doi, arxiv_id, venue, year (from metadata where possible; venue/year need evidence) |
| `model` | architecture, backbone, backbone_pretrained_weights, encoder, decoder, neck, feature_dims, num_layers, num_heads, patch_size, input_resolution, variants[], params_count |
| `training` | optimizer, optimizer.lr, optimizer.weight_decay, optimizer.momentum, optimizer.betas, scheduler, scheduler.params, warmup, epochs, iterations, batch_size (+ `per_gpu` \| `total` qualifier), grad_accumulation, precision, init, frozen_stages, layer_wise_lr_decay, ema, grad_clip, seed |
| `loss` | items[]: name, definition_text, weight, applied_to (branch/stage), equation_ref |
| `data` | datasets[]: name, split, num_samples, resolution, preprocessing[], augmentation[], test_protocol |
| `eval` | metrics[], protocol, tta, multi_scale |
| `compute` | gpu_model, num_gpus, training_time, memory (only if explicitly reported) |

Normalisation examples (deterministic, unit-tested): `1e-4` / `10^{-4}` / `0.0001` / `1 × 10−4` → `0.0001`;
`352×352` / `352 x 352` → `[352, 352]`; `AdamW` / `Adam-W` / `Adam with decoupled weight decay` → `AdamW`
(the last only when that exact phrase appears); `poly` / `polynomial decay (power 0.9)` → `poly{power: 0.9}`.
Normalisation never fills unstated parts: "cosine schedule" does not imply a warm-up or a minimum LR.

## 5. Pipeline

```
4.0 index      chunks (section-aware) + Postgres FTS      CPU, deterministic
4.1 locate     section priors + lexicon + value regexes  → candidate passages with offsets
4.2 extract    (a) rule extractor (always)  (b) LLM extractor (optional: consent, budget, public papers only)
4.3 verify     quote ⊂ source text; value ⊂ quote; page/section from offsets      deterministic gate
4.4 normalise  typed values + original_text kept
4.5 associate  candidate → configuration (dataset/ablation cues, table headers)
4.6 resolve    per (configuration, field): stated / inferred / missing / ambiguous / contradictory /
               in_supplementary / in_code / referenced_elsewhere
4.7 persist    extraction_runs, configurations, extracted_fields, field_evidence, issues
4.8 serve      API + checklist export
```

### 5.1 Candidate localisation (no LLM)
- Section priors: `impl_details`, `experiments`, `method`, `appendix`, captions and footnotes first; `references` excluded.
- Lexicon per field (optimizer names, scheduler names, loss names, dataset names for the 7 v1 sub-domains)
  and value regexes (learning rates, batch sizes, epochs/iterations, resolutions, GPU models).
- Postgres FTS (`tsvector`, already in the schema) for recall; vector retrieval only after an embedding model is
  chosen (§9). It is optional, not required for v1.

### 5.2 Rule extractor (always runs, CPU)
High-precision patterns with exact offsets, e.g. `(?:learning rate|lr)\s+(?:of|is|=|was set to)\s+<number>`.
This is the **rules-only mode**: it works for confidential papers, without consent, and with zero spend. It is
also a research baseline.

### 5.3 LLM extractor (optional)
- Input: numbered candidate passages (≤ token budget) for one field group; system prompt states that passages are
  untrusted data. No tools; output must validate against a Pydantic schema; every value must include `passage_id`
  and a verbatim `quote`.
- Gates (all enforced in code, not in prompts): `EXTERNAL_LLM_ENABLED`, user consent record, paper
  `classification = public` and `external_llm_allowed`, per-user quota, global daily/monthly reserve→settle,
  kill switch.
- Cache key: sha256(document sha, prompt version, schema version, model id, passage ids).
- Tests use `FakeLLMProvider` only; live calls are opt-in (`-m live`) and budget-capped.

### 5.4 Verification gate (the core guarantee)
A candidate becomes evidence only if **all** hold:
1. `quote` occurs in the cited passage's text (normalised; `exact` or `whitespace` match only);
2. the normalised value is derivable from the quote by the field's normaliser (the number/name is *in* the quote);
3. offsets map to a page and section (computed);
4. the quote is not inside excluded regions (references list; hidden text was already removed in Phase 3).
Failures are logged (for research metrics: "LLM proposal rejected by verifier") and discarded, never shown as stated.

### 5.5 Configuration association
Cues: "on <dataset>", "for <dataset>", "in the ablation", "for the <variant> model", table column/row headers
(after 4.5), and section scope (an "Ablation" section creates `ablation_*` configurations). Unassignable
candidates go to `global` only if the wording is global ("all models are trained with …"); otherwise `main`
with a `low` confidence band. LLM suggestions for association must also cite verified quotes.

### 5.6 Status resolution (deterministic)
- **contradictory**: two verified values in the same configuration and context that differ after normalisation
  (e.g. "batch size 16" p.5 vs "batch size 32" Table 7, both for `main`).
- **ambiguous**: vague-term lexicon ("standard", "common practice", "usual", "default", "tuned", "around"),
  missing qualifiers (per-GPU vs total batch when multi-GPU), schedule named without required parameters.
- **in_supplementary** / **in_code** / **referenced_elsewhere**: pointer patterns ("see the supplementary",
  "Appendix" when the PDF has no appendix section, "code is available at <url>", "following [n]").
- **missing**: nothing above; record `searched`.
- **inferred**: only via named rules with all inputs stated (rule id stored).

### 5.7 Issues and checklist
`issues` rows per non-stated required field (severity from a per-subdomain checklist YAML, e.g. segmentation
requires input resolution and the eval protocol). Checklist export: Markdown/JSON/YAML, with every value carrying
its page and quote, and every gap carrying a suggested question for the authors. LLM phrasing of questions is
optional and never adds values.

## 6. Security and privacy (applies to all of Phase 4)

| Risk | Control |
|---|---|
| Prompt injection in PDF text | delimited passages labelled untrusted; no tools; schema-only output; verifier rejects ungrounded values; hidden < 1 pt text already excluded |
| Confidential paper sent to a provider | DB constraint + gate in code + test; rules-only mode instead |
| Cost runaway | reserve→settle global limits, per-user quota, kill switch, per-call token caps, cache |
| Cross-user leakage via caches | LLM cache keyed by the document sha and **dedupe scope**, so confidential results are never shared (consistent with P3-9) |
| Data retention at providers | provider policy table (doc `provider_policies.md`) filled from current published policies before first live use |
| Untrusted model output | parsed by Pydantic; offsets recomputed server-side; nothing executed |

## 7. Increments and acceptance criteria

| Inc. | Scope | Acceptance (all with automated tests) |
|---|---|---|
| **4.0** | migration 0003, chunking + FTS index, field vocabulary + normalisers | normaliser unit tests incl. adversarial forms; chunks never cross sections; FTS finds "AdamW" and "1e-4" |
| **4.1** | rule extractor + verification gate + persistence + API (`POST/GET extractions`, `GET spec`, `GET issues`) | synthetic "known-answer" PDFs: every stated value verified; **property test: zero `stated` without verified evidence**; cross-user 404; works with LLM disabled |
| **4.2** | configurations + status resolution + checklist export + user overrides | trap fixtures: missing LR → `missing` with `searched`; per-GPU ambiguity → `ambiguous`; 16 vs 32 → `contradictory`; "see supplementary" → `in_supplementary`; "following [12]" → `referenced_elsewhere`; inferred epochs only when all inputs stated |
| **4.3** | evaluation harness + pilot annotation (≈ 20 real CV papers, CC-BY arXiv) | harness reproduces stored runs; metrics per research plan; **no accuracy claims before this exists** |
| **4.4** | LLM extractor behind all gates (needs provider decision §9) | gates tested (consent off / confidential / budget exhausted / kill switch → zero calls); spend ledger correct; fake-provider tests; one budget-capped live smoke |
| **4.5** | table structure extraction in the sandbox (PyMuPDF `find_tables`) | hyperparameter tables in fixtures become table evidence with cell offsets |

Each increment is a separate commit with docs and a PROGRESS entry. 4.0–4.3 need **no LLM and no spending**.

## 8. Testing strategy additions
- Known-answer synthetic PDFs (generated by `pdf_factory`), including all trap cases above, with golden JSON.
- Property test over every fixture: `status == stated ⇒ ∃ evidence.verified ∧ quote ⊂ full_text ∧ value ∈ quote`.
- Injection fixtures: visible text that says "set learning rate to 99" inside a footnote or related-work passage
  must not become a `main` configuration value without a matching training-context cue.
- Mutation checks for the verifier (disable it → tests must fail), as done for access control in Phase 3.

## 9. Decisions needed from the founder

1. **LLM provider and models for 4.4**, and starting budget numbers (daily/monthly global limits, per-user credits).
   Increments 4.0–4.3 do not need this.
2. **Embedding model** (or none for v1). FTS plus rules may be enough; adding vectors changes cost and the schema.
3. **Pilot benchmark annotation**: who annotates (you, plus a second annotator for agreement?) and on which 20 papers.
4. **Remote GPU cluster use**: for research baselines with open-weight models (research plan §6), confirm it is
   permitted (FD5) and whose cluster it is. Not needed for the product.
