# 11 — Phase 2 Plan: Repository and Environment Setup

Status: **PLAN — awaiting founder approval. Nothing below has been executed except the items marked ✅ (pre-checks).**
Date: 2026-10-31.

## 0. Pre-checks (done 2026-10-31)

| Check | Result |
|---|---|
| ✅ OS | Ubuntu 26.04.1 LTS, x86_64, 8 cores |
| ✅ RAM | 7.1 GiB total, ~1.8 GiB available at check time (Brave ≈ 2.5 GiB, two Claude sessions ≈ 0.7 GiB); swap 4 GiB with 2 GiB used. **RAM is the binding constraint.** |
| ✅ Disk | 51 GB free on `/` — sufficient (Phase 2 total footprint estimate < 2 GB incl. node_modules). |
| ✅ GPU | none; not needed. |
| ✅ Python | system 3.14.4 only; **no `python3.12` apt package on Ubuntu 26.04**. |
| ✅ uv | **installed** v0.13.6 to `~/.local/bin` (already on PATH; shell rc files not modified). |
| ✅ Python 3.12 feasibility | `uv python list` offers `cpython-3.12.16` (managed build, no root needed) → feasible. Not yet downloaded. |
| ✅ Node / npm | Node v20.20.2 (via nvm), npm 10.8.2, corepack 0.34.6. Sufficient for Next.js (requires Node ≥ 20.9). |
| ✅ Local Postgres option | apt offers `postgresql-18` + `postgresql-18-pgvector` (~21 MB + deps). Needs sudo (you run it). No Docker needed. |
| ✅ Network | astral.sh and github.com reachable. |
| Docker | not installed — **will not be installed** (not needed). |

## 1. Goals and exit criteria

Phase 2 ends when:
1. Git repo initialised with the structure from doc 05 (empty modules + placeholders, no features).
2. Backend: Python 3.12 venv via uv; FastAPI app with `GET /v1/health` and `/v1/health/ready`; typed settings;
   first Alembic migration containing the full schema (doc 03 + doc 10 §3) with RLS policies.
3. Local tests run with **no hosted DB and no network**: unit tests (no DB) and integration tests against
   local Postgres + pgvector.
4. Supabase dev project configured (by you, following `docs/supabase_setup.md`); migration applied there; health check
   green against it.
5. Frontend skeleton only: Next.js + TypeScript app that builds and shows a placeholder page — **no features**.
6. CI workflows (GitHub Actions) run lint, type-check, tests, build.
7. Documentation: configuration reference, Supabase setup, data export & recovery, provider-policy template,
   updated README "Getting started".
8. App is deployable (health endpoint) — actual deploy is Phase 9; Dockerfile written but **not built locally**.

## 2. Work breakdown (execution order)

### Step 2.1 — Repository bootstrap
- `git init` in `~/ResearchMate`; `.gitignore` (venvs, node_modules, `.env*` except `.env.example`, `*.pdf`
  outside `backend/tests/fixtures/pdfs/public/`, `research/eval/runs/`, `.pytest_cache`).
- `.editorconfig`, `pre-commit` config: ruff, ruff-format, end-of-file, **gitleaks** (secret scan).
- Directory skeleton from doc 05. Existing `docs/00–11`, `README.md`, `PROGRESS.md` kept as-is.
- Ask before creating any GitHub remote (outward-facing).

### Step 2.2 — Python environment (lightweight only)
- `uv python install 3.12` (~60–80 MB), `backend/pyproject.toml` with `requires-python = ">=3.12,<3.13"`, `uv.lock` committed.
- Runtime deps (all CPU, no ML frameworks): `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`,
  `sqlalchemy[asyncio]`, `asyncpg`, `alembic`, `pgvector` (python client), `pymupdf`, `httpx`, `pyjwt[crypto]`, `structlog`.
- Dev deps: `pytest`, `pytest-asyncio`, `pytest-cov`, `hypothesis`, `ruff`, `mypy`, `respx` (HTTP mocking).
- **Not installed**: torch, transformers, sentence-transformers, vLLM, any GPU/ML package, Docker, Supabase CLI local stack (needs Docker).
- Versions pinned via the lockfile; exact versions recorded in PROGRESS.md after install.

