# 02 — System Architecture

Status: **draft for review**. Version 0.1, 2026-10-31.

## 1. Overview

A **modular monolith**: one Python codebase deployed as two processes (API + worker), one Next.js
frontend, and managed services for database, auth and file storage. LLMs and embeddings are reached
through a provider abstraction; a **remote GPU server is an optional provider**, never a dependency.

```
                         ┌──────────────────────────┐
  Browser ──HTTPS──▶     │ Next.js (TypeScript)     │  Vercel / any Node host
                         │ dashboard, PDF viewer    │
                         └────────────┬─────────────┘
                                      │ REST + Supabase JWT
                         ┌────────────▼─────────────┐
                         │ FastAPI  (api process)   │  CPU container (Render/Railway/Fly)
                         │ auth, upload, QA, specs  │
                         └──┬──────────┬────────────┘
             enqueue job    │          │ read/write
                ┌───────────▼──┐   ┌───▼─────────────────────────────┐
                │ worker proc. │──▶│ PostgreSQL + pgvector (Supabase) │
                │ ingestion,   │   │ jobs table = queue (SKIP LOCKED) │
                │ extraction   │   └─────────────────────────────────┘
                └──┬───────┬───┘
     PDF bytes     │       │ LLM / embedding calls (via ProviderRouter)
  ┌────────────────▼┐   ┌──▼─────────────────────────────────────────────────┐
  │ Supabase Storage│   │ Hosted APIs (Anthropic / OpenAI / Gemini / …)       │
  │ (S3-compatible) │   │ Optional: remote GPU vLLM server (OpenAI-compatible)│
  └─────────────────┘   └─────────────────────────────────────────────────────┘
```

## 2. Components

| Component | Responsibility | Tech |
|---|---|---|
| `web` | UI: upload, paper list, PDF viewer with highlights, QA chat, spec editor, gaps, export | Next.js (App Router), TypeScript, pdf.js, Supabase JS (auth only) |
| `api` | Auth (verify Supabase JWT), REST endpoints, quota checks, enqueue jobs, QA (synchronous, streamed) | FastAPI, Pydantic v2, SQLAlchemy 2 (async) + asyncpg, Alembic |
| `worker` | Background jobs: ingest, embed, extract, gap detection, export | Same package, `python -m researchmate.worker`; Postgres-backed queue |
| `core` (library) | Domain logic, no web framework imports: parsing, chunking, retrieval, extraction, verification | Pure Python, fully unit-testable |
| `providers` | LLM + embedding adapters behind one interface | httpx; official SDKs optional |
| Postgres | System of record, vector index, full-text index, job queue, cost ledger, caches | Supabase Postgres 15+/16, pgvector |
| Object storage | Original PDFs, page images (optional), exports | Supabase Storage (abstracted as `BlobStore`) |

## 3. Pipelines

### 3.1 Ingestion (job `ingest_paper`), CPU only

1. Upload → validate (magic bytes `%PDF`, size, page count, not encrypted) → SHA-256.
2. **Content-hash dedupe**: if a `documents` row with this hash is already parsed, link the new paper to it
   and skip parsing/embedding entirely (biggest cost saver).
3. PyMuPDF parse in a **subprocess with timeout + memory limit** (untrusted input):
   `page.get_text("dict")` → blocks/lines/spans with bboxes and font sizes;
   `page.find_tables()` → tables as cells; captions by regex (`Table \d+`, `Fig\. \d+`).
4. Section detection: font-size/weight heuristics + numbering regex (`3.2 Implementation Details`) +
   known headings (Abstract, Method, Experiments, Implementation Details, Appendix). Store hierarchy.
5. Normalisation: de-hyphenation, ligatures (ﬁ→fi), Unicode NFKC, keep a char-offset map back to
   original spans so evidence can be highlighted.
6. Chunking: section-aware, ~400–800 tokens, never across section boundaries; tables become their own
   chunks (rendered as Markdown + caption).
7. Indexing: `tsvector` (full-text) always; embeddings via provider (batched, cached by chunk hash).
8. Image-only pages detected (no text layer) → paper flagged `needs_ocr`; MVP does not OCR.

### 3.2 Question answering with evidence (sync, Phase 4)

