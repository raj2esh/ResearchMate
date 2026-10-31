# API: PDF Ingestion (Phase 3)

Machine-readable spec: [`openapi.json`](openapi.json) (generated from the code; regenerate after API changes).
Interactive docs when the API runs: `http://localhost:8000/docs`.

All endpoints require `Authorization: Bearer <Supabase access token>`. Errors use RFC 9457 problem details:
`{"type", "title", "status", "code", "detail?"}` with `Content-Type: application/problem+json`.
Another user's paper or job always returns **404**, the same as a missing one, so its existence is not revealed.

## POST /v1/papers: upload a PDF

`multipart/form-data`:

| Field | Required | Notes |
|---|---|---|
| `file` | yes | the PDF. Validated by **signature** (`%PDF-` at byte 0, `%%EOF` near the end). Filename and declared MIME type are ignored for validation |
| `classification` | yes | `public` or `confidential`. Confidential papers can never be sent to external LLMs (DB constraint) |

Responses:

| Status | When | Body |
|---|---|---|
| 202 | new upload accepted (queued for parsing, or linked to an identical already-parsed document) | `{paper_id, status, job_id, deduplicated, already_uploaded}` |
| 200 | this user already uploaded this exact file | same body, `already_uploaded: true`, existing `paper_id` |
| 400 `empty_file` | zero-byte file | |
| 413 `file_too_large` | body over `MAX_UPLOAD_MB` (rejected while streaming, before the upload is buffered) | |
| 415 `not_a_pdf` | wrong signature (PNG, text, HTML, renamed files) | |
| 422 `corrupted_pdf` | missing end-of-file marker (truncated) | |
| 422 `validation_error` | missing `file` or `classification` | |
| 401 | missing/invalid token | |

`status` is `ingesting`, `ready` or `failed`. With `deduplicated: true` and no `job_id`, the content was already
parsed for an identical file and is reused; nothing is re-parsed. Sharing depends on `classification`:
- `public`: deduplicated across all users (an identical public upload by anyone is reused).
- `confidential`: deduplicated only within your own account. Other users can never reuse or detect it.

```bash
curl -X POST http://localhost:8000/v1/papers \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@paper.pdf;type=application/pdf" -F classification=public
```

## GET /v1/papers?limit=20&cursor=…

The caller's papers, newest first. `{items: [{id, filename, title, status, classification, page_count, created_at}],
next_cursor}`. Pass `next_cursor` back as `cursor` for the next page. `limit` is 1–100. A malformed cursor returns 400 `invalid_cursor`.

## GET /v1/papers/{paper_id}

```json
{
  "id": "…", "filename": "cod.pdf", "title": "Boundary-Aware Camouflaged Object Detection",
  "status": "ready", "classification": "public", "page_count": 9, "created_at": "…",
  "document": {
    "sha256": "…", "byte_size": 812345, "page_count": 9,
    "parse_status": "parsed", "error_code": null, "error": null, "needs_ocr": false,
    "metadata": {"title": "…", "author": "…", "subject": null, "keywords": null, "creator": "LaTeX…",
                 "producer": "…", "creation_date": "D:2024…", "mod_date": "…", "pdf_version": "1.5",
                 "page_count": 9, "arxiv_id": "2401.01234v2", "doi": null,
                 "hidden_spans": 0, "image_only_pages": [], "inferred_title": "…"}
  },
  "warnings": []
}
```

`parse_status`: `pending` → `parsing` → `parsed` | `needs_ocr` | `failed`.
`warnings` may contain `no_text_layer` (scanned/blank PDF, OCR is not supported yet), `image_only_pages`, and
`hidden_text_excluded` (text under 1 pt was found and left out of the extracted text).

Failure `error_code`s: `corrupted_pdf`, `encrypted_pdf`, `empty_pdf`, `too_many_pages`, `text_too_large`,
`parse_timeout`, `parse_memory`, `parse_crashed`, `parse_bad_output`, `storage_integrity`, `internal_error`
(unexpected failure after 3 attempts).

## GET /v1/papers/{paper_id}/pages/{page_no}

`page_no` is 1-based. Returns 409 `paper_not_ready` until parsed, and 404 `page_not_found` outside the page range.

```json
{"page_no": 3, "page_label": "iii", "width": 612.0, "height": 792.0, "has_text_layer": true,
 "char_start": 10234, "char_end": 15020, "text": "4.1 Implementation Details\n\nWe train …",
 "blocks": [{"bbox": [72.0, 90.1, 540.2, 140.8], "char_start": 10234, "char_end": 10260, "block_type": "text"}]}
```
Offsets refer to the document's normalised full text (NFKC, ligatures split, end-of-line hyphenation joined).
`bbox` is in PDF points on that page and is used for evidence highlighting later.

## GET /v1/papers/{paper_id}/sections

A flat list in reading order, with `parent_id` giving the hierarchy:
`[{id, parent_id, heading, number, level, kind, page_start, page_end, char_start, char_end, source}]`.
`kind` is one of `abstract`, `introduction`, `related_work`, `method`, `dataset`, `experiments`, `impl_details`,
`discussion`, `conclusion`, `acknowledgments`, `references`, `appendix`, `other`. `source` is `toc` (PDF
bookmarks) or `heuristic` (font size, weight and numbering).

## DELETE /v1/papers/{paper_id}

Returns 202 `{deleted: 1, job_ids: [...]}`. The paper disappears from all endpoints immediately. A purge job then deletes
the paper and everything derived from it. The shared parsed document and its stored file are deleted once no other
paper references them. A deletion record (`deletion_requests`) is kept for audit: `completed_at` is set on success,
and `error` if the purge failed permanently.

## DELETE /v1/papers?confirm=delete-all

Deletes all of the caller's papers. The `confirm=delete-all` query parameter is required; without it the response is 422.

## GET /v1/jobs/{job_id}

The caller's own jobs only: `{id, kind, status, attempts, max_attempts, error_code, created_at, finished_at}`.
`status`: `queued` | `running` | `done` | `failed` | `cancelled`.
