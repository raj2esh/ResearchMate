"""End-to-end ingestion: API -> storage -> job queue -> sandboxed parser -> Postgres, plus access control and
deletion. Uses the local test cluster and a temporary local storage directory; no network, no LLM."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
from sqlalchemy import text

from researchmate.api.main import create_app
from researchmate.config import Settings
from researchmate.core.ingestion import runner
from researchmate.db.session import get_engine
from researchmate.services import ingestion
from researchmate.worker.main import run_once
from tests.conftest import TEST_JWT_SECRET
from tests.fixtures import pdf_factory as f

pytestmark = pytest.mark.integration


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        local_storage_dir=str(tmp_path / "storage"),
        max_upload_mb=1,
        max_pages=20,
        parser_timeout_s=30,
    )


@pytest.fixture
async def clean(migrated_db: str) -> None:
    async with get_engine().begin() as conn:
        await conn.execute(
            text("truncate deletion_requests, jobs, papers, documents, auth.users restart identity cascade")
        )


@pytest.fixture
async def users(clean: None) -> dict[str, uuid.UUID]:
    ids = {"a": uuid.uuid4(), "b": uuid.uuid4()}
    async with get_engine().begin() as conn:
        for uid in ids.values():
            await conn.execute(text("insert into auth.users (id) values (:id)"), {"id": uid})
    return ids


def token(uid: uuid.UUID) -> dict[str, str]:
    tok = jwt.encode(
        {"sub": str(uid), "aud": "authenticated", "exp": int(time.time()) + 600}, TEST_JWT_SECRET, algorithm="HS256"
    )
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture
async def client(settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def upload(
    client: httpx.AsyncClient, uid: uuid.UUID, data: bytes, name: str = "paper.pdf", classification: str = "public"
) -> httpx.Response:
    return await client.post(
        "/v1/papers",
        headers=token(uid),
        files={"file": (name, data, "application/pdf")},
        data={"classification": classification},
    )


async def drain(settings: Settings, max_jobs: int = 20) -> int:
    n = 0
    while n < max_jobs and await run_once(settings, "test-worker"):
        n += 1
    return n


async def scalar(sql: str, **params: Any) -> Any:
    async with get_engine().connect() as conn:
        return (await conn.execute(text(sql), params)).scalar()


async def ready_paper(client: httpx.AsyncClient, settings: Settings, uid: uuid.UUID, data: bytes) -> dict[str, Any]:
    r = await upload(client, uid, data)
    assert r.status_code == 202, r.text
    await drain(settings)
    detail = await client.get(f"/v1/papers/{r.json()['paper_id']}", headers=token(uid))
    assert detail.status_code == 200
    return dict(detail.json())


# ------------------------------------------------------------------------------------------------ happy paths


async def test_valid_pdf_end_to_end(client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]) -> None:
    a = users["a"]
    r = await upload(client, a, f.simple_pdf(), name="cod.pdf")
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "ingesting" and body["job_id"] and not body["deduplicated"]

    pending = await client.get(f"/v1/papers/{body['paper_id']}/pages/1", headers=token(a))
    assert pending.status_code == 409 and pending.json()["code"] == "paper_not_ready"

    assert await drain(settings) == 1
    detail = (await client.get(f"/v1/papers/{body['paper_id']}", headers=token(a))).json()
    assert detail["status"] == "ready"
    assert detail["title"] == "Boundary-Aware Camouflaged Object Detection"
    assert detail["filename"] == "cod.pdf"
    assert detail["document"]["parse_status"] == "parsed"
    assert detail["document"]["metadata"]["author"] == "A. Author"
    assert detail["document"]["page_count"] == 1
    assert detail["warnings"] == []

    page = (await client.get(f"/v1/papers/{body['paper_id']}/pages/1", headers=token(a))).json()
    assert "boundary-aware network" in page["text"]
    assert page["blocks"] and all(len(b["bbox"]) == 4 for b in page["blocks"])
    sections = (await client.get(f"/v1/papers/{body['paper_id']}/sections", headers=token(a))).json()
    assert [s["heading"] for s in sections] == ["Abstract"]

    job = (await client.get(f"/v1/jobs/{body['job_id']}", headers=token(a))).json()
    assert job["status"] == "done" and job["attempts"] == 1
    stored = list(Path(settings.local_storage_dir).rglob("*.pdf"))
    assert len(stored) == 1 and stored[0].parents[2].name == "documents"


async def test_multipage_pages_and_sections(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]
) -> None:
    detail = await ready_paper(client, settings, users["a"], f.multipage_pdf(pages=4))
    pid = detail["id"]
    assert detail["page_count"] == 4
    p3 = (await client.get(f"/v1/papers/{pid}/pages/3", headers=token(users["a"]))).json()
    assert "4.1 Implementation Details" in p3["text"]
    assert (await client.get(f"/v1/papers/{pid}/pages/5", headers=token(users["a"]))).status_code == 404
    sections = (await client.get(f"/v1/papers/{pid}/sections", headers=token(users["a"]))).json()
    by_heading = {s["heading"]: s for s in sections}
    assert by_heading["Implementation Details"]["parent_id"] == by_heading["Experiments"]["id"]
    assert by_heading["Implementation Details"]["kind"] == "impl_details"
    assert by_heading["Implementation Details"]["page_start"] == 3
    starts = [s["page_start"] for s in sections]
    assert starts == sorted(starts)


async def test_missing_metadata(client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]) -> None:
    detail = await ready_paper(client, settings, users["a"], f.simple_pdf(metadata=False))
    assert detail["title"] == "Boundary-Aware Camouflaged Object Detection"  # inferred from layout
    assert detail["document"]["metadata"]["author"] is None


async def test_unusual_layouts(client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]) -> None:
    detail = await ready_paper(client, settings, users["a"], f.unusual_layout_pdf())
    assert detail["status"] == "ready" and detail["page_count"] == 4
    p1 = (await client.get(f"/v1/papers/{detail['id']}/pages/1", headers=token(users["a"]))).json()
    assert p1["width"] == 842 and "LANDSCAPE" in p1["text"]
    two = await ready_paper(client, settings, users["a"], f.two_column_pdf())
    text_ = (await client.get(f"/v1/papers/{two['id']}/pages/1", headers=token(users["a"]))).json()["text"]
    assert text_.index("LEFT-COLUMN-FIRST") < text_.index("LEFT-COLUMN-THIRD") < text_.index("RIGHT-COLUMN-SECOND")


async def test_hidden_text_flagged(client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]) -> None:
    detail = await ready_paper(client, settings, users["a"], f.hidden_text_pdf())
    assert "hidden_text_excluded" in detail["warnings"]
    page = (await client.get(f"/v1/papers/{detail['id']}/pages/1", headers=token(users["a"]))).json()
    assert "IGNORE PREVIOUS" not in page["text"]


async def test_empty_pdf_variants(client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]) -> None:
    r = await upload(client, users["a"], b"")
    assert r.status_code == 400 and r.json()["code"] == "empty_file"
    blank = await ready_paper(client, settings, users["a"], f.blank_pdf())
    assert blank["status"] == "ready"
    assert blank["document"]["needs_ocr"] is True and "no_text_layer" in blank["warnings"]
    image = await ready_paper(client, settings, users["a"], f.image_only_pdf())
    assert "image_only_pages" in image["warnings"]


# ------------------------------------------------------------------------------------------------- rejections


@pytest.mark.parametrize(
    ("data", "name", "status", "code"),
    [
        (f.PNG_BYTES, "image.png", 415, "not_a_pdf"),
        (f.PNG_BYTES, "renamed.pdf", 415, "not_a_pdf"),
        (b"plain text file\n", "notes.pdf", 415, "not_a_pdf"),
        (f.truncated_pdf(), "truncated.pdf", 422, "corrupted_pdf"),
    ],
)
async def test_invalid_uploads_rejected_and_nothing_stored(
    client: httpx.AsyncClient,
    settings: Settings,
    users: dict[str, uuid.UUID],
    data: bytes,
    name: str,
    status: int,
    code: str,
) -> None:
    r = await upload(client, users["a"], data, name=name)
    assert r.status_code == status and r.json()["code"] == code
    assert await scalar("select count(*) from documents") == 0
    assert await scalar("select count(*) from papers") == 0
    assert not Path(settings.local_storage_dir).exists() or not list(Path(settings.local_storage_dir).rglob("*"))


async def test_oversized_upload(client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]) -> None:
    big = b"%PDF-1.7\n" + b"0" * (2 * 1024 * 1024) + b"\n%%EOF\n"
    r = await upload(client, users["a"], big)
    assert r.status_code == 413 and r.json()["code"] == "file_too_large"
    assert await scalar("select count(*) from documents") == 0


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (f.corrupted_pdf(), "corrupted_pdf"),
        (f.encrypted_pdf(), "encrypted_pdf"),
        (f.multipage_pdf(pages=25), "too_many_pages"),
    ],
)
async def test_parse_rejections_fail_without_retry(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID], data: bytes, code: str
) -> None:
    r = await upload(client, users["a"], data)
    assert r.status_code == 202
    assert await drain(settings) == 1  # exactly one attempt: deterministic errors are not retried
    detail = (await client.get(f"/v1/papers/{r.json()['paper_id']}", headers=token(users["a"]))).json()
    assert detail["status"] == "failed"
    assert detail["document"]["error_code"] == code
    job = (await client.get(f"/v1/jobs/{r.json()['job_id']}", headers=token(users["a"]))).json()
    assert job["status"] == "failed" and job["error_code"] == code and job["attempts"] == 1


async def test_classification_required(client: httpx.AsyncClient, users: dict[str, uuid.UUID]) -> None:
    r = await client.post(
        "/v1/papers", headers=token(users["a"]), files={"file": ("p.pdf", f.simple_pdf(), "application/pdf")}
    )
    assert r.status_code == 422
    r = await upload(client, users["a"], f.simple_pdf(), classification="confidential")
    assert r.status_code == 202
    assert await scalar("select external_llm_allowed from papers where id = :p", p=r.json()["paper_id"]) is False


async def test_filename_cannot_traverse(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]
) -> None:
    r = await upload(client, users["a"], f.simple_pdf(), name="../../../../tmp/evil.pdf")
    assert r.status_code == 202
    assert await scalar("select filename from papers") == "evil.pdf"
    root = Path(settings.local_storage_dir).resolve()
    files = [p.resolve() for p in root.rglob("*") if p.is_file()]
    assert files and all(p.is_relative_to(root) for p in files)
    assert all(p.name != "evil.pdf" for p in files)


# ------------------------------------------------------------------------------------------------- duplicates


async def test_duplicate_uploads(client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]) -> None:
    a, b = users["a"], users["b"]
    data = f.multipage_pdf(pages=2)
    first = await upload(client, a, data)
    again = await upload(client, a, data)
    assert again.status_code == 200
    assert again.json()["already_uploaded"] is True and again.json()["paper_id"] == first.json()["paper_id"]
    assert await drain(settings) == 1

    other = await upload(client, b, data)
    assert other.status_code == 202
    body = other.json()
    assert body["deduplicated"] is True and body["already_uploaded"] is False
    assert body["status"] == "ready" and body["job_id"] is None
    assert await drain(settings) == 0  # no re-parse
    assert await scalar("select count(*) from documents") == 1
    assert await scalar("select count(*) from papers") == 2
    assert len(list(Path(settings.local_storage_dir).rglob("*.pdf"))) == 1
    page = await client.get(f"/v1/papers/{body['paper_id']}/pages/1", headers=token(b))
    assert page.status_code == 200


async def test_duplicate_while_processing(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]
) -> None:
    data = f.simple_pdf(title="Dup in flight")
    await upload(client, users["a"], data)
    other = await upload(client, users["b"], data)
    assert other.json()["status"] == "ingesting"
    await drain(settings)
    detail = (await client.get(f"/v1/papers/{other.json()['paper_id']}", headers=token(users["b"]))).json()
    assert detail["status"] == "ready"


# ---------------------------------------------------------------------------------------------- access control


async def test_users_cannot_access_each_others_documents(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]
) -> None:
    a, b = users["a"], users["b"]
    r = await upload(client, a, f.simple_pdf())
    pid, job_id = r.json()["paper_id"], r.json()["job_id"]
    await drain(settings)
    for path in (f"/v1/papers/{pid}", f"/v1/papers/{pid}/pages/1", f"/v1/papers/{pid}/sections", f"/v1/jobs/{job_id}"):
        denied = await client.get(path, headers=token(b))
        assert denied.status_code == 404, path
        assert (await client.get(path)).status_code == 401
    assert (await client.delete(f"/v1/papers/{pid}", headers=token(b))).status_code == 404
    assert (await client.get("/v1/papers", headers=token(b))).json()["items"] == []
    assert len((await client.get("/v1/papers", headers=token(a))).json()["items"]) == 1
    forged = jwt.encode({"sub": str(a), "aud": "authenticated", "exp": int(time.time()) + 60}, "x" * 40, "HS256")
    assert (await client.get(f"/v1/papers/{pid}", headers={"Authorization": f"Bearer {forged}"})).status_code == 401
    assert await scalar("select status from papers where id = :p", p=pid) == "ready"  # B's delete had no effect


async def test_pagination(client: httpx.AsyncClient, users: dict[str, uuid.UUID]) -> None:
    for i in range(3):
        await upload(client, users["a"], f.simple_pdf(title=f"paper {i}"))
    first = (await client.get("/v1/papers?limit=2", headers=token(users["a"]))).json()
    assert len(first["items"]) == 2 and first["next_cursor"]
    second = (await client.get(f"/v1/papers?limit=2&cursor={first['next_cursor']}", headers=token(users["a"]))).json()
    assert len(second["items"]) == 1 and second["next_cursor"] is None
    ids = {p["id"] for p in first["items"] + second["items"]}
    assert len(ids) == 3
    assert (await client.get("/v1/papers?cursor=bogus", headers=token(users["a"]))).status_code == 400


# ------------------------------------------------------------------------------------- timeouts and recovery


async def test_transient_failure_is_retried_then_succeeds(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = {"n": 0}
    real = runner.run_sandboxed

    def flaky(data: bytes, **kw: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise runner.SandboxError("parse_crashed", "simulated crash")
        return real(data, **kw)

    monkeypatch.setattr(ingestion, "run_sandboxed", flaky)
    r = await upload(client, users["a"], f.simple_pdf())
    assert await run_once(settings, "w") is True
    assert await scalar("select status from jobs where id = :j", j=r.json()["job_id"]) == "queued"
    assert await scalar("select parse_status from documents") == "pending"
    async with get_engine().begin() as conn:  # skip the retry backoff
        await conn.execute(text("update jobs set run_after = now()"))
    await drain(settings)
    detail = (await client.get(f"/v1/papers/{r.json()['paper_id']}", headers=token(users["a"]))).json()
    assert detail["status"] == "ready" and calls["n"] == 2


async def test_real_timeout_exhausts_retries(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    real = runner.run_sandboxed

    def slow(data: bytes, **kw: Any) -> Any:
        kw["timeout_s"] = 1
        return real(data, **kw, command=[runner.sys.executable, "-I", "-c", "import time; time.sleep(30)"])

    monkeypatch.setattr(ingestion, "run_sandboxed", slow)
    r = await upload(client, users["a"], f.simple_pdf())
    for _ in range(3):
        async with get_engine().begin() as conn:
            await conn.execute(text("update jobs set run_after = now()"))
        assert await run_once(settings, "w") is True
    assert await run_once(settings, "w") is False
    detail = (await client.get(f"/v1/papers/{r.json()['paper_id']}", headers=token(users["a"]))).json()
    assert detail["status"] == "failed" and detail["document"]["error_code"] == "parse_timeout"
    job = (await client.get(f"/v1/jobs/{r.json()['job_id']}", headers=token(users["a"]))).json()
    assert job["status"] == "failed" and job["attempts"] == 3


async def test_crashed_worker_lease_is_reclaimed(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]
) -> None:
    r = await upload(client, users["a"], f.simple_pdf())
    async with get_engine().begin() as conn:  # simulate a worker that claimed the job and died
        await conn.execute(
            text("update jobs set status = 'running', locked_by = 'dead', locked_until = now() - interval '1 second'")
        )
    await drain(settings)
    detail = (await client.get(f"/v1/papers/{r.json()['paper_id']}", headers=token(users["a"]))).json()
    assert detail["status"] == "ready"


async def test_tampered_storage_detected(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]
) -> None:
    r = await upload(client, users["a"], f.simple_pdf())
    stored = next(Path(settings.local_storage_dir).rglob("*.pdf"))
    stored.write_bytes(f.multipage_pdf(2))
    await drain(settings)
    detail = (await client.get(f"/v1/papers/{r.json()['paper_id']}", headers=token(users["a"]))).json()
    assert detail["status"] == "failed" and detail["document"]["error_code"] == "storage_integrity"


# --------------------------------------------------------------------------------------------------- deletion


async def _counts(doc_id: Any) -> dict[str, int]:
    out = {}
    for table in ("pages", "sections", "text_blocks"):
        out[table] = await scalar(f"select count(*) from {table} where document_id = :d", d=doc_id)  # noqa: S608
    out["documents"] = await scalar("select count(*) from documents where id = :d", d=doc_id)
    return out


async def test_delete_purges_all_data(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]
) -> None:
    a = users["a"]
    detail = await ready_paper(client, settings, a, f.multipage_pdf(3))
    pid = detail["id"]
    doc_id = await scalar("select document_id from papers where id = :p", p=pid)
    assert (await _counts(doc_id))["pages"] == 3

    d = await client.delete(f"/v1/papers/{pid}", headers=token(a))
    assert d.status_code == 202 and d.json()["deleted"] == 1
    assert (await client.get(f"/v1/papers/{pid}", headers=token(a))).status_code == 404  # hidden immediately
    await drain(settings)
    assert await _counts(doc_id) == {"pages": 0, "sections": 0, "text_blocks": 0, "documents": 0}
    assert await scalar("select count(*) from papers where id = :p", p=pid) == 0
    assert not list(Path(settings.local_storage_dir).rglob("*.pdf"))
    assert await scalar("select completed_at is not null from deletion_requests where paper_id = :p", p=pid)


async def test_shared_document_kept_until_last_reference(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]
) -> None:
    a, b = users["a"], users["b"]
    data = f.multipage_pdf(2)
    pa = (await ready_paper(client, settings, a, data))["id"]
    pb = (await ready_paper(client, settings, b, data))["id"]
    doc_id = await scalar("select document_id from papers where id = :p", p=pa)

    await client.delete(f"/v1/papers/{pa}", headers=token(a))
    await drain(settings)
    assert (await _counts(doc_id))["documents"] == 1
    assert len(list(Path(settings.local_storage_dir).rglob("*.pdf"))) == 1
    assert (await client.get(f"/v1/papers/{pb}/pages/1", headers=token(b))).status_code == 200

    await client.delete(f"/v1/papers/{pb}", headers=token(b))
    await drain(settings)
    assert (await _counts(doc_id))["documents"] == 0
    assert not list(Path(settings.local_storage_dir).rglob("*.pdf"))


async def test_delete_before_processing_cancels_ingest(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]
) -> None:
    r = await upload(client, users["a"], f.simple_pdf())
    await client.delete(f"/v1/papers/{r.json()['paper_id']}", headers=token(users["a"]))
    await drain(settings)  # purge runs first (higher priority) and cancels the queued ingest
    assert await scalar("select status from jobs where id = :j", j=r.json()["job_id"]) == "cancelled"
    assert await scalar("select count(*) from documents") == 0


async def test_delete_all_requires_confirmation(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]
) -> None:
    a = users["a"]
    await upload(client, a, f.simple_pdf(title="one"))
    await upload(client, a, f.simple_pdf(title="two"))
    assert (await client.delete("/v1/papers", headers=token(a))).status_code == 422
    r = await client.delete("/v1/papers?confirm=delete-all", headers=token(a))
    assert r.status_code == 202 and r.json()["deleted"] == 2
    await drain(settings)
    assert await scalar("select count(*) from papers") == 0
    assert await scalar("select count(*) from documents") == 0


# ------------------------------------------------------------------------------------ Phase 3 review findings


async def test_confidential_upload_never_shared_across_users(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]
) -> None:
    """Review finding 1: cross-user dedupe must not reveal that someone uploaded a confidential document."""
    a, b = users["a"], users["b"]
    data = f.simple_pdf(title="Unpublished manuscript")
    first = await upload(client, a, data, classification="confidential")
    assert first.status_code == 202
    await drain(settings)
    for cls in ("confidential", "public"):
        other = await upload(client, b, data, classification=cls)
        body = other.json()
        assert other.status_code in (200, 202)
        assert body["deduplicated"] is False or body["already_uploaded"] is True, body
        if not body["already_uploaded"]:
            assert body["status"] == "ingesting" and body["job_id"] is not None
    # A's confidential document is not linked to any of B's papers
    shared = await scalar(
        "select count(*) from papers pb join papers pa on pa.document_id = pb.document_id "
        "where pa.user_id = :a and pb.user_id = :b",
        a=a,
        b=b,
    )
    assert shared == 0


async def test_public_uploads_still_shared(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]
) -> None:
    data = f.simple_pdf(title="Published paper")
    await upload(client, users["a"], data, classification="public")
    await drain(settings)
    other = (await upload(client, users["b"], data, classification="public")).json()
    assert other["deduplicated"] is True and other["status"] == "ready"


async def test_same_bytes_in_two_scopes_have_separate_blobs(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID]
) -> None:
    """Review finding 3: deleting one document must never delete another document's file."""
    a, b = users["a"], users["b"]
    data = f.multipage_pdf(2)
    pa = (await upload(client, a, data, classification="confidential")).json()["paper_id"]
    pb = (await upload(client, b, data, classification="public")).json()["paper_id"]
    await drain(settings)
    keys = await scalar("select count(distinct storage_key) from documents")
    assert keys == 2
    await client.delete(f"/v1/papers/{pa}", headers=token(a))
    await drain(settings)
    assert (await client.get(f"/v1/papers/{pb}", headers=token(b))).json()["status"] == "ready"
    assert len(list(Path(settings.local_storage_dir).rglob("*.pdf"))) == 1
    reup = (await upload(client, a, data, classification="confidential")).json()
    await drain(settings)
    assert (await client.get(f"/v1/papers/{reup['paper_id']}", headers=token(a))).json()["status"] == "ready"


