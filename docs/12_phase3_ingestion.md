# 12 — Phase 3: PDF Ingestion Engine (design note)

Status: **implemented and locally validated** (2026-10-31). API reference: [`api/ingestion.md`](api/ingestion.md).

## Pipeline

```
POST /v1/papers ──▶ body-size middleware (streaming cap)
                ──▶ signature check (%PDF- at byte 0, %%EOF)  ──▶ SHA-256
                ──▶ dedupe by (hash, scope) ─┬─ same user, same file → 200, existing paper
                                             ├─ known document     → new paper linked to it (no re-parse)
                                             └─ new                → insert document, store blob at
                                                 documents/<h2>/<sha256>/<document_id>.pdf, insert paper,
                                                 enqueue ingest job (one transaction)
                scope = 'public' for public uploads (shared across users), 'user:<id>' for confidential ones
worker ──▶ claim job (SKIP LOCKED, lease) ──▶ fetch blob, re-verify SHA-256
       ──▶ sandboxed parser process ──▶ validated JSON ──▶ section detection
       ──▶ one transaction: pages, text_blocks, sections, document text + metadata, papers → ready
```

## Architectural changes in this phase (for review)

| # | Change | Why |
|---|---|---|
| P3-1 | New `researchmate/services/` package for orchestration (upload, ingest, purge) | Keeps `core/` pure (no DB/storage); API and worker share one implementation. Extends doc 05. |
| P3-2 | Parser runs in a **separate process** (`core/ingestion/sandbox.py`, started by `runner.py`) that exchanges JSON over stdin/stdout | Untrusted-input isolation (security requirement). The parent never parses PDFs itself. |
| P3-3 | Migration `0002`: `documents.byte_size/metadata/parse_error_code/parsed_at`, `sections.source`, `jobs.error_code/document_id`, job-kind check | Persist metadata and machine-readable errors; cancel jobs per document on purge. |
| P3-4 | One SQLAlchemy engine **per event loop** (`db/session.py`) | asyncpg connections are bound to their loop; the API, worker and tests run different loops. |
| P3-5 | Upload signature check is **strict** (`%PDF-` at byte 0), stricter than the PDF spec's 1 KB tolerance | Blocks polyglot files (e.g. HTML containing `%PDF-`). Found by a test. |
| P3-6 | `PARSER_MEMORY_MB` default **2048** (was 1024 in the Phase 2 plan) | `RLIMIT_AS` limits *address space*. Importing PyMuPDF + pydantic maps ~1.3 GB virtual (measured; RSS ~157 MB on a 40-page PDF), so 1024 made every parse fail. |
| P3-7 | New dependency `python-multipart` | Required by FastAPI for multipart uploads. No other packages added. |
| P3-9 | **Dedupe scope** `documents.dedupe_scope`, unique `(sha256, dedupe_scope)` | Review finding 1: confidential uploads are never shared with or detectable by other users. Supersedes the reasoning in doc 06 ("dedupe does not leak existence"), which was wrong: the `deduplicated` flag, an instant `ready` and a missing job revealed a prior upload. |
| P3-10 | Storage key per **document row** (`documents/<h2>/<sha256>/<document_id>.pdf`), not per hash; blob written after the row insert inside the upload transaction | Review finding 3: with hash-only keys, a purge could delete a file just re-uploaded by someone else, and two scoped documents with the same bytes would share one file. Also removes the orphan-blob-on-lost-race case. |
| P3-11 | Purge records the file key in its job payload in the same transaction as the DB delete; permanent job failures update the paper/document (`failed`, `internal_error`) or the deletion request (`error`) | Review findings 2 and 3b: exhausted retries on unexpected errors left papers `ingesting` forever, and a purge whose storage delete failed after the DB commit forgot the key on retry (orphaned file, job reported done). |
| P3-8 | `SupabaseBlobStore` adapter (REST, secret key, private bucket) | Storage abstraction for hosted use. **Unit-tested with mocked HTTP only; not yet validated against hosted Supabase.** |

## Sandbox limits

| Control | Setting |
|---|---|
| Process | `python -I -m researchmate.core.ingestion.sandbox` (isolated mode), new session/process group |
| Environment | only `PATH`, `LANG`, `PYTHONHASHSEED`. No DB URL, keys or secrets (tested) |
| Wall-clock timeout | `PARSER_TIMEOUT_S` (60 s), then SIGKILL of the whole process group (tested: 1 s timeout returns within 5 s) |
| CPU time | `RLIMIT_CPU` = timeout (tested with a busy loop) |
| Memory | `RLIMIT_AS` = `PARSER_MEMORY_MB` (tested: 3 GB allocation fails with `parse_memory`) |
| Files | `RLIMIT_FSIZE=0`: cannot write files (tested); `RLIMIT_NOFILE=64`; no core dumps; temp working dir |
| Output | ≤ 64 MB stdout; must validate against the `ParsedDocument` schema (tested with malformed output) |
| PDF features | only text, layout and metadata are read. JavaScript, embedded files, links, annotations and forms are never accessed |
| Hidden text | spans < 1 pt are excluded from the text and counted (`hidden_spans`, warning `hidden_text_excluded`) |

