# 00 — Development Environment Report

Inspected: 2026-10-31, on the local machine (`raj-VivoBook-ASUSLaptop-X430FA-S430FA`).

| Item | Found | Consequence for ResearchMate |
|---|---|---|
| OS | Ubuntu, Linux 7.0.0-42, x86_64 | Fine. |
| CPU / RAM | 8 cores / 7.1 GiB RAM (≈0.7 GiB free at inspection time) | Tight. Do not run Postgres + Next.js dev + API + worker + browser locally at once if avoidable. Prefer hosted Postgres for dev. |
| Disk | 51 GB free | Fine. |
| GPU | none (`nvidia-smi` absent) | Matches the requirement: everything must run on CPU, LLMs via external APIs. |
| Python | system 3.14.4 only | Too new for a safe pin: some binary wheels (asyncpg, PyMuPDF, pgvector clients) may lag. **Use Python 3.12 in a project venv** (install `uv`, then `uv python install 3.12`). |
| Node / npm | v20.20.2 / 10.8.2 | OK for Next.js. pnpm not installed (optional; `corepack enable` provides it). |
| git | 2.53.0 | OK. |
| Docker | **not installed** | No local Postgres containers, no testcontainers. Options in §Decision below. |
| PostgreSQL / psql | **not installed** | Same. |
| uv | not installed | Recommended for Python version + dependency management. |

Related existing code: `~/research_copilot.py` (+ GUI) — a single-file, local, Ollama-based paper helper
(arXiv/OpenAlex search, PyMuPDF text extraction). ResearchMate does **not** reuse it directly (it depends
on a local LLM, which the requirements exclude), but its PyMuPDF and search code can be a reference.

## Decision needed in Phase 2 (recommendation first)

1. **Dev database: a free hosted Supabase project (recommended).** Supabase gives Postgres + pgvector +
   Auth + Storage, which matches the production stack, and uses no local RAM.
2. Native Postgres 16 + pgvector via apt. Works offline, but costs RAM and duplicates what Supabase gives.
3. Install Docker. Good for CI parity, but heaviest on this laptop.

CI (GitHub Actions) will use a `pgvector/pgvector` service container regardless of the local choice, so
integration tests run against real Postgres there.
