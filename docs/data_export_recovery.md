# Data Export and Recovery (Supabase dev project)

Status: procedure written in Phase 2; **restore drill not yet performed** (needs the Supabase project). Record the
drill result in PROGRESS.md when done.

## What must be recoverable
1. Application schema + data in `public` (our tables).
2. User identities in `auth.users` (managed by Supabase).
3. Files in storage buckets `papers` and `exports`.
Migrations (`backend/alembic`) in git can rebuild the schema on their own; data needs the dumps.

## Export (weekly in development, and before every migration)
Requires `pg_dump` with client version ≥ server version (`postgresql-client-18` is installed on the laptop).

```bash
cd backend && set -a; source .env; set +a
STAMP=$(date -u +%Y%m%dT%H%MZ)
OUT=~/researchmate-backups/$STAMP && mkdir -p "$OUT" && chmod 700 "$OUT"
pg_dump "$DATABASE_URL" --format=custom --no-owner --no-privileges --schema=public -f "$OUT/public.dump"
pg_dump "$DATABASE_URL" --format=custom --data-only --table=auth.users -f "$OUT/auth_users.dump"
sha256sum "$OUT"/*.dump > "$OUT/SHA256SUMS"
```
Storage export: a `scripts/export_storage.py` script (planned for Phase 3, when files are first stored) will
download both buckets through the Storage API into `$OUT/storage/`.

Keep backups **outside the repo**, encrypted at rest (e.g. `gpg --symmetric` or an encrypted disk), and keep
the last 4 weekly sets. Backups contain user data: same confidentiality as production.

## Recovery
1. Create a new Supabase project (see `supabase_setup.md` §1–2); enable Auth/Storage settings as before.
2. Restore identities first (FKs reference `auth.users`):
   `pg_restore --data-only --no-owner -d "$NEW_DATABASE_URL" auth_users.dump`
3. Restore the application data:
   `pg_restore --no-owner --no-privileges -d "$NEW_DATABASE_URL" public.dump`
   (Alternative: `alembic upgrade head`, then a data-only restore of `public.dump`.)
4. Re-upload storage buckets.
5. Rotate keys: update `backend/.env` and `frontend/.env.local` with the new project's keys.
6. Verify: RLS check query returns zero rows; `/v1/health/ready` is OK; row counts match the export log.

## User-level export / deletion
- Paper/account deletion and purge follow `docs/10` §C (implemented with the paper features in Phase 3+).
- A per-user data export endpoint (spec, QA, overrides as JSON) is scheduled for Phase 9.
- Deleted data can survive in backups until they rotate out (≤ 4 weeks with the policy above). The privacy policy must say so.
