# Supabase Development Project Setup

For the **dev** project only (FD2). Steps marked **[you]** need your Supabase account; never paste keys into
chat or commit them. Supabase's dashboard labels change over time: if a name below differs, follow the current
Supabase docs and note the difference in PROGRESS.md.

## 1. Create the project [you]
1. Sign in at supabase.com → New project → name `researchmate-dev`, free plan.
2. Region: closest to you and to the future API host (e.g. Mumbai / `ap-south-1`).
3. Generate a strong database password; store it in a password manager.

## 2. Collect connection values [you]
Put these in `backend/.env` (git-ignored):

| Dashboard location | Variable |
|---|---|
| Project URL | `SUPABASE_URL`, and `SUPABASE_JWKS_URL=<url>/auth/v1/.well-known/jwks.json` |
| API keys → secret key (or legacy `service_role`) | `SUPABASE_SECRET_KEY` (backend only) |
| API keys → publishable key (or legacy `anon`) | `frontend/.env.local` → `NEXT_PUBLIC_SUPABASE_ANON_KEY` |
| Connect → **Session pooler** connection string | `DATABASE_URL` (use the session pooler: it works over IPv4 and supports the prepared statements asyncpg uses; avoid the transaction pooler) |

Also set `ENVIRONMENT=dev`, `DB_TARGET=supabase`, `STORAGE_BACKEND=supabase`, `EXTERNAL_LLM_ENABLED=false`.

## 3. Apply the schema
```bash
cd backend
set -a; source .env; set +a
uv run alembic upgrade head            # DB_TARGET=supabase → no auth shim, Supabase's own auth/roles are used
```
The migration enables `vector` and `pg_trgm`, creates all tables, enables RLS on every table, and adds
read-only owner policies. Then verify:
```sql
-- must return zero rows
select tablename from pg_tables where schemaname = 'public' and not rowsecurity;
```
Also open Dashboard → Advisors → Security and resolve any warnings.

## 4. Auth [you]
- Authentication → Providers: enable Email (magic link and/or password). Keep "Confirm email" on.
- URL configuration: Site URL `http://localhost:3000`; redirect URL `http://localhost:3000/**`.
- JWT signing keys: prefer asymmetric signing keys (the backend verifies via JWKS). If the project still uses the
  legacy shared secret, tell me. The backend then needs a small change to verify HS256 for that project.

## 5. Storage [you]
- Create bucket `papers`, **private** (public access off), file size limit 50 MB, allowed MIME `application/pdf`.
- Do not add storage policies for clients: the backend uses the secret key and issues short-lived signed URLs.
- Bucket `exports`, private, same rules.

## 6. Smoke check
```bash
cd backend && set -a; source .env; set +a
uv run uvicorn researchmate.api.main:app --port 8000 &
curl -s localhost:8000/v1/health/ready     # expect database ok, pgvector ok, external_llm disabled
```

## 7. Free-plan behaviour to keep in mind
- Inactive free projects are paused; resume from the dashboard.
- Free-plan resource and backup limits change. Check the current Supabase pricing page. Our own export procedure
  (`docs/data_export_recovery.md`) is the backup of record for dev.

## 8. Rules
- The secret/service-role key exists only in `backend/.env` and the backend host's secret store.
- The frontend only gets the publishable key. RLS is the protection for anything reachable with it.
- Tests never use this project (enforced: `ENVIRONMENT=test` rejects `DB_TARGET=supabase` and the secret key).
