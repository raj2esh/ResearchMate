# 03 — Database Schema (PostgreSQL + pgvector)

Status: **draft for review**. Managed with Alembic migrations in Phase 2+. Supabase `auth.users` owns identities;
our tables reference `auth.users(id)`. Row Level Security (RLS) is enabled on user-owned tables as defence in
depth; the API also enforces ownership in every query.

## Entity overview

```
auth.users ─1:1─ profiles ─1:N─ papers ─N:1─ documents ─1:N─ pages ─1:N─ text_blocks
                                  │                      ├─1:N─ sections
                                  │                      ├─1:N─ doc_tables
                                  │                      └─1:N─ chunks (embedding, tsv)
                                  ├─1:N─ extraction_runs ─1:N─ extracted_fields ─1:N─ field_evidence
                                  │                                          └─1:N─ field_overrides
                                  ├─1:N─ issues (missing / ambiguous / contradictory)
                                  └─1:N─ qa_threads ─1:N─ qa_messages (citations jsonb)
jobs · llm_calls (cost ledger) · llm_cache · embedding_cache · model_prices · usage_quotas · gold_annotations
```

`documents` holds parsed content keyed by **file hash** (shared derived data, deduped);
`papers` is a user's private link to a document. A user can only reach a document through their own paper.

## DDL (initial migration draft)

