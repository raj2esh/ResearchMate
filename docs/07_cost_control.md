# 07 — Cost-Control Strategy

Status: **draft for review**. No prices are hard-coded; actual per-token prices go into the `model_prices`
table and are checked against provider pricing pages when configured.

## Where money goes
1. LLM tokens (QA, extraction) — dominant.
2. Embeddings — small per paper, one-off per unique document.
3. Hosting: API + worker container, Postgres, storage, frontend — mostly free tiers at MVP scale.

## Levers

| Lever | Mechanism |
|---|---|
| Do CPU work first | Parsing, sectioning, chunking, full-text search, rule-based candidate finding and quote verification cost no tokens. |
| Dedupe by PDF hash | Identical PDFs (popular papers) are parsed + embedded once across all users. |
| Response cache | `llm_cache` key = sha256(provider, model, prompt_version, schema_version, input chunk hashes, question normalised). Methodology/extraction for a document are cached across users; QA cached per document+question. |
| Embedding cache | Keyed by (model, chunk text hash). |
| Targeted context | Extraction sends only retrieved/relevant sections (implementation details, experiments, appendix, rule hits), not the whole paper. Hard cap on context tokens per call. |
| Model tiering | Router roles: `extract_cheap` (small model) for most field groups; `extract_strong` only for conflicts/hard groups or the user's "standard" quality. QA defaults to cheap tier. |
| Provider prompt caching | Stable system prompt + schema first in the prompt so provider-side prompt caching applies. |
| Batch APIs | Non-interactive jobs (bulk evaluation) use providers' discounted batch endpoints when available. |
| Remote GPU (optional) | Research/eval and bulk jobs can run on a self-hosted open-weight model via the `openai_compatible` adapter when GPUs are free → zero API cost for those runs. |
| Budgets | Per-request max tokens; per-paper extraction budget; per-user monthly credits (`usage_quotas`); global daily spend cap with a **kill switch** that blocks paid calls and returns `budget_exceeded`. |
| Pre-flight estimate | Extraction returns `estimated_credits` before running; refuse if over remaining quota. |
| Ledger + alerts | Every call written to `llm_calls` with cost; daily cost report; alert at 50/80/100 % of monthly budget. |
| Limits | Max pages, max papers per free user, rate limits on QA. |

## Credits
Users spend **credits**, not tokens; a credit table maps actions (ingest, QA question, extraction run) to
credits. This keeps pricing stable if providers or prices change. The mapping is calibrated from the ledger
after Phase 5 with real measured costs (not estimated now).
