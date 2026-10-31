-- ResearchMate initial schema (docs/03 + docs/10 §3).
-- Client access model: the frontend may only READ its own rows through Supabase's Data API (RLS SELECT
-- policies below). All writes go through the backend. Shared/derived tables have RLS enabled and no client
-- policies, so the publishable/anon key can never read them.
-- Deferred to Phase 4: chunks.embedding vector(N) + HNSW index (N depends on the chosen embedding model).

create extension if not exists vector;
create extension if not exists pg_trgm;

-- users ---------------------------------------------------------------------------------------------
create table profiles (
  user_id      uuid primary key references auth.users(id) on delete cascade,
  display_name text,
  plan         text not null default 'free',
  external_llm_enabled boolean not null default false,
  created_at   timestamptz not null default now()
);

create table user_consents (
  id             uuid primary key default gen_random_uuid(),
  user_id        uuid not null references auth.users(id) on delete cascade,
  consent_type   text not null check (consent_type in ('external_llm_processing', 'terms', 'privacy')),
  policy_version text not null,
  granted_at     timestamptz not null default now(),
  revoked_at     timestamptz
);
create index on user_consents (user_id, consent_type);

-- documents (deduplicated by content hash) ---------------------------------------------------------
create table documents (
  id             uuid primary key default gen_random_uuid(),
  sha256         char(64) not null unique,
  storage_key    text not null,
  page_count     int,
  title          text,
  parser         text not null,
  parser_version text not null,
  parse_status   text not null default 'pending'
                 check (parse_status in ('pending', 'parsing', 'parsed', 'failed', 'needs_ocr')),
  parse_error    text,
  full_text      text,
  created_at     timestamptz not null default now()
);

create table papers (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null references auth.users(id) on delete cascade,
  document_id     uuid not null references documents(id),
  parent_paper_id uuid references papers(id) on delete cascade,   -- supplementary PDF -> main paper
  filename        text not null,
  title           text,
  classification  text not null check (classification in ('public', 'confidential')),
  external_llm_allowed boolean not null default false,
  status          text not null default 'uploaded'
                  check (status in ('uploaded', 'ingesting', 'ready', 'extracting', 'failed', 'deleting')),
  created_at      timestamptz not null default now(),
  deleted_at      timestamptz,
  constraint confidential_never_external check (not (classification = 'confidential' and external_llm_allowed))
);
create index on papers (user_id, created_at desc);
create index on papers (document_id);

create table pages (
  document_id    uuid not null references documents(id) on delete cascade,
  page_no        int not null,
  page_label     text,
  width          real,
  height         real,
  char_start     int not null,
  char_end       int not null,
  has_text_layer boolean not null,
  primary key (document_id, page_no)
);

create table sections (
  id          uuid primary key default gen_random_uuid(),
  document_id uuid not null references documents(id) on delete cascade,
  parent_id   uuid references sections(id) on delete cascade,
  heading     text not null,
  number      text,
  level       int not null,
  kind        text,
  page_start  int,
  page_end    int,
  char_start  int not null,
  char_end    int not null,
  ord         int not null
);
create index on sections (document_id, ord);

create table text_blocks (
  id          bigserial primary key,
  document_id uuid not null references documents(id) on delete cascade,
  page_no     int not null,
  bbox        real[] not null,
  char_start  int not null,
  char_end    int not null,
  block_type  text not null default 'text'
);
create index on text_blocks (document_id, char_start);

create table doc_tables (
  id          uuid primary key default gen_random_uuid(),
  document_id uuid not null references documents(id) on delete cascade,
  page_no     int not null,
  bbox        real[],
  caption     text,
  label       text,
  cells       jsonb not null,
  markdown    text not null
);
create index on doc_tables (document_id);

create table chunks (
  id          uuid primary key default gen_random_uuid(),
  document_id uuid not null references documents(id) on delete cascade,
  section_id  uuid references sections(id) on delete set null,
  table_id    uuid references doc_tables(id) on delete set null,
  ord         int not null,
  text        text not null,
  text_hash   char(64) not null,
  page_start  int not null,
  page_end    int not null,
  char_start  int not null,
  char_end    int not null,
  token_count int not null,
  tsv         tsvector generated always as (to_tsvector('english', text)) stored
);
create index on chunks using gin (tsv);
create index on chunks (document_id, ord);

