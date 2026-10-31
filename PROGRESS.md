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
