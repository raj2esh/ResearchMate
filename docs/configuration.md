# Configuration Reference

All configuration comes from environment variables. Templates: `backend/.env.example`, `frontend/.env.example`.
Real values go in git-ignored `.env` files (local) or the host's secret store (deployed). Never commit them.

## Backend (`researchmate.config.Settings`)

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `ENVIRONMENT` | yes | `dev` | `test` / `dev` / `prod`; enables the validation rules below |
| `DEBUG` | no | `false` | must be false in prod |
| `DATABASE_URL` | prod, integration tests | — | Postgres URL. Local: `backend/scripts/localdb.sh url`. Supabase: session-pooler string |
| `DB_TARGET` | no | `local` | `local` applies the auth shim + grants in migrations; `supabase` does not |
| `SUPABASE_URL` | prod | — | `https://<ref>.supabase.co` |
| `SUPABASE_JWKS_URL` | prod | — | `<SUPABASE_URL>/auth/v1/.well-known/jwks.json`, for JWT verification |
| `SUPABASE_JWT_AUDIENCE` | no | `authenticated` | expected `aud` claim |
| `SUPABASE_SECRET_KEY` | prod | — | secret / service-role key. **Backend only.** Forbidden in `test` |
| `TEST_JWT_SECRET` | tests | — | HS256 key for test tokens; **rejected outside `test`** |
| `STORAGE_BACKEND` | no | `local` | `local` / `supabase` |
| `LOCAL_STORAGE_DIR` | no | `./local_storage` | used by `local` (git-ignored) |
| `EXTERNAL_LLM_ENABLED` | no | `false` | global switch for sending text to external LLM APIs (FD4). Forbidden in `test` |
| `GLOBAL_DAILY_SPEND_LIMIT_USD` | when LLM enabled | — | global daily cap (addendum D) |
| `GLOBAL_MONTHLY_SPEND_LIMIT_USD` | when LLM enabled | — | global monthly cap |
| `LLM_ROLE_QA`, `LLM_ROLE_EXTRACT_CHEAP`, `LLM_ROLE_EXTRACT_STRONG` | Phase 4+ | — | `provider:model` per role |
| `EMBEDDING_MODEL` | Phase 4+ | — | `provider:model`; fixes the vector dimension |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY` | optional | — | provider keys |
| `OPENAI_COMPATIBLE_BASE_URL`, `OPENAI_COMPATIBLE_API_KEY` | optional | — | e.g. self-hosted vLLM over an SSH tunnel (research/eval only, FD5) |
| `MAX_UPLOAD_MB` / `MAX_PAGES` | no | 50 / 100 | upload limits |
| `PARSER_TIMEOUT_S` / `PARSER_MEMORY_MB` | no | 60 / 2048 | isolated parser limits. Memory is an address-space limit (`RLIMIT_AS`), minimum 1536. Changed from 1024 in Phase 3, see docs/12 P3-6 |
| `CORS_ORIGINS` | no | `["http://localhost:3000"]` | JSON list; `*` forbidden in prod |

Validation rules (enforced at startup, unit-tested in `tests/unit/test_config.py`):
- `test`: external LLM off, `DB_TARGET=local`, no Supabase secret key.
- non-`test`: `TEST_JWT_SECRET` must be unset.
- `EXTERNAL_LLM_ENABLED=true` requires both global spend limits.
- `prod`: requires DB/Supabase settings, `DEBUG=false`, no wildcard CORS.

Secrets are `SecretStr` and never logged; at startup only the *names* of configured variables are logged.

## Test-only variables

| Variable | Purpose |
|---|---|
| `TEST_DATABASE_URL` | override the test DB (default: the private cluster from `scripts/localdb.sh`) |
| `CI_EXTERNAL_DB` | `1` in CI: DB is a fresh service container, so no local reset |
| `RM_LOCALDB_DIR`, `RM_LOCALDB_PORT`, `PGBIN` | location/port/binaries of the local test cluster (defaults `~/.local/share/researchmate/pg18`, `54329`, `/usr/lib/postgresql/18/bin`) |

## Frontend (public, visible in the browser)

| Variable | Purpose |
|---|---|
| `NEXT_PUBLIC_SUPABASE_URL` | Supabase project URL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | publishable (anon) key — safe to expose; RLS protects data |
| `NEXT_PUBLIC_API_BASE_URL` | FastAPI base URL |

`src/lib/env.ts` refuses any `NEXT_PUBLIC_*` name containing SECRET/SERVICE/PRIVATE/API_KEY/PASSWORD.