-- extraction ----------------------------------------------------------------------------------------
create table extraction_runs (
  id                uuid primary key default gen_random_uuid(),
  paper_id          uuid not null references papers(id) on delete cascade,
  status            text not null default 'queued' check (status in ('queued', 'running', 'done', 'failed')),
  profile           text not null,
  schema_version    text not null,
  prompt_version    text not null,
  checklist_version text not null,
  models            jsonb not null default '{}',
  spec              jsonb,
  cost_usd          numeric(10, 5) not null default 0,
  started_at        timestamptz,
  finished_at       timestamptz,
  error             text
);
create index on extraction_runs (paper_id);

create table extracted_fields (
  id             uuid primary key default gen_random_uuid(),
  run_id         uuid not null references extraction_runs(id) on delete cascade,
  experiment_key text not null,
  context        jsonb not null,                 -- {"dataset": ..., "setting": ...}
  field_path     text not null,
  value          jsonb,
  status         text not null check (status in ('stated', 'inferred', 'missing', 'ambiguous', 'contradictory',
                                                 'in_supplementary', 'in_code', 'referenced_elsewhere')),
  note           text,
  confidence     real check (confidence is null or (confidence >= 0 and confidence <= 1)),
  searched       text[],
  extractor      text not null,
  unique (run_id, experiment_key, field_path)
);

create table field_evidence (
  id          bigserial primary key,
  field_id    uuid not null references extracted_fields(id) on delete cascade,
  document_id uuid not null references documents(id) on delete cascade,
  chunk_id    uuid references chunks(id) on delete set null,
  page_no     int not null,
  page_label  text,
  quote       text not null,
  char_start  int not null,
  char_end    int not null,
  bbox        real[],
  source      text not null check (source in ('text', 'table', 'caption', 'footnote', 'appendix')),
  verified    boolean not null,
  match_score real not null
);
create index on field_evidence (field_id);

create table field_overrides (
  id         uuid primary key default gen_random_uuid(),
  field_id   uuid not null references extracted_fields(id) on delete cascade,
  user_id    uuid not null references auth.users(id) on delete cascade,
  value      jsonb,
  reason     text,
  created_at timestamptz not null default now()
);

create table issues (
  id              uuid primary key default gen_random_uuid(),
  run_id          uuid not null references extraction_runs(id) on delete cascade,
  experiment_key  text not null,
  field_path      text not null,
  kind            text not null check (kind in ('missing', 'ambiguous', 'contradictory', 'in_supplementary',
                                                'in_code', 'referenced_elsewhere')),
  severity        text not null check (severity in ('blocker', 'major', 'minor')),
  message         text not null,
  author_question text
);
create index on issues (run_id);

-- QA ------------------------------------------------------------------------------------------------
create table qa_threads (
  id         uuid primary key default gen_random_uuid(),
  paper_id   uuid not null references papers(id) on delete cascade,
  created_at timestamptz not null default now()
);

create table qa_messages (
  id          uuid primary key default gen_random_uuid(),
  thread_id   uuid not null references qa_threads(id) on delete cascade,
  role        text not null check (role in ('user', 'assistant')),
  content     text not null,
  citations   jsonb not null default '[]',
  answerable  boolean,
  llm_call_id uuid,
  created_at  timestamptz not null default now()
);
create index on qa_messages (thread_id, created_at);

-- jobs ----------------------------------------------------------------------------------------------
create table jobs (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid references auth.users(id) on delete cascade,
  kind            text not null,
  payload         jsonb not null,
  status          text not null default 'queued'
                  check (status in ('queued', 'running', 'done', 'failed', 'cancelled')),
  priority        int not null default 100,
  attempts        int not null default 0,
  max_attempts    int not null default 3,
  run_after       timestamptz not null default now(),
  locked_by       text,
  locked_until    timestamptz,
  idempotency_key text unique,
  requires_gpu    boolean not null default false,
  error           text,
  created_at      timestamptz not null default now(),
  finished_at     timestamptz
);
create index jobs_queue_idx on jobs (priority, run_after) where status = 'queued';

create table deletion_requests (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null,                     -- no FK: must survive account deletion for audit
  scope        text not null check (scope in ('paper', 'all_papers', 'account')),
  paper_id     uuid,
  requested_at timestamptz not null default now(),
  completed_at timestamptz,
  error        text
);

-- cost control --------------------------------------------------------------------------------------
create table model_prices (
  provider              text not null,
  model                 text not null,
  input_per_mtok        numeric(10, 4) not null,
  output_per_mtok       numeric(10, 4) not null,
  cached_input_per_mtok numeric(10, 4),
  valid_from            timestamptz not null default now(),
  primary key (provider, model, valid_from)
);