### Step 2.3 — Backend skeleton
- `src/researchmate/config.py` (see §3), `api/main.py` (app factory, RFC 9457 error handler, request-ID middleware,
  CORS from config), `api/routers/health.py`, `db/session.py` (async engine), `providers/base.py` + `providers/fake.py`
  interfaces only (no paid adapters yet), `storage/base.py` + `storage/local.py`.
- Auth dependency: verifies Supabase JWT via JWKS (asymmetric signing keys) **or** a local test signing key in
  `ENVIRONMENT=test`; no endpoints beyond health use it yet, but it is unit-tested.

### Step 2.4 — Database migration
- Alembic `0001_initial`: schema from doc 03 + doc 10 §3 additions; `create extension vector`; indexes; RLS enabled on
  all user-owned tables with `user_id = auth.uid()` policies; shared tables (`documents`, `chunks`, caches, ledger)
  have RLS enabled with **no** client policies (service role only).
- **Local auth shim** migration branch for non-Supabase Postgres: creates schema `auth`, table `auth.users(id uuid)`,
  and `auth.uid()` reading `current_setting('request.jwt.claim.sub')` — mirrors Supabase so RLS policies are
  testable locally. Applied only when `DB_TARGET=local`.
- Tests: migration up/down on local DB; RLS test (user A cannot select user B's paper when connected as the
  `authenticated` role with B's claim).

### Step 2.5 — Local testing setup (§4)

### Step 2.6 — Supabase dev project (you do the account steps; I prepare the doc + config)
`docs/supabase_setup.md` will cover:
1. Create a free project `researchmate-dev` (region near you, e.g. Mumbai `ap-south-1`); strong DB password stored
   in a password manager, not in the repo.
2. Enable the `vector` extension; apply migrations with `alembic upgrade head` using the **direct/session-pooler**
   connection string (env only).
3. Auth: email (magic link/password) provider; Site URL `http://localhost:3000`; redirect URLs for local dev.
4. Storage: private bucket `papers` (no public access); size limit 50 MB; access only via backend-signed URLs.
5. Keys: publishable/anon key → frontend env; **secret/service-role key → backend env only**; JWKS URL for JWT verification.
6. Verify RLS is enabled on every table (Supabase advisor + our SQL check script).
7. Notes on free-tier behaviour: projects pause after inactivity; no downloadable backups on the free plan →
   our own export procedure (below) is the backup.

`docs/data_export_recovery.md`:
- Export: `pg_dump --format=custom` of schema + data via the session pooler connection (needs `postgresql-client-18`,
  client version ≥ server version), plus a script that downloads the `papers` bucket via the Storage API.
  Recommended cadence: weekly during development and before every migration. Dumps stored encrypted outside the repo.
- Recovery: new Supabase project → enable extensions → `pg_restore` (or `alembic upgrade head` + data-only restore)
  → re-upload bucket → rotate keys → run RLS check + smoke test. A restore drill is done once in Phase 2 and logged.
- User-level data export (GDPR-style) endpoint is specified for Phase 9.

### Step 2.7 — Frontend skeleton (no features)
- `create-next-app` (TypeScript, App Router, ESLint), Vitest + Testing Library configured, one placeholder page
  and one smoke test; Supabase client wrapper reading only `NEXT_PUBLIC_*` env. No upload/QA/spec UI.
- Install with `npm` (no pnpm needed). Memory: `next build` can peak ~1–1.5 GB; run with Brave tabs reduced.

### Step 2.8 — CI
- `.github/workflows/backend.yml`: uv setup, ruff, mypy, pytest with service `pgvector/pgvector:pg17`
  (matches Supabase's Postgres major more closely than local 18; local 18 vs CI 17 difference noted, migrations
  must avoid PG18-only features).
- `.github/workflows/frontend.yml`: npm ci, lint, typecheck, vitest, build.
- Workflows are committed but only run once you create/push a GitHub repo (your decision).

### Step 2.9 — Documentation
`docs/configuration.md`, `docs/supabase_setup.md`, `docs/data_export_recovery.md`, `docs/provider_policies.md`
(template — filled from providers' current published policies with links and check dates, not from memory),
`docs/privacy_disclosure_draft.md` (consent text for FD4), README "Getting started", PROGRESS.md entry with versions
and test output **copied from real runs**.

## 3. Environment-variable handling

- Single source: `pydantic-settings` `Settings` class; values from process env, optionally `.env` in dev.
  `.env` is git-ignored; `.env.example` lists every variable with a comment, no real values.
- Secrets typed as `SecretStr` (never logged/printed); startup logs only which variables are set.
- `ENVIRONMENT = test | dev | prod` with validation rules:
  - `test`: external LLM calls forbidden (fake provider only), DB must be local, no Supabase secret key allowed.
  - `prod`: refuses to start if required secrets missing, `DEBUG` true, or CORS is `*`.
- Frontend: only `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` (publishable key), `NEXT_PUBLIC_API_BASE_URL`.
  A CI check fails if any `NEXT_PUBLIC_*` variable name contains `SECRET`, `SERVICE`, or a provider key name.
- gitleaks pre-commit + CI scan.

Initial variable set (documented fully in `docs/configuration.md`):

| Variable | Used by | Notes |
|---|---|---|
| `ENVIRONMENT` | backend | test/dev/prod |
| `DATABASE_URL` | backend | asyncpg URL; local or Supabase pooler |
| `DB_TARGET` | backend/migrations | `local` (auth shim) or `supabase` |
| `SUPABASE_URL` | backend | project URL |
| `SUPABASE_JWKS_URL` | backend | JWT verification |
| `SUPABASE_SECRET_KEY` | backend only | service-role/secret key; storage + admin |
| `STORAGE_BACKEND` | backend | `local` (tests) / `supabase` |
| `LOCAL_STORAGE_DIR` | backend | for `local` |
| `EXTERNAL_LLM_ENABLED` | backend | default `false` |
| `LLM_ROLE_QA`, `LLM_ROLE_EXTRACT_CHEAP`, `LLM_ROLE_EXTRACT_STRONG`, `EMBEDDING_MODEL` | backend | `provider:model` strings (Phase 4+) |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENAI_COMPATIBLE_BASE_URL/_API_KEY` | backend | optional; Phase 4+ |
| `GLOBAL_DAILY_SPEND_LIMIT_USD`, `GLOBAL_MONTHLY_SPEND_LIMIT_USD` | backend | required when `EXTERNAL_LLM_ENABLED=true` |
| `MAX_UPLOAD_MB`, `MAX_PAGES`, `PARSER_TIMEOUT_S`, `PARSER_MEMORY_MB` | backend/worker | limits |
| `CORS_ORIGINS` | backend | explicit list |
| `NEXT_PUBLIC_*` (3 above) | frontend | public only |

## 4. Local testing strategy (no production DB, low RAM)

| Tier | Needs | Command | When |
|---|---|---|---|
| Unit | nothing (no DB, no network) | `uv run pytest -m "not integration"` | every change |
| Integration | local Postgres 18 + pgvector, DB `researchmate_test` with auth shim, `STORAGE_BACKEND=local`, fake provider, local JWT key | `uv run pytest -m integration` | before commit |
| Supabase smoke | dev project, real keys in `.env` | `uv run pytest -m supabase` (opt-in) | after migrations |
| CI | GitHub Actions service container | automatic | on push |

- Local Postgres install (**you run, needs sudo**):
  `sudo apt install postgresql-18 postgresql-18-pgvector postgresql-client-18`
  then create role/DB via a provided script. To save RAM: `sudo systemctl disable --now postgresql` and start it
  only for integration runs (idle Postgres ≈ 50–100 MB).
- Each integration test runs inside a transaction rolled back at the end; the test DB is recreated by a fixture
  script, never touching Supabase.
- External network blocked in tests (`respx`/socket guard); any attempt to call a real provider fails the test.
- Results reporting: PROGRESS.md gets the real pytest summary line; skipped tiers are stated as skipped.

## 5. Constraints honoured

- No Docker, no heavy ML packages, no GPU work, no commercial use of institutional GPUs (FD5).
- No frontend feature work. No GitHub remote / deploy without asking.
- Phase 1 docs 00–09 not modified; new info goes to docs 10+ and PROGRESS.md.

## 6. Needs from you to execute

1. Approve this plan (or edits).
2. Run the one `sudo apt install …` line above (or tell me to use only CI for integration tests).
3. Create the Supabase dev project when we reach step 2.6 and paste keys into `backend/.env` yourself
   (I will not ask you to paste secrets into chat).
4. Later: decide whether to create a private GitHub repo.

Estimated effort: 1–2 working sessions. Estimated local disk: Python 3.12 + venv ≈ 300 MB, node_modules ≈ 400–600 MB.
