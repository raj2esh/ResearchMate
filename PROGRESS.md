# ResearchMate — Progress / Update Log

Every step is appended here (newest last): what was done, why, what is pending, and decisions taken.

## 2026-10-31 — Phase 1: requirements & architecture (documents only)

**Done**
- Project created as its own folder `~/ResearchMate` (kept separate from WSCOD/CECSV/other research work).
- Inspected the local dev environment → `docs/00_environment_report.md`
  (8 cores, 7 GiB RAM, no GPU; Python 3.14 only; Node 20; no Docker/Postgres/uv).
- Wrote Phase 1 documents `docs/01`–`09`: PRD, architecture (+ decision table D1–D11), DB schema (SQL draft),
  API spec, repo structure, security, cost control, testing strategy, MVP acceptance criteria. README added.
- User asked to "use GPU remotely": added as an **optional** provider (vLLM on a remote GPU server such as
  himtenduh, OpenAI-compatible endpoint over an SSH tunnel) for research/evaluation and batch jobs only;
  production never depends on it (architecture §6, decision D10).

**Not done / no claims**
- No code written, no tests run, no literature review yet (no novelty claims made).

**Waiting on the user (review before Phase 2)**
1. Approve or change the key decisions (Supabase for DB/Auth/Storage, Postgres job queue, hybrid retrieval,
   deterministic quote verification, PyMuPDF-only parsing, multi-experiment spec model).
2. Dev database choice: hosted Supabase dev project (recommended) vs native Postgres vs installing Docker.
3. v1 domain focus: CV only or general ML.
4. OK to send paper text to third-party LLM APIs (to be disclosed to users)?
5. Confirm institute policy allows using shared GPU servers for this project's development/evaluation.

## 2026-10-31 — Phase 1 approved; Phase 2 planned (not executed)

**Founder decisions recorded** → `docs/10_founder_decisions_and_addenda.md` (binding; docs 00–09 kept unchanged):
- FD1 all Phase 1 architecture decisions approved.
- FD2 free hosted Supabase for dev; RLS enforced; service-role key backend-only; export/recovery documented; local tests need no hosted DB.
- FD3 v1 domain = CV/DL only: detection, segmentation, camouflaged object detection, weakly supervised, self-supervised, ViTs, video understanding; extensible to general ML.
- FD4 external LLM processing only with disclosure + explicit consent, documented provider policies, an off switch, never for confidential/unpublished docs without authorization.
- FD5 remote GPU optional; no commercial workloads on shared IIT Mandi GPUs without institutional + admin permission; production never depends on them.
- Addenda A–F: mandatory per-parameter quote/page/context/status/confidence; new statuses `in_supplementary`, `in_code`
  (distinct from `missing`); deletion + cleanup requirements; consent switch + global daily/monthly spend limit
  (atomic reserve→settle); RM-CV-Bench benchmark design; all numbers in doc 09 remain targets until measured.

**Phase 2 pre-checks (actually run)**
- Ubuntu 26.04.1, 8 cores, RAM 7.1 GiB (~1.8 GiB available at check), swap 4 GiB (2 GiB used), disk 51 GB free.
- Node v20.20.2 (nvm), npm 10.8.2, corepack 0.34.6 — OK.
- No `python3.12` apt package on Ubuntu 26.04; **installed uv 0.13.6** (`~/.local/bin`, rc files untouched);
  `uv python list` shows cpython-3.12.16 available → Python 3.12 feasible (not yet downloaded).
- apt offers postgresql-18 + postgresql-18-pgvector for local integration tests (needs sudo; not installed).
- Docker not installed and not planned.

**Phase 2 plan** → `docs/11_phase2_plan.md` (status: awaiting approval). Nothing beyond uv was installed; no code written.

## 2026-10-31 — Phase 2 executed (repository & environment setup)

Approved by the founder ("done"), who also installed `postgresql-18`, `postgresql-18-pgvector`, `postgresql-client-18`.

