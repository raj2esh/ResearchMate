-- Phase 3: PDF ingestion support.
alter table documents add column byte_size bigint;
alter table documents add column metadata jsonb not null default '{}';
alter table documents add column parse_error_code text;
alter table documents add column parsed_at timestamptz;

-- Deduplication scope: 'public' documents are shared across users (same bytes -> parsed once);
-- confidential uploads are scoped to their owner ('user:<uuid>') so other users can never detect them.
alter table documents add column dedupe_scope text not null default 'public';
alter table documents drop constraint documents_sha256_key;
alter table documents add constraint documents_sha256_scope_key unique (sha256, dedupe_scope);

alter table sections add column source text not null default 'heuristic' check (source in ('toc', 'heuristic'));

alter table jobs add column error_code text;
alter table jobs add constraint jobs_kind_check check (kind in ('ingest_document', 'purge_paper'));
alter table jobs add column document_id uuid;
create index jobs_document_idx on jobs (document_id);