1. **Hybrid retrieval**: BM25-style Postgres full-text + pgvector cosine, fused with Reciprocal Rank
   Fusion. Full-text matters: hyperparameters are numbers and exact terms ("AdamW", "cosine") that
   embeddings handle poorly.
2. Prompt with numbered chunks; the model must return Pydantic-validated JSON:
   `{answer, claims:[{text, citations:[{chunk_id, quote}]}], answerable: bool}`.
3. **Deterministic citation verification**: each `quote` must occur in the cited chunk (normalised
   fuzzy match ≥ threshold). Unverified claims are dropped or shown as unsupported; if nothing
   survives → "The paper does not state this."
4. Stream the final verified answer to the UI.

### 3.3 Experiment-configuration extraction (job, Phase 5)

Two complementary extractors, then reconciliation:

- **Rule-based candidate finder (cheap, CPU)**: regexes/dictionaries for optimizer names, LR patterns
  (`1e-4`, `0.001`, `10^{-3}`), "batch size of N", "N epochs/iterations", scheduler names, loss names,
  dataset names. Gives high-recall candidate sentences with exact offsets.
- **LLM structured extraction**: per *field group* (optimisation, data, architecture, losses, eval),
  retrieve relevant chunks (rule hits + hybrid retrieval + implementation-details/appendix sections),
  ask for the Pydantic `ExperimentSpec` subset with mandatory quotes.
- **Verifier**: every value's quote is checked against the source text; a value without a verified quote
  cannot have status `stated`. Numeric values are additionally checked to appear inside the quote.
- **Reconciler**: merges multiple verified values per field → `contradictory` if they conflict and are not
  attributable to different experiments/datasets; groups settings into experiments (main / per dataset /
  ablation).

### 3.4 Gap detection and checklist (Phase 6)

A versioned **requirements checklist** (YAML) lists what a reproducible setup needs per task type
(classification, detection, segmentation, generic). Gap detection is mostly deterministic:
`required field ∧ no verified evidence → missing`; vague language ("standard augmentation",
"as usual", "tuned") → `ambiguous`; reconciler conflicts → `contradictory`; "following [12]" →
`referenced_elsewhere`. The LLM is used only to phrase questions to authors, never to fill values.

## 4. Core data model: the evidence-bearing field

```python
class Evidence(BaseModel):
    page: int                 # 1-based
    quote: str                # verbatim (normalised) text from the paper
    char_start: int; char_end: int   # offsets in document text
    bbox: list[float] | None  # for PDF highlight
    source: Literal["text", "table", "caption", "footnote"]
    verified: bool            # set by verifier, never by the LLM

class FieldStatus(StrEnum):
    STATED = "stated"; INFERRED = "inferred"; MISSING = "missing"
    AMBIGUOUS = "ambiguous"; CONTRADICTORY = "contradictory"
    REFERENCED_ELSEWHERE = "referenced_elsewhere"; USER_PROVIDED = "user_provided"

class Field(BaseModel, Generic[T]):
    value: T | None
    status: FieldStatus
    evidence: list[Evidence] = []
    candidates: list[T] = []          # for contradictory
    note: str | None = None           # reason for inferred/ambiguous
    confidence: float | None = None   # calibrated later (research hook)
```

`ExperimentSpec` = paper-level info + `experiments: list[ExperimentSetting]`, each with `datasets`,
`preprocessing`, `augmentation`, `model` (architecture, backbone, pretrained weights, components),
`training` (optimizer + params, lr, scheduler, warmup, epochs, iterations, batch_size, weight_decay,
grad_clip, precision, seed, hardware), `losses` (name, weight, applied_to), `evaluation` (metrics, splits,
protocol). Every leaf is a `Field[...]`.

## 5. Provider abstraction

```python
class LLMProvider(Protocol):
    name: str
    async def generate(self, req: LLMRequest) -> LLMResponse: ...          # text
    async def generate_structured(self, req: LLMRequest, schema: type[BaseModel]) -> StructuredResponse: ...
    def estimate_cost(self, usage: Usage) -> Decimal: ...

class EmbeddingProvider(Protocol):
    name: str; dim: int
    async def embed(self, texts: list[str]) -> list[list[float]]: ...
```

- Adapters: `anthropic`, `openai`, `gemini`, `openai_compatible` (covers OpenRouter, Together, **vLLM on a
  remote GPU**), and `fake` (deterministic, for tests).