**Environment**
- Python 3.12.16 installed via uv (managed build); backend venv 434 MB. Key locked versions: fastapi 0.162.0,
  pydantic 2.14.2, pydantic-settings 2.16.2, sqlalchemy 2.1.6, asyncpg 0.32.0, alembic 1.20.1, pymupdf 2.0,
  pgvector 0.5.1, pyjwt 2.15.1, pytest 9.2.0, ruff 0.17.3, mypy 2.4.1.
- Frontend: Next.js 16.4.3, React 19.3.0, TypeScript 5, Vitest + Testing Library; node_modules 656 MB.
- Local test DB: **private user-owned Postgres 18 cluster** (`backend/scripts/localdb.sh`, port 54329,
  `~/.local/share/researchmate/pg18`). No sudo, no Docker, never a hosted DB. Deviation from plan: the apt-installed system Postgres
  service is not used (role creation there needs sudo). It can be disabled to save RAM:
  `sudo systemctl disable --now postgresql`.
- No ML packages, no Docker, no GPU work.

**Built**
- Git repo initialised (`main`); **nothing committed yet**, waiting for the founder.
- `.gitignore`, `.editorconfig`, `.pre-commit-config.yaml` (pre-commit-hooks v6.0.0, gitleaks v8.30.1, project-pinned ruff).
  Hooks not installed yet.
- Backend: typed settings with environment rules (test forbids external LLM/Supabase secret; LLM requires global
  spend limits; prod requirements), FastAPI app factory, RFC 9457 errors, request IDs, `/v1/health`,
  `/v1/health/ready`, Supabase JWT verification (JWKS; HS256 test key only in `test`), provider interfaces +
  fake LLM/embedding providers, blob-store interface + local store (path-traversal safe).
- Migration `0001`: 25 tables from docs 03 + 10 §3 (statuses incl. `in_supplementary`/`in_code`, experiment
  `context`, `searched`, consents, spend counters, deletion requests, classification with DB constraint
  `confidential_never_external`). RLS on **every** table incl. `alembic_version`; 12 read-only owner policies; no client
  write policies. Local auth shim (auth.users, auth.uid(), anon/authenticated/service_role) only when `DB_TARGET=local`.
  Deviation: `chunks.embedding` + HNSW index deferred to Phase 4 (vector dimension depends on the embedding model).
- Frontend: placeholder page only, `src/lib/env.ts` (rejects secret-looking NEXT_PUBLIC_* names), Vitest smoke tests.
- CI workflows (`.github/workflows/backend.yml` with `pgvector/pgvector:pg17`, `frontend.yml`, gitleaks). Not run yet: no GitHub repo exists.
- `deploy/Dockerfile.api` (not built; no Docker locally).
- Docs: `configuration.md`, `supabase_setup.md`, `data_export_recovery.md`, `provider_policies.md` (template, unfilled),
  `privacy_disclosure_draft.md`. README updated (status, docs table, getting started). Docs 00–11 not modified.

**Test results (actual runs, 2026-10-31)**
- Backend `uv run pytest`: **26 passed**, 1 warning (Starlette deprecation suggesting `httpx2`; not acted on because
  installing that package was blocked by the permission check as unvetted). Coverage 92 % (286 statements).
- Integration tests (in those 26) on the local cluster: RLS covers all tables; user A sees only own paper; shared tables hidden from
  `authenticated`; client DELETE denied; `anon` sees nothing; confidential+external rejected; negative spend rejected; `/ready` OK.
- Migration up → down → up verified manually.
- `ruff check` clean, `ruff format --check` clean, `mypy --strict` clean (24 files).
- Frontend: `npm test` 4 passed; `eslint` clean; `next typegen && tsc --noEmit` clean; `next build` OK (peak RSS ≈ 750 MB, 7.5 s).
- Not run: CI (no remote), Supabase smoke test (no project yet), restore drill (no project yet).

**Pending for Phase 2 sign-off (founder)**
1. Create the Supabase dev project following `docs/supabase_setup.md`, apply the migration, run the smoke check.
2. Decide on the first commit and whether to create a private GitHub repo (CI runs only there).
3. Fill `docs/provider_policies.md` before any external LLM use (Phase 4).

## 2026-10-31 — Phase 2 approved locally; first commit; Phase 3 implemented