create table llm_calls (
  id             uuid primary key default gen_random_uuid(),
  user_id        uuid references auth.users(id) on delete set null,
  paper_id       uuid references papers(id) on delete set null,
  role           text not null,
  provider       text not null,
  model          text not null,
  prompt_version text not null,
  input_tokens   int not null,
  output_tokens  int not null,
  cached_tokens  int not null default 0,
  cost_usd       numeric(12, 6) not null,
  latency_ms     int not null,
  cache_hit      boolean not null,
  status         text not null check (status in ('ok', 'error', 'budget_blocked')),
  created_at     timestamptz not null default now()
);
create index on llm_calls (user_id, created_at);
create index on llm_calls (created_at);

create table spend_counters (
  period_kind  text not null check (period_kind in ('day', 'month')),
  period_start date not null,
  reserved_usd numeric(12, 6) not null default 0 check (reserved_usd >= 0),
  settled_usd  numeric(12, 6) not null default 0 check (settled_usd >= 0),
  primary key (period_kind, period_start)
);

create table llm_cache (
  key        char(64) primary key,
  response   jsonb not null,
  created_at timestamptz not null default now(),
  hits       int not null default 0
);

create table embedding_cache (
  model     text not null,
  text_hash char(64) not null,
  embedding vector not null,
  primary key (model, text_hash)
);

create table usage_quotas (
  user_id       uuid primary key references auth.users(id) on delete cascade,
  period_start  date not null,
  credits_limit int not null,
  credits_used  int not null default 0 check (credits_used >= 0)
);

-- research / evaluation -----------------------------------------------------------------------------
create table gold_annotations (
  id             uuid primary key default gen_random_uuid(),
  document_id    uuid not null references documents(id) on delete cascade,
  benchmark_version text not null,
  experiment_key text not null,
  context        jsonb not null,
  field_path     text not null,
  value          jsonb,
  status         text not null,
  evidence       jsonb not null default '[]',
  annotator      text not null,
  created_at     timestamptz not null default now()
);

-- Row Level Security --------------------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array[
    'profiles', 'user_consents', 'documents', 'papers', 'pages', 'sections', 'text_blocks', 'doc_tables',
    'chunks', 'extraction_runs', 'extracted_fields', 'field_evidence', 'field_overrides', 'issues',
    'qa_threads', 'qa_messages', 'jobs', 'deletion_requests', 'model_prices', 'llm_calls', 'spend_counters',
    'llm_cache', 'embedding_cache', 'usage_quotas', 'gold_annotations', 'alembic_version'
  ] loop
    execute format('alter table %I enable row level security', t);
  end loop;
end
$$;

-- read-only policies for the owner; no client INSERT/UPDATE/DELETE policies exist
create policy own_profile on profiles for select to authenticated using (user_id = auth.uid());
create policy own_consents on user_consents for select to authenticated using (user_id = auth.uid());
create policy own_papers on papers for select to authenticated
  using (user_id = auth.uid() and deleted_at is null);
create policy own_runs on extraction_runs for select to authenticated
  using (exists (select 1 from papers p where p.id = paper_id and p.user_id = auth.uid() and p.deleted_at is null));
create policy own_fields on extracted_fields for select to authenticated
  using (exists (select 1 from extraction_runs r join papers p on p.id = r.paper_id
                 where r.id = run_id and p.user_id = auth.uid() and p.deleted_at is null));
create policy own_evidence on field_evidence for select to authenticated
  using (exists (select 1 from extracted_fields f join extraction_runs r on r.id = f.run_id
                 join papers p on p.id = r.paper_id
                 where f.id = field_id and p.user_id = auth.uid() and p.deleted_at is null));
create policy own_overrides on field_overrides for select to authenticated using (user_id = auth.uid());
create policy own_issues on issues for select to authenticated
  using (exists (select 1 from extraction_runs r join papers p on p.id = r.paper_id
                 where r.id = run_id and p.user_id = auth.uid() and p.deleted_at is null));
create policy own_threads on qa_threads for select to authenticated
  using (exists (select 1 from papers p where p.id = paper_id and p.user_id = auth.uid() and p.deleted_at is null));
create policy own_messages on qa_messages for select to authenticated
  using (exists (select 1 from qa_threads t join papers p on p.id = t.paper_id
                 where t.id = thread_id and p.user_id = auth.uid() and p.deleted_at is null));
create policy own_jobs on jobs for select to authenticated using (user_id = auth.uid());
create policy own_quota on usage_quotas for select to authenticated using (user_id = auth.uid());