```sql
create extension if not exists vector;
create extension if not exists pg_trgm;

-- users ------------------------------------------------------------------
create table profiles (
  user_id      uuid primary key references auth.users(id) on delete cascade,
  display_name text,
  plan         text not null default 'free',          -- free | pro | ...
  created_at   timestamptz not null default now()
);

-- parsed documents (deduped by content hash) -----------------------------
create table documents (
  id            uuid primary key default gen_random_uuid(),
  sha256        char(64) not null unique,
  storage_key   text not null,                        -- path in object storage
  page_count    int,
  title         text,
  parser        text not null,                        -- e.g. 'pymupdf'
  parser_version text not null,
  parse_status  text not null default 'pending',      -- pending|parsing|parsed|failed|needs_ocr
  parse_error   text,
  full_text     text,                                 -- normalised text; offsets refer to this
  created_at    timestamptz not null default now()
);

create table papers (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null references auth.users(id) on delete cascade,
  document_id  uuid not null references documents(id),
  filename     text not null,
  title        text,
  status       text not null default 'uploaded',      -- uploaded|ingesting|ready|extracting|failed
  created_at   timestamptz not null default now(),
  deleted_at   timestamptz
);
create index on papers (user_id, created_at desc);

create table pages (
  document_id uuid references documents(id) on delete cascade,
  page_no     int not null,                          -- 1-based
  width real, height real,
  char_start int not null, char_end int not null,   -- span in documents.full_text
  has_text_layer boolean not null,
  primary key (document_id, page_no)
);

create table sections (
  id          uuid primary key default gen_random_uuid(),
  document_id uuid not null references documents(id) on delete cascade,
  parent_id   uuid references sections(id),
  heading     text not null,
  number      text,                                  -- '3.2'
  level       int not null,
  kind        text,                                  -- abstract|method|experiments|impl_details|appendix|other
  page_start  int, page_end int,
  char_start  int not null, char_end int not null,
  ord         int not null
);

create table text_blocks (
  id          bigserial primary key,
  document_id uuid not null references documents(id) on delete cascade,
  page_no     int not null,
  bbox        real[4] not null,
  char_start  int not null, char_end int not null,
  block_type  text not null default 'text'           -- text|caption|footnote|header|footer
);
create index on text_blocks (document_id, char_start);

create table doc_tables (
  id          uuid primary key default gen_random_uuid(),
  document_id uuid not null references documents(id) on delete cascade,
  page_no     int not null,
  bbox        real[4],
  caption     text,
  label       text,                                  -- 'Table 3'
  cells       jsonb not null,                        -- [[cell,...],...]
  markdown    text not null
);

create table chunks (
  id          uuid primary key default gen_random_uuid(),
  document_id uuid not null references documents(id) on delete cascade,
  section_id  uuid references sections(id),
  table_id    uuid references doc_tables(id),
  ord         int not null,
  text        text not null,
  text_hash   char(64) not null,
  page_start  int not null, page_end int not null,
  char_start  int not null, char_end int not null,
  token_count int not null,
  tsv         tsvector generated always as (to_tsvector('english', text)) stored,
  embedding   vector(1536),                          -- dim fixed per embedding model; see note
  embedding_model text
);
create index on chunks using gin (tsv);
create index on chunks using hnsw (embedding vector_cosine_ops);
create index on chunks (document_id, ord);

-- extraction ---------------------------------------------------------------
create table extraction_runs (
  id             uuid primary key default gen_random_uuid(),
  paper_id       uuid not null references papers(id) on delete cascade,
  status         text not null default 'queued',     -- queued|running|done|failed
  schema_version text not null,
  prompt_version text not null,
  checklist_version text not null,
  models         jsonb not null,                     -- role -> model id actually used
  spec           jsonb,                              -- full ExperimentSpec snapshot
  cost_usd       numeric(10,5) not null default 0,
  started_at timestamptz, finished_at timestamptz, error text
);

create table extracted_fields (
  id           uuid primary key default gen_random_uuid(),
  run_id       uuid not null references extraction_runs(id) on delete cascade,
  experiment_key text not null,                      -- 'main', 'cityscapes', 'ablation_t3' ...
  field_path   text not null,                        -- 'training.optimizer.lr'
  value        jsonb,
  status       text not null check (status in
                ('stated','inferred','missing','ambiguous','contradictory','referenced_elsewhere')),
  note         text,
  confidence   real,
  extractor    text not null,                        -- rules|llm|reconciled
  unique (run_id, experiment_key, field_path)
);

create table field_evidence (
  id         bigserial primary key,
  field_id   uuid not null references extracted_fields(id) on delete cascade,
  chunk_id   uuid references chunks(id),
  page_no    int not null,
  quote      text not null,
  char_start int not null, char_end int not null,
  bbox       real[4],
  source     text not null,                          -- text|table|caption|footnote
  verified   boolean not null,
  match_score real not null
);

create table field_overrides (                       -- user corrections; never overwrite extractions
  id         uuid primary key default gen_random_uuid(),
  field_id   uuid not null references extracted_fields(id) on delete cascade,
  user_id    uuid not null references auth.users(id),
  value      jsonb,
  reason     text,
  created_at timestamptz not null default now()
);

create table issues (
  id          uuid primary key default gen_random_uuid(),
  run_id      uuid not null references extraction_runs(id) on delete cascade,
  field_path  text not null,
  experiment_key text not null,
  kind        text not null check (kind in ('missing','ambiguous','contradictory','referenced_elsewhere')),
  severity    text not null check (severity in ('blocker','major','minor')),
  message     text not null,
  author_question text                               -- suggested question to authors
);

-- QA ------------------------------------------------------------------------
create table qa_threads (
  id uuid primary key default gen_random_uuid(),
  paper_id uuid not null references papers(id) on delete cascade,
  created_at timestamptz not null default now()
);
create table qa_messages (
  id uuid primary key default gen_random_uuid(),
  thread_id uuid not null references qa_threads(id) on delete cascade,
  role text not null check (role in ('user','assistant')),
  content text not null,
  citations jsonb not null default '[]',            -- [{chunk_id,page,quote,verified}]
  answerable boolean,
  llm_call_id uuid,
  created_at timestamptz not null default now()
);

-- jobs ------------------------------------------------------------------------
create table jobs (
  id              uuid primary key default gen_random_uuid(),
  kind            text not null,                     -- ingest_paper|embed|extract|detect_gaps|export
  payload         jsonb not null,
  status          text not null default 'queued',    -- queued|running|done|failed|cancelled
  priority        int not null default 100,
  attempts        int not null default 0,
  max_attempts    int not null default 3,
  run_after       timestamptz not null default now(),
  locked_by       text, locked_until timestamptz,
  idempotency_key text unique,
  requires_gpu    boolean not null default false,    -- only for optional remote-GPU batch jobs
  error           text,
  created_at timestamptz not null default now(), finished_at timestamptz
);
create index on jobs (status, priority, run_after) where status = 'queued';

-- cost control ----------------------------------------------------------------
create table model_prices (
  provider text, model text,
  input_per_mtok numeric(10,4) not null, output_per_mtok numeric(10,4) not null,
  cached_input_per_mtok numeric(10,4),
  valid_from timestamptz not null default now(),
  primary key (provider, model, valid_from)
);

create table llm_calls (                              -- append-only ledger
  id uuid primary key default gen_random_uuid(),
  user_id uuid references auth.users(id),
  paper_id uuid references papers(id) on delete set null,
  role text not null, provider text not null, model text not null,
  prompt_version text not null,
  input_tokens int not null, output_tokens int not null, cached_tokens int not null default 0,
  cost_usd numeric(10,6) not null,
  latency_ms int not null,
  cache_hit boolean not null,
  status text not null,                               -- ok|error|budget_blocked
  created_at timestamptz not null default now()
);
create index on llm_calls (user_id, created_at);

create table llm_cache (
  key        char(64) primary key,                    -- sha256(provider|model|prompt_version|schema|inputs)
  response   jsonb not null,
  created_at timestamptz not null default now(),
  hits       int not null default 0
);

create table embedding_cache (
  model text, text_hash char(64), embedding vector, primary key (model, text_hash)
);

create table usage_quotas (
  user_id uuid primary key references auth.users(id) on delete cascade,
  period_start date not null,
  credits_limit int not null,
  credits_used  int not null default 0
);

-- research / evaluation --------------------------------------------------------
create table gold_annotations (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null references documents(id),
  experiment_key text not null,
  field_path text not null,
  value jsonb,
  status text not null,
  evidence jsonb not null default '[]',
  annotator text not null,
  created_at timestamptz not null default now()
);
```

## Notes

- **Embedding dimension**: pgvector needs a fixed dimension per column. If the embedding model changes, add a
  new column/table for the new dim and run a re-embed job; never mix models in one index.
- **Offsets**: all `char_start/char_end` refer to `documents.full_text` (normalised), and `text_blocks` maps
  offsets back to page bboxes for highlighting.
- **Deletion**: deleting a paper soft-deletes, then a job hard-deletes user data; a `documents` row (and its
  file) is removed when no paper references it.
- **RLS**: `papers`, `extraction_runs` (via paper), `qa_*`, `field_overrides`, `usage_quotas` get policies
  `user_id = auth.uid()`. Shared tables (`documents`, `chunks`, …) are not directly readable by clients;
  only the API (service role) reads them, after checking paper ownership.