**Phase 2 status: locally validated.** Hosted Supabase checks (migration, RLS check, export/restore drill) are
**pending**: `backend/.env` does not exist yet. The founder will create the project and write the keys there; no
secrets in chat.

**First commit** (founder-authorised): `cc030c98aef2bf3f6673ee3bda1befafd3e14f53` on `main`, 93 files.
Pre-commit checks run: `git status`/staged list reviewed; `backend/.env`, `frontend/.env*` confirmed ignored;
grep scan of the staged diff for key/token/password patterns found only the throwaway CI container credential
`ci:ci`; no PDFs, dumps, DB files, venvs, node_modules or build output staged. Fixed before committing:
`frontend/.gitignore` (from create-next-app) ignored `.env.example`; added `!.env.example`.

**GitHub repository: not created.** `gh` CLI is not installed and GitHub login is interactive. Needs the founder:
`sudo apt install gh && gh auth login`. Then the repo can be created private and CI enabled.

**Phase 3 (PDF ingestion), implemented. Not committed yet.** Design note: `docs/12_phase3_ingestion.md`;
API: `docs/api/ingestion.md` + generated `docs/api/openapi.json`.
- Endpoints: `POST /v1/papers`, `GET /v1/papers`, `GET /v1/papers/{id}`, `GET /v1/papers/{id}/pages/{n}`,
  `GET /v1/papers/{id}/sections`, `DELETE /v1/papers/{id}`, `DELETE /v1/papers?confirm=delete-all`, `GET /v1/jobs/{id}`.
- Pipeline: streaming body-size cap, then strict signature check, SHA-256, hash-based dedupe, content-addressed storage
  key, Postgres job queue, sandboxed PyMuPDF parser (separate process, rlimits, timeout, empty env), column-aware
  text with offsets, metadata (incl. arXiv ID/DOI, hidden-text count, image-only pages), basic section detection
  (outline first, then typography), transactional persistence, purge with shared-document reference counting.
- Migration `0002_ingestion` (up/down/up verified on the local cluster).
- New dependency: `python-multipart` only. No ML/GPU packages, no LLM calls.
- Changes found during implementation (details in docs/12):
  - The 1 KB-tolerant PDF header check let an HTML polyglot through, so the header is now required at byte 0.
  - A parser bug produced `"\n\n"` text for blank PDFs; fixed.
  - `PARSER_MEMORY_MB` default raised 1024 → 2048: it is an address-space limit, and the imports alone need ~1.3 GB
    virtual (measured; RSS ~157 MB on a 40-page PDF).
  - One engine per event loop (asyncpg loop binding).
  - Local blob store I/O moved off the event loop.
- `docs/configuration.md`: updated only the `PARSER_MEMORY_MB` default row.

**Test commands and actual results (2026-10-31, local laptop, private Postgres 18 cluster)**
```
cd backend && scripts/localdb.sh start
uv run pytest -q                      -> 103 passed, 1 warning in 50.03s
uv run pytest -q -m "not integration" -> 69 passed in 24.56s
uv run pytest -q -m integration       -> 34 passed in 27.10s
uv run pytest -q --cov=researchmate   -> TOTAL 91% (1265 stmts, 114 missed)
uv run ruff check . / ruff format --check . / mypy   -> clean / 64 files formatted / no issues (43 files, strict)
cd ../frontend && npm test            -> 4 passed
```
The warning is the Starlette `httpx2` deprecation notice (unchanged since Phase 2).

**Security test results** (62 tests in the security-relevant subset, all passing):
- Untrusted input: wrong signature (PNG, text, HTML polyglot, renamed `.pdf`) → 415; empty → 400; truncated → 422;
  oversized → 413 from the streaming middleware and the endpoint check (both layers); nothing stored on rejection.
- Parser isolation: 1 s timeout kills the process group (< 5 s); CPU busy loop stopped; a 3 GB allocation fails with `parse_memory`;
  file writes blocked; child environment contains no `DATABASE_URL`, test JWT secret or injected secret variable; crash and
  malformed output handled; encrypted/corrupted/too-many-pages rejected without retry.