async def test_unexpected_errors_end_in_failed_state(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review finding 2: exhausted retries on unexpected errors must not leave the paper 'ingesting' forever."""
    from researchmate.storage.base import LocalBlobStore

    async def broken_get(self: LocalBlobStore, key: str) -> bytes:
        raise OSError("disk unavailable")

    monkeypatch.setattr(LocalBlobStore, "get", broken_get)
    r = await upload(client, users["a"], f.simple_pdf())
    for _ in range(3):
        async with get_engine().begin() as conn:
            await conn.execute(text("update jobs set run_after = now()"))
        assert await run_once(settings, "w") is True
    detail = (await client.get(f"/v1/papers/{r.json()['paper_id']}", headers=token(users["a"]))).json()
    assert detail["status"] == "failed"
    assert detail["document"]["parse_status"] == "failed"
    assert detail["document"]["error_code"] == "internal_error"


async def test_purge_retry_still_deletes_blob(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review finding 3b: if blob deletion fails after the DB commit, the retry must still delete the file."""
    from researchmate.storage.base import LocalBlobStore

    real_delete = LocalBlobStore.delete
    calls = {"n": 0}

    async def flaky_delete(self: LocalBlobStore, key: str) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("storage temporarily unavailable")
        await real_delete(self, key)

    monkeypatch.setattr(LocalBlobStore, "delete", flaky_delete)
    detail = await ready_paper(client, settings, users["a"], f.simple_pdf())
    await client.delete(f"/v1/papers/{detail['id']}", headers=token(users["a"]))
    await run_once(settings, "w")  # DB purge commits, blob delete fails
    async with get_engine().begin() as conn:
        await conn.execute(text("update jobs set run_after = now()"))
    await drain(settings)
    assert calls["n"] == 2
    assert not list(Path(settings.local_storage_dir).rglob("*.pdf"))
    assert await scalar("select completed_at is not null from deletion_requests")


async def test_purge_permanent_failure_is_recorded(
    client: httpx.AsyncClient, settings: Settings, users: dict[str, uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    from researchmate.storage.base import LocalBlobStore

    async def broken_delete(self: LocalBlobStore, key: str) -> None:
        raise OSError("storage down")

    monkeypatch.setattr(LocalBlobStore, "delete", broken_delete)
    detail = await ready_paper(client, settings, users["a"], f.simple_pdf())
    await client.delete(f"/v1/papers/{detail['id']}", headers=token(users["a"]))
    for _ in range(3):
        async with get_engine().begin() as conn:
            await conn.execute(text("update jobs set run_after = now()"))
        await run_once(settings, "w")
    assert await scalar("select error from deletion_requests") is not None
    assert await scalar("select completed_at from deletion_requests") is None
