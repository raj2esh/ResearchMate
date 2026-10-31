# 06 — Security Considerations

Status: **draft for review**.

## Secrets and configuration
- All secrets come from environment variables via `pydantic-settings`; `.env` files are git-ignored;
  `.env.example` lists names only. A pre-commit secret scanner (e.g. gitleaks) runs locally and in CI.
- Separate keys per environment (dev/staging/prod). Supabase **service-role key only on the backend**;
  the frontend gets the anon key only.
- Provider API keys have spend limits set in each provider console where available.
- Remote-GPU endpoint (vLLM) is reached only through an SSH tunnel and protected with its own API key; no
  server passwords in the repo or docs (use SSH keys).

## Authentication and authorisation
- Supabase Auth issues JWTs; FastAPI verifies signature (JWKS), `exp`, `aud`, `iss` on every request.
- Ownership checked in every query (`papers.user_id = current_user`), plus Postgres RLS as a second layer.
- Shared derived data (`documents`, `chunks`) is never exposed directly; access only via an owned paper.
  Content-hash dedupe does not leak existence: a cache hit requires already having the identical bytes,
  and the API response does not reveal other owners.

## Untrusted PDF input
- Validate magic bytes, size (≤ 50 MB), page count (≤ 100), reject encrypted PDFs.
- Parse in a **separate subprocess** with CPU-time and memory limits and a wall-clock timeout (protects
  against malformed/zip-bomb-like PDFs and parser CVEs); keep PyMuPDF updated.
- Never execute embedded JavaScript/attachments; ignore links and embedded files.
- Store originals in private buckets; serve via short-lived signed URLs.

## LLM-specific risks
- **Prompt injection** (hidden white text in a PDF saying "ignore instructions…"): paper text is put in
  clearly delimited data blocks; the system prompt says it is untrusted data; models get **no tools** and
  must return schema-validated JSON; the deterministic verifier rejects values not present in the paper,
  which also limits injection impact. Hidden/tiny/white text can be detected from span colour/size and
  excluded or flagged.
- **Data sent to providers**: disclose in the privacy policy; prefer providers/settings with zero or limited
  data retention; allow per-workspace provider choice later.
- Output rendering: Markdown from models is sanitised in the frontend (no raw HTML).

## Web/API hygiene
- HTTPS only, HSTS, strict CORS (frontend origin only), secure cookies handled by Supabase.
- Rate limiting per user and IP on upload and LLM endpoints; request body size limits.
- Input validation via Pydantic everywhere; parameterised SQL only (SQLAlchemy).
- Structured logs without paper content or tokens; request IDs for tracing.
- Dependency scanning (pip-audit, npm audit / Dependabot).

## Data lifecycle and compliance
- User can delete a paper and their account; purge job removes files, rows and caches tied to them.
- Backups via Supabase; documented retention.
- Billing (Phase 9): Stripe webhooks verified by signature; no card data touches our servers.
- Copyright: users upload papers they have access to; papers are private, not redistributed. Test fixtures
  use only synthetic or openly licensed (e.g. CC-BY arXiv) papers.

## Institutional resources
- Confirm the institute permits using shared GPU servers for a commercial product's development; keep such
  use to research/evaluation and never route production user data through shared machines.