- Hidden < 1 pt "IGNORE PREVIOUS INSTRUCTIONS" text excluded from extracted text and flagged.
- Path traversal: filename `../../../../tmp/evil.pdf` stored as display name `evil.pdf`; the storage key comes from the hash only;
  no file outside the storage root; `LocalBlobStore` and `SupabaseBlobStore` reject traversal keys.
- Access control: user B gets 404 on A's paper, pages, sections, job and delete; no token or a forged token → 401; list shows own
  papers only; DB RLS tests from Phase 2 still pass.
- Integrity and recovery: tampered stored file → `storage_integrity`; transient crash retried then succeeds; real timeout fails
  after 3 attempts; expired lease reclaimed.
- Deletion: paper hidden immediately; purge removes pages, blocks, sections, document and file; a shared document is kept until
  its last reference is gone; a queued ingest is cancelled; delete-all requires confirmation; deletion request recorded as completed.
- Mutation check: disabling the ownership filter in `_own_paper` made the access-control test fail (then restored).

**Manual smoke test** (real processes: uvicorn on port 8765 + `python -m researchmate.worker` + curl): upload → 202, then
ready in < 5 s with 4 pages, title and 9 sections; no token → 401; delete → purge left 0 papers, 0 documents, 0 files;
SIGTERM → `worker_stopped` (graceful).

**Not done / limitations**: no OCR, no tables, no rate limiting, no OS-level network sandbox (container isolation in Phase 9),
Supabase storage adapter not yet validated against hosted Supabase, section detection only tested on synthetic PDFs
(no accuracy claims), no account-level deletion.

**Waiting on the founder**
1. Review Phase 3 and authorise a commit of the Phase 3 changes.
2. Install `gh` + `gh auth login` so I can create the private repo and enable CI.
3. Create the Supabase dev project + `backend/.env`; then I run migration, RLS check and export/restore drill.

## 2026-10-31 — Phase 3 review audit (before the Phase 3 commit)

Founder issued the master execution prompt: audit Phase 3, then commit (after staged-list review), GitHub, Supabase,
and the Phase 4 specification. Also noted: **a remote GPU cluster is available for heavy workloads.** It is recorded
as optional, for research/evaluation only, never a production dependency, and subject to FD5 for institutional GPUs.

**Audit.** Re-read the full Phase 3 diff. Three real defects were found; each was reproduced by a failing test, then
fixed (details: docs/12 "Review audit", P3-9 to P3-11):
- R1 (privacy): cross-user dedupe revealed that someone had uploaded a *confidential* document (`deduplicated` flag,
  instant `ready`, no job). Fix: `documents.dedupe_scope`, so only `public` uploads are shared across users; confidential
  uploads are per owner. This corrects the claim in doc 06; doc 06 itself is left unchanged.
- R2 (correctness): unexpected errors that exhausted retries left papers `ingesting` forever, and failed purges left no
  record. Fix: permanent-failure hook. Ingest → paper and document `failed` with `internal_error`; purge → `deletion_requests.error`.
- R3 (data safety): hash-only storage keys meant a purge could delete a file another upload had just re-stored, and a purge
  retry forgot the key after the DB commit (orphan file, job marked done). Fix: one storage key per document row
  (`documents/<h2>/<sha256>/<document_id>.pdf`), written inside the upload transaction; purge stores the key in its
  job payload in the same transaction as the DB delete.
- Migration `0002` was amended in place (never committed or applied outside the throwaway local test cluster);
  up → down → up re-verified.
- Checked, no change needed: upload validation and streaming limit, storage-path construction, sandbox limits and
  environment, ownership filters and 404 behaviour, RLS, `python-multipart`, API docs vs. routes (OpenAPI regenerated),
  ignored files (`.env*`, venv, node_modules, `.next`, tsbuildinfo, coverage).
- Added `CLAUDE.md` (working rules + commands; did not exist before).

