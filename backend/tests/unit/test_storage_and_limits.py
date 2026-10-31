import httpx
import pytest
import respx

from researchmate.api.limits import BodySizeLimitMiddleware
from researchmate.storage.supabase import SupabaseBlobStore

BASE = "http://127.0.0.1:54321"  # loopback so the network guard allows respx's mocked transport


@respx.mock
async def test_supabase_store_requests() -> None:
    store = SupabaseBlobStore(BASE, "secret-key", "papers")
    put = respx.post(f"{BASE}/storage/v1/object/papers/documents/ab/abc.pdf").mock(return_value=httpx.Response(200))
    get = respx.get(f"{BASE}/storage/v1/object/papers/documents/ab/abc.pdf").mock(
        return_value=httpx.Response(200, content=b"%PDF")
    )
    head = respx.head(f"{BASE}/storage/v1/object/papers/documents/ab/missing.pdf").mock(
        return_value=httpx.Response(404)
    )
    delete = respx.delete(f"{BASE}/storage/v1/object/papers").mock(return_value=httpx.Response(200))

    await store.put("documents/ab/abc.pdf", b"%PDF", "application/pdf")
    assert put.calls.last.request.headers["authorization"] == "Bearer secret-key"
    assert put.calls.last.request.headers["x-upsert"] == "true"
    assert await store.get("documents/ab/abc.pdf") == b"%PDF"
    assert get.called
    assert await store.exists("documents/ab/missing.pdf") is False
    assert head.called
    await store.delete("documents/ab/abc.pdf")
    assert delete.calls.last.request.content == b'{"prefixes":["documents/ab/abc.pdf"]}'


async def test_supabase_store_rejects_traversal() -> None:
    store = SupabaseBlobStore(BASE, "k", "papers")
    for bad in ("../x.pdf", "/abs.pdf", "a/../../b"):
        with pytest.raises(ValueError):
            await store.get(bad)


async def _call(app: BodySizeLimitMiddleware, chunks: list[bytes], headers: list[tuple[bytes, bytes]]) -> int:
    scope = {"type": "http", "method": "POST", "path": "/v1/papers", "headers": headers}
    queue = [{"type": "http.request", "body": c, "more_body": i < len(chunks) - 1} for i, c in enumerate(chunks)]
    sent: list[dict[str, object]] = []

    async def receive() -> dict[str, object]:
        return queue.pop(0)

    async def send(message: dict[str, object]) -> None:
        sent.append(message)

    await app(scope, receive, send)  # type: ignore[arg-type]
    return int(sent[0]["status"])  # type: ignore[call-overload]


async def _consume_app(scope: object, receive: object, send: object) -> None:
    while True:
        message = await receive()  # type: ignore[operator]
        if not message.get("more_body"):
            break
    await send({"type": "http.response.start", "status": 202, "headers": []})  # type: ignore[operator]
    await send({"type": "http.response.body", "body": b""})  # type: ignore[operator]


async def test_body_limit_by_declared_length() -> None:
    app = BodySizeLimitMiddleware(_consume_app, max_bytes=lambda: 100, paths=("/v1/papers",))
    assert await _call(app, [b"x" * 10], [(b"content-length", b"1000")]) == 413


async def test_body_limit_streaming_without_length() -> None:
    app = BodySizeLimitMiddleware(_consume_app, max_bytes=lambda: 100, paths=("/v1/papers",))
    assert await _call(app, [b"x" * 60, b"x" * 60], []) == 413
    assert await _call(app, [b"x" * 40, b"x" * 40], []) == 202