**Not enforced at the OS level yet:** network isolation (Ubuntu restricts unprivileged user namespaces; the parser
makes no network calls) and seccomp. Planned with container isolation at deployment (Phase 9).

## Error handling and recovery

| Failure | Result | Retry |
|---|---|---|
| Wrong signature / empty / too large / truncated | rejected at upload (4xx), nothing stored | — |
| Corrupted, encrypted, zero pages, too many pages, text too large | document + papers `failed` with `error_code` | no (deterministic) |
| Timeout, memory limit, crash, bad output | job re-queued with backoff (30 s × attempt); `failed` after 3 attempts | yes |
| Worker dies mid-job | lease expires (300 s), and another worker reclaims the job | yes |
| Unexpected error (e.g. storage unavailable) | retried; after 3 attempts the paper and document become `failed` with `internal_error` | yes |
| Purge fails after its DB commit | job keeps the file key; the retry deletes the file. If it still fails after 3 attempts, `deletion_requests.error` is set (paper data already deleted, file may remain) | yes |
| Stored file changed (hash mismatch) | `failed`, `storage_integrity` | no |
| Paper deleted before or while parsing | queued ingest is cancelled, or the job completes as a no-op | — |
| Retry after partial persistence | pages, blocks and sections are replaced inside one transaction (idempotent) | — |

## Text model

- Reading order: column-aware (full-width blocks split the page into bands; left column before right within a band).
- Normalisation: NFKC (splits ligatures such as `ﬁ`), control and zero-width characters removed, spaces collapsed,
  end-of-line hyphenation joined when the next line starts lowercase. All offsets refer to this normalised text,
  which is what the later quote verifier will match against.
- Pages are separated by a blank line. Each page stores `char_start/char_end`. Blocks store a bbox and an offset range.

## Section detection (basic)

1. If the PDF has ≥ 2 outline (bookmark) entries, those are used and located in the page text.
2. Otherwise heuristics: a line must be emphasised (bold, or ≥ 0.9 pt above the median body size), ≤ 110 chars, and
   either a known heading (Abstract, Introduction, Implementation Details, References, …) or numbered (`3.2 Title`,
   `IV. Title`, or `A.1 Title` only after References/Appendix). Lines ending with a period and mostly-numeric lines
   (table rows) are rejected.
3. `kind` comes from keywords; subsections inherit their parent's kind when unclear.
Tuned for precision, and only on synthetic PDFs so far. Measured quality on real CV papers belongs to the Phase 8
benchmark. **No accuracy numbers are claimed.**

## Known limitations (deliberately out of scope for Phase 3)

- No OCR: scanned PDFs return `needs_ocr`.
- No table extraction yet (`doc_tables` is unused). Equations come out as plain text only.
- No header/footer removal; running headers stay in the text.
- No rate limiting on upload yet (planned with auth hardening).
- If the upload transaction fails to commit *after* the file was written, an orphan file can remain (no DB row points
  to it, so it is unreachable). A periodic storage sweep is planned.
- A purge that fails permanently leaves its file in storage and is recorded in `deletion_requests.error`. There is no
  alerting yet; an admin check is planned with operations work.
- Parsed documents of *public* uploads are shared across users who upload identical bytes. The `deduplicated` flag
  can therefore reveal that someone uploaded the same public file. This is acceptable for published papers and must
  be stated in the privacy policy. Confidential uploads are never shared.
- Account-level deletion (Supabase user removal) is Phase 9. Paper and all-papers deletion are implemented.

## Review audit (2026-10-31, before the Phase 3 commit)

Fresh review of the full Phase 3 diff. Three real defects were found, each reproduced by a failing test first, then
fixed (P3-9 to P3-11 above):

| # | Defect | Impact | Test |
|---|---|---|---|
| R1 | Cross-user dedupe acted as an existence oracle for confidential documents | Privacy: a user holding the same bytes could learn that someone uploaded an unpublished paper | `test_confidential_upload_never_shared_across_users` |
| R2 | Exhausted retries on unexpected errors left papers `ingesting` forever | Correctness: stuck papers, no error shown | `test_unexpected_errors_end_in_failed_state`, `test_purge_permanent_failure_is_recorded` |
| R3 | Hash-only storage keys; purge retry lost the key | Data loss of another document's file in a race; orphaned files on purge retry | `test_same_bytes_in_two_scopes_have_separate_blobs`, `test_purge_retry_still_deletes_blob` |

Checked with no change needed: signature/size validation and the streaming limit; storage paths (built only from the
hash and server UUIDs); sandbox limits and empty environment; ownership filters on every paper and job query (404 for
foreign IDs); RLS unaffected; `python-multipart` (FastAPI's standard multipart parser, the only new dependency);
API docs vs. routes (regenerated `openapi.json`).