- **ProviderRouter** chooses by *role* (`qa`, `extract_cheap`, `extract_strong`, `embed`) from config,
  applies the cache, budget checks, retries with backoff, and fallback order.
- Prices live in a config table (`model_prices`), not in code, so cost tracking stays correct when
  prices change.
- Embedding dimension is stored per embedding model; switching model = new column/index + re-embed job.

## 6. Remote GPU usage (optional accelerator)

The user has intermittent access to shared GPU servers (e.g. `himtenduh`, 8× A6000, institute network).
They fit ResearchMate as follows:

| Use | How | Required? |
|---|---|---|
| Research & evaluation (Phase 8): run open-weight LLMs on the gold set, compare against API models, calibrate uncertainty | `vLLM` serving an OpenAI-compatible endpoint on the GPU server; the `openai_compatible` adapter points at it | No |
| Batch jobs: re-embed corpus, bulk-extract a benchmark set, OCR experiments | Worker started on/near the GPU host with `PROVIDER_*` env pointing to local vLLM / embedding server | No |
| Fine-tuning a small extractor/verifier (future research) | Offline training scripts in `research/`, outside the web app | No |
| Production traffic | **Not used.** Servers are shared, not permanent, and on a private network | — |

Rules:
- Access only through an **SSH tunnel** (`ssh -L 8001:localhost:8000 user@gpu-host`); never expose the
  vLLM port publicly; endpoint requires an API key even behind the tunnel.
- The router health-checks the remote endpoint; if it is down, it falls back to the hosted API (or the
  job waits, for batch jobs marked `gpu_only`).
- Respect shared-GPU etiquette: check free memory first, never preempt other users' jobs.
- **Policy check needed:** confirm the institute allows its GPUs to be used for a commercial product's
  development. Research/evaluation use is the safer framing.

## 7. Job queue

Postgres `jobs` table with `SELECT … FOR UPDATE SKIP LOCKED`, attempts, backoff, `idempotency_key`,
heartbeat and lease timeout. Rationale: no Redis/Celery to pay for or operate; volume is low (papers,
not events). Swap to a dedicated queue only if throughput requires it.

## 8. Key technical decisions (ADR summary)

| # | Decision | Alternatives | Why |
|---|---|---|---|
| D1 | Modular monolith (api + worker from one package) | Microservices | Solo developer; one deploy unit; boundaries kept as modules so they can split later. |
| D2 | Supabase for Postgres + pgvector + Auth + Storage | Self-hosted Postgres, S3, Auth0 | One managed service, free tier, matches required stack, no local RAM. |
| D3 | Postgres as job queue | Celery+Redis, SQS | Fewer moving parts and costs. |
| D4 | Hybrid retrieval (full-text + vector, RRF) | Vector only | Exact numbers/terms are central to hyperparameters. |
| D5 | Deterministic quote verification gates the `stated` status | Trust LLM citations | Core "never invent" guarantee becomes testable code, not a prompt. |
| D6 | Rules + LLM extraction with reconciliation | LLM only | Rules are free, high-recall and give offsets; LLM handles phrasing variety. |
| D7 | Multi-experiment spec model | Single flat config | Papers use different settings per dataset/ablation. |
| D8 | PyMuPDF only for MVP (no GROBID/Nougat) | GROBID (Java service), Nougat (GPU) | CPU-only, single dependency; revisit if section/table quality is insufficient (measured in Phase 3). |
| D9 | Provider router with roles + fake provider | Hard-coded SDK | Replaceable providers, cheap tests, cost control. |
| D10 | Remote GPU = optional OpenAI-compatible provider | Required GPU path | Uses available GPUs for research without making the product depend on them. |
| D11 | Python 3.12 pinned via uv | System Python 3.14 | Wheel availability and deploy parity. |

## 9. Risks

| Risk | Mitigation |
|---|---|
| PyMuPDF section/table extraction poor on some templates (two-column, CVPR, appendix tables) | Fixture corpus across templates; measure in Phase 3; GROBID as a fallback option. |
| LLM hallucinated values | D5 verifier; `stated` impossible without verified quote; tests enforce it. |
| Prompt injection via PDF text | Paper text is data in delimited blocks; no tools; structured output only; see 06_security. |
| Cost spikes | Budgets, caching, dedupe; see 07_cost_control. |
| Provider outage / price change | Router fallback; prices in DB. |
