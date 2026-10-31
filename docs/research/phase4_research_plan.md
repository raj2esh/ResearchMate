# Phase 4 Research Plan: Evidence-Verified Experimental Configuration Extraction and Reproducibility-Gap Detection

Status: **PLAN — no experiments run, no dataset built, no results.** Date: 2026-10-31.
Technical counterpart: [`../13_phase4_extraction_spec.md`](../13_phase4_extraction_spec.md).

## 1. Related work (preliminary scan, not a systematic review)

Scope of this scan: 12 web searches plus 3 abstract pages read on 2026-10-31. A systematic review (Semantic Scholar /
ACL Anthology / arXiv queries, snowballing from the works below) is **required before any novelty claim**.

| Work | What it does | Relation to ResearchMate |
|---|---|---|
| **HyperPIE** — Saier et al., ECIR 2024, [arXiv 2312.10638](https://arxiv.org/abs/2312.10638) | Hyperparameter information extraction framed as NER + relation extraction across CS papers. Fine-tuned BERT beats zero/few-shot LLMs of that time; YAML output beats JSON for LLMs | Closest task. Its abstract page says nothing about evidence spans with pages, missing/ambiguous labels, or multiple configurations. Needs full-text check |
| **SA-Bench** — Hu et al., Findings of EMNLP 2026, [arXiv 2608.24252](https://arxiv.org/abs/2608.24252) | Splits 30 ICLR/ICML/NeurIPS 2025 papers into 1,491 atomic "Semantic Alignment Units" and scores whether LLM-generated reproduction code respects them (best mean 0.301) | Shows that paper specifications are a bottleneck for reproduction. Its unit is code alignment, ours is specification extraction. Possible downstream use of our output; must read the full paper |
| **Reproducibility Copilot** — Bibal et al., AAAI 2026 RAI workshop, [arXiv 2506.20130](https://arxiv.org/abs/2506.20130) | Builds notebooks from paper + code + supplement; reports detecting missing hyperparameters and undocumented preprocessing | Overlaps with gap detection. The abstract gives no benchmark metrics (results described as preliminary) |
| **PaperBench** — Starace et al., ICML 2025, [arXiv 2504.01848](https://arxiv.org/abs/2504.01848) | Agents replicate 20 ICML 2024 papers; 8,316 rubric sub-tasks; best agent 21.0% | End-to-end replication; motivates the problem |
| **CORE-Bench** — Siegel et al., TMLR 2024, [arXiv 2409.11363](https://arxiv.org/abs/2409.11363) | 270 tasks / 90 papers: reproduce results *from code and data* | Computational reproducibility from code; complementary |
| **Paper2Code / PaperCoder** — Seo et al., ICLR 2026, [arXiv 2504.17192](https://arxiv.org/abs/2504.17192) | Multi-agent paper → repository generation | Consumer of specifications; SA-Bench reports its semantic drift |
| **SciREX** — Jain et al., ACL 2020, [arXiv 2005.00512](https://arxiv.org/abs/2005.00512); **AxCell** — Kardas et al., EMNLP 2020 | Document-level (task, dataset, metric, method) and results/leaderboard extraction | Results extraction, not training configuration |
| **Qasper** — Dasigi et al., NAACL 2021, [arXiv 2105.03011](https://arxiv.org/abs/2105.03011) | QA over full NLP papers with evidence paragraphs; large human–model gap in evidence selection | Evidence-grounded paper understanding; paragraph-level, NLP domain |
| Checklists: ML Reproducibility Checklist (Pineau et al.), REFORMS (Kapoor et al., *Sci. Adv.*), NeurIPS checklist | What a reproducible report must contain | Source for our required-field checklist per sub-domain |
| Citation/attribution verification (REASONS [arXiv 2405.02228](https://arxiv.org/abs/2405.02228), CiteGuard [arXiv 2510.17853](https://arxiv.org/abs/2510.17853)) | Whether citations exist or support claims; abstention vs. hallucination | Related to verification and abstention, at the level of citations rather than in-document quotes |
| Selective extraction (e.g. [arXiv 2606.24420](https://arxiv.org/abs/2606.24420), document fields) | Confidence and deferral for LLM field extraction | Method ideas for calibration and abstention |

**Tentative gap (to be confirmed by the systematic review):** in this scan, no work combined all of:
(i) per-parameter training/model/data configuration extraction for CV/DL, (ii) span-level evidence with page and
section, checked by a deterministic verifier, (iii) an explicit status taxonomy separating *missing*, *ambiguous*,
*contradictory*, *in supplementary*, *in code* and *referenced elsewhere*, and (iv) multiple configurations per
paper (dataset, model-variant, ablation). Individual pieces exist (HyperPIE: extraction; Copilot: missing-value
detection; Qasper: evidence; SA-Bench: atomic specification units).

## 2. Research questions

- **RQ1 (grounding):** Does a deterministic evidence-verification gate reduce unsupported ("hallucinated") parameter
  values compared with LLM-only and RAG extraction, and at what recall cost?
- **RQ2 (gaps):** How accurately can missing, ambiguous and contradictory parameters be detected, and does an
  explicit status model beat asking an LLM to flag gaps directly?
- **RQ3 (configurations):** How well can values be attached to the correct configuration (dataset, ablation, variant)?
- **RQ4 (abstention):** Can confidence signals (verifier match, rule–LLM agreement, retrieval rank) support
  selective extraction with a useful risk–coverage trade-off?
- **RQ5 (descriptive, secondary):** How often do recent CV/DL papers leave reproduction-critical parameters missing
  or ambiguous? This would be a measured finding, reported with uncertainty, not assumed.

## 3. Hypotheses (falsifiable; may be rejected)

- H1: Adding the verification gate lowers the unsupported-value rate vs. the same extractor without the gate, with a
  recall drop smaller than the precision gain (compared on F1 and on unsupported-value rate separately).
- H2: Status resolution with explicit rules plus verified evidence gives higher missing-field recall at equal
  precision than an LLM asked to list missing fields.
- H3: Rules-only extraction gives high precision but low recall. The hybrid beats it on recall without losing
  precision beyond a stated tolerance (tolerance pre-registered before the test-set run).
None of these is assumed. Negative results will be reported.

## 4. Benchmark construction (RM-CV-Bench, working name)

| Item | Plan |
|---|---|
| Size | **Pilot: 20 papers** (guideline iteration). Target **100–200** after the guideline stabilises. This is a target, not a dataset that exists |
| Coverage | The 7 v1 sub-domains (detection, segmentation, COD, weakly supervised, self-supervised, ViTs, video), mixed venues/templates, with and without appendices |
| Contamination | A held-out split of papers published **after** the evaluated models' training cutoffs (where documented); report results separately for pre- and post-cutoff papers |
| Licensing | Store arXiv IDs + versions + PDF SHA-256 + download script; redistribute PDFs only if the licence allows |
| Annotation unit | (configuration, field) → value, status, evidence spans (char offsets + page), source_type, notes |
| Guidelines | Written before the pilot. Hard cases defined explicitly: per-GPU vs total batch, "default" settings, schedules without parameters, values only in tables, values for some datasets only |
| Agreement | ≥ 20 % double-annotated: Krippendorff's α (status), exact-match agreement (values), span-overlap F1 (evidence); disagreements adjudicated and logged |
| Splits | `dev` (guideline + prompt/rule development) and `test` (frozen; touched only for final reported runs) |
| Versioning | Immutable versions; every result cites benchmark version + git SHA |

Annotation effort is the main cost. Estimate it from the pilot (minutes per paper), not before.

## 5. Systems compared

| ID | System | Notes |
|---|---|---|
| B0 | Rules-only (ours, §5.2 of the spec) | No LLM; privacy-preserving mode |
| B1 | LLM-only, full paper in context | Same schema, no retrieval, no verifier |
| B2 | Standard RAG + LLM | Top-k chunks, no verifier |
| B3 | Structured LLM extraction | Our candidate localisation + schema, **no** verifier or status resolution |
| S | Full system | B0 + B3 + verification gate + configuration association + status resolution |

Models: at least one hosted API model (provider per spec §9) and, optionally, open-weight models run on the remote
GPU cluster (only with confirmed permission, FD5; research use, public benchmark papers only). The same prompts,
schema version and temperature are used for every model, and each run stores its full configuration.

## 6. Metrics

| Aspect | Metric |
|---|---|
| Values | Field-level precision / recall / F1 for `stated` values; exact match after normalisation; numeric tolerance rules defined per field before evaluation |
| Status | Accuracy and macro-F1 over the 8 statuses; per-status P/R (missing, ambiguous, contradictory, in_supplementary, in_code) |
| Evidence | Span-overlap F1 vs gold spans; page-localisation accuracy; % of shown evidence a human judges as supporting |
| Hallucination | Unsupported-value rate: share of `stated` outputs with no supporting gold evidence |
| Configurations | Configuration-assignment accuracy for correctly extracted values |
| Abstention/calibration | Risk–coverage curves, AURC; ECE when probabilities are reported |
| Cost | Tokens, USD and latency per paper (from the spend ledger) |
Statistics: paper-level bootstrap 95 % CIs; paired comparisons on the same papers; per-sub-domain breakdowns
reported with sample sizes.

## 7. Ablations
Verifier on/off · status resolution rules vs LLM gap listing · section priors on/off · rules on/off in the hybrid ·
retrieval depth k · with/without configuration association · model size/tier · table structure (after spec 4.5).

## 8. Threats to validity and limitations
- Annotation subjectivity (ambiguity is partly a judgement): mitigated by guidelines, double annotation and
  reported agreement.
- Selection bias (paper choice): sampling protocol written before selection.
- PDF extraction errors propagate: report errors attributable to parsing separately (gold annotated on the PDF).
- Contamination of LLM training data: post-cutoff split.
- Verification limits: verbatim matching cannot catch a real quote attached to the wrong configuration. That is
  measured by RQ3, not hidden.
- Single annotator in the pilot: pilot results are for guideline development only and not reported as findings.

## 9. Expected contribution (conditional on results)
A task definition and status taxonomy for reproducibility-oriented configuration extraction; an annotated CV/DL
benchmark with span-level evidence; an evaluation of verification-gated extraction against LLM-only and RAG
baselines; and, if supported by data, a measured estimate of how often reproduction-critical details are missing.
Whether the method improves on baselines is an open question to be answered by the experiments.

## 10. Next research actions
1. Systematic literature review: full texts of HyperPIE, SA-Bench, Reproducibility Copilot; search for 2025–2026
   work on "experimental setup extraction", "hyperparameter extraction LLM", "reproducibility gap detection".
2. Draft annotation guidelines and the per-sub-domain required-field checklist.
3. Select the 20 pilot papers (sampling protocol first).
