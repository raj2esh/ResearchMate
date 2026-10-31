# 05 — Repository Structure

Status: **proposed** (created in Phase 2, not yet). Single git monorepo.

```
ResearchMate/
├── README.md
├── PROGRESS.md                    # running update log (every step, newest last)
├── .env.example                   # all variables documented, no real values
├── .gitignore                     # .env*, venvs, node_modules, data/, *.pdf in fixtures/private
├── docs/
│   ├── 00_environment_report.md … 09_mvp_acceptance.md
│   ├── adr/                       # one file per architecture decision after review
│   └── configuration.md           # every env var: purpose, default, required-in
├── backend/
│   ├── pyproject.toml             # uv-managed, Python 3.12 pinned
│   ├── alembic/                   # migrations
│   ├── src/researchmate/
│   │   ├── api/                   # FastAPI routers, deps (auth, db session), error handlers
│   │   ├── worker/                # job runner, job handlers
│   │   ├── core/                  # pure domain logic (no FastAPI imports)
│   │   │   ├── ingestion/         # pdf_parser.py, sections.py, tables.py, normalize.py, chunking.py
│   │   │   ├── retrieval/         # fulltext.py, vector.py, fusion.py
│   │   │   ├── qa/                # answer.py, citations.py
│   │   │   ├── extraction/        # schema.py (ExperimentSpec), rules/, llm_extractor.py, reconcile.py
│   │   │   ├── verification/      # quote_verifier.py, numeric_check.py
│   │   │   ├── gaps/              # checklist YAMLs, detector.py, export.py
│   │   │   └── evidence.py
│   │   ├── providers/             # base.py, router.py, anthropic.py, openai.py, gemini.py,
│   │   │                          # openai_compatible.py (incl. remote-GPU vLLM), fake.py, cache.py, budget.py
│   │   ├── storage/               # blob store (supabase/s3/local)
│   │   ├── db/                    # SQLAlchemy models, repositories
│   │   ├── prompts/               # versioned prompt templates (qa_v1.md, extract_optim_v1.md …)
│   │   └── config.py              # pydantic-settings; reads env only
│   └── tests/
│       ├── unit/  integration/  contract/
│       ├── fixtures/pdfs/         # synthetic + openly licensed papers only
│       └── golden/                # expected parse/extraction outputs
├── frontend/
│   ├── package.json  next.config.ts  tsconfig.json
│   ├── src/app/                   # routes: /login, /papers, /papers/[id]/{overview,qa,spec,gaps}
│   ├── src/components/            # PdfViewer, EvidenceChip, FieldStatusBadge, SpecTable …
│   ├── src/lib/                   # api client (generated from OpenAPI), supabase client
│   └── tests/                     # vitest + testing-library; e2e/ (playwright)
├── research/                      # NOT shipped: eval & GPU experiments
│   ├── gold/                      # annotation guidelines + annotated specs
│   ├── eval/                      # benchmark harness, metrics, reports (with run metadata)
│   └── gpu/                       # vLLM launch scripts, SSH-tunnel helper, batch jobs for remote GPU
├── deploy/
│   ├── Dockerfile.api  Dockerfile.worker
│   └── render.yaml | fly.toml     # chosen in Phase 9
└── .github/workflows/
    ├── backend.yml                # ruff, mypy, pytest (postgres+pgvector service)
    └── frontend.yml               # lint, typecheck, vitest, build
```

Principles: `core/` never imports web or DB code (pure functions → fast unit tests); providers and storage are
interfaces with swappable implementations; `research/` can use GPUs and heavy deps without affecting the CPU
deployable.