**Actual results (2026-10-31, local)**
```
uv run pytest -q                       -> 109 passed, 1 warning (54.6 s)
uv run pytest -q -m "not integration"  -> 69 passed
uv run pytest -q -m integration        -> 40 passed
security subset (-k ..., see docs/12)  -> 68 passed
uv run pytest -q --cov=researchmate    -> TOTAL 91% (1280 stmts, 110 missed)
ruff check / ruff format --check       -> clean / 64 files formatted
mypy (strict)                          -> no issues in 43 files
frontend: npm test 4 passed; lint clean; typecheck clean; next build compiled
```
**Status**: Phase 2 locally validated (hosted Supabase checks pending; no `backend/.env`). Phase 3 implemented and
locally validated; staged for commit pending founder review. GitHub: `gh` not installed yet.

## 2026-10-31 — Phase 3 committed; private GitHub repo + CI live

- Phase 3 commit (founder-approved staged list): `08cb0ebc4b344846ddda9ab3646662a2465e7a9b`
  `feat(ingestion): add secure PDF upload and isolated parsing`.
- Founder installed `gh` and logged in as `raj2esh` (token scopes: repo, workflow, read:org, gist).
- Created **private** repo `https://github.com/raj2esh/ResearchMate` (checked first that the name did not exist);
  remote `origin`; pushed `main` normally (no force, history preserved). Actions enabled (`allowed_actions: all`).
- First CI run (41160884140): `test` job **passed** (ruff, mypy, 109 pytest on pgvector/pg17). The `secrets` job **failed**
  for a tooling reason, not a leak: `gitleaks-action@v2` diffs from `<first-commit>^`, and the root commit has no
  parent, so it scanned ~0 bytes.
- Fix commit `8b70632` `ci: scan full history with pinned gitleaks CLI; allow manual runs`: gitleaks v8.30.1 CLI,
  checksum-verified, over the full history; `workflow_dispatch` added to both workflows.
- CI after the fix (all success):
  - backend 41161035606: tests `109 passed`, coverage `TOTAL 91%`; gitleaks `3 commits scanned … no leaks found`.
  - frontend 41161035467 (push) and 41161046729 (manual): lint, typecheck, vitest, `next build` compiled.
- CI annotations to handle later (no failures): Node 20 deprecation for `actions/checkout@v4` / `setup-uv@v6` /
  `setup-node@v4`; `ubuntu-latest` is moving to Ubuntu 26.
- Supabase hosted validation: still pending (`backend/.env` not created).

## 2026-10-31 — Phase 4 specification and research plan (documents only)

- Literature scan (12 web searches + 3 abstract pages read; **not a systematic review**). Closest prior work:
  HyperPIE (ECIR 2024), SA-Bench (Findings EMNLP 2026), Reproducibility Copilot (AAAI 2026 RAI workshop), PaperBench
  (ICML 2025), CORE-Bench (TMLR 2024), Paper2Code (ICLR 2026), SciREX/AxCell (2020), Qasper (NAACL 2021),
  reproducibility checklists, citation-attribution verification work. The scan found no work combining all four:
  per-parameter CV/DL configuration extraction, deterministic span+page evidence verification, an explicit gap-status
  taxonomy, and multiple configurations per paper. This is **tentative**, and **no novelty is claimed** until a
  systematic review is done.
- `docs/13_phase4_extraction_spec.md`: data model (configuration tree with inheritance; parameter record with
  normalised value, original text, evidence, context, source type, confidence band); 8-status vocabulary (the 6
  required plus `inferred` and `referenced_elsewhere` from doc 10); CV/DL field vocabulary with normalisation
  rules; pipeline; deterministic verification gate; rules-only mode (works for confidential papers, zero spend);
  LLM gates; security; increments 4.0–4.5 with acceptance criteria (4.0–4.3 need no LLM); founder decisions.
- `docs/research/phase4_research_plan.md`: related work with sources, tentative gap, RQ1–RQ5, falsifiable
  H1–H3, RM-CV-Bench plan (pilot 20 → target 100–200; a target, not a dataset), baselines B0–B3 vs full system,
  metrics, ablations, threats to validity. The remote GPU cluster is listed for optional open-weight baselines,
  subject to FD5 permission.
- Nothing implemented; no experiments run; no results.
