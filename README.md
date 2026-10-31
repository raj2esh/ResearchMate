# ResearchMate

Research-grade AI assistant that turns Computer Vision / Deep Learning papers into **reproducible experimental
specifications** — every value backed by a verifiable quote from the paper, or explicitly marked missing,
ambiguous or contradictory. It never invents experimental details.

> **Status: Phase 3 (PDF ingestion) implemented and locally validated. Phase 2 hosted Supabase checks pending.**
> v1 scope: Computer Vision / Deep Learning papers.
> See [PROGRESS.md](PROGRESS.md) for the running update log.

## Planned features (MVP)
- Upload PDFs; extract text, sections, tables, captions, page numbers. *(Phase 3: upload, validation, dedupe,
  sandboxed text/metadata/section extraction and deletion are implemented; tables come later.)*
- Question answering with page-level evidence.
- Methodology explanation; architecture, dataset, preprocessing and training-config extraction
  (optimizer, LR, scheduler, epochs, batch size, losses).
- Missing / ambiguous / contradictory configuration detection.
- Reproduction checklist export (Markdown / JSON / YAML).

## Stack
Next.js + TypeScript · FastAPI (Python 3.12) · PyMuPDF · Pydantic · PostgreSQL + pgvector (Supabase) ·
Supabase Auth/Storage · provider-independent LLM layer (hosted APIs; optional self-hosted model on a remote
GPU via an OpenAI-compatible endpoint) · pytest, Vitest, Playwright. Runs entirely on CPU hosting.

## Design documents
| # | Document |
|---|---|
| 00 | [Environment report](docs/00_environment_report.md) |
| 01 | [Product requirements](docs/01_PRD.md) |
| 02 | [System architecture + key decisions](docs/02_architecture.md) |
| 03 | [Database schema](docs/03_database_schema.md) |
| 04 | [API specification](docs/04_api_spec.md) |
| 05 | [Repository structure](docs/05_repository_structure.md) |
| 06 | [Security](docs/06_security.md) |
| 07 | [Cost control](docs/07_cost_control.md) |
| 08 | [Testing strategy](docs/08_testing_strategy.md) |
| 09 | [MVP acceptance criteria](docs/09_mvp_acceptance.md) |
| 10 | [Founder decisions + requirement addenda (binding)](docs/10_founder_decisions_and_addenda.md) |
| 11 | [Phase 2 plan](docs/11_phase2_plan.md) |
| 12 | [Phase 3: PDF ingestion design note](docs/12_phase3_ingestion.md) · [Ingestion API](docs/api/ingestion.md) · [OpenAPI](docs/api/openapi.json) |
| 13 | [Phase 4 spec: evidence-grounded extraction](docs/13_phase4_extraction_spec.md) · [Research plan](docs/research/phase4_research_plan.md) (proposed, not implemented) |
| — | [Configuration reference](docs/configuration.md) · [Supabase setup](docs/supabase_setup.md) · [Data export & recovery](docs/data_export_recovery.md) · [Provider policies](docs/provider_policies.md) · [Consent text draft](docs/privacy_disclosure_draft.md) |

## Roadmap
1. Requirements & architecture ✅ (approved 2026-10-31)
2. Repository & environment setup ✅ locally validated (hosted Supabase checks pending)
3. PDF ingestion & document storage ← **current** (implemented, awaiting review)
4. Paper QA with evidence
5. Experiment-configuration extraction
6. Missing-information & contradiction detection
7. Frontend dashboard
8. Evaluation & benchmarking
9. Authentication, billing & deployment

## Getting started (local, no GPU, no Docker)

Prerequisites: Linux, [uv](https://docs.astral.sh/uv/), Node ≥ 20.9, PostgreSQL 18 binaries + pgvector
(`sudo apt install postgresql-18 postgresql-18-pgvector postgresql-client-18`).

```bash
# backend
cd backend
uv sync                                  # Python 3.12 venv + locked deps
scripts/localdb.sh init && scripts/localdb.sh start   # private test cluster on port 54329 (no sudo)
uv run pytest                            # unit + integration (local DB, fake LLM, network blocked)
uv run ruff check . && uv run mypy

# run the API against the local DB
export ENVIRONMENT=dev DB_TARGET=local DATABASE_URL=$(scripts/localdb.sh url)
uv run alembic upgrade head
uv run uvicorn researchmate.api.main:app --reload    # http://localhost:8000/docs
uv run python -m researchmate.worker                 # second terminal: parses uploads, runs deletions

# frontend (placeholder only)
cd ../frontend
npm install && npm test && npm run build
npm run dev                                           # http://localhost:3000
```

Test subsets: `uv run pytest -m "not integration"` (no DB), `uv run pytest -m integration` (local DB),
`uv run pytest --cov=researchmate` (coverage). Integration tests reset only the private test cluster.

Stop the test cluster when done to free RAM: `backend/scripts/localdb.sh stop`.
For the hosted dev database see [docs/supabase_setup.md](docs/supabase_setup.md). All variables:
[docs/configuration.md](docs/configuration.md).
