"""Supabase Storage adapter (private bucket, secret key, backend only).

Status: implemented against the Supabase Storage REST API and unit-tested with mocked HTTP. Not yet validated
against the hosted project; that check is part of the pending Supabase validation.
"""

from __future__ import annotations

from urllib.parse import quote

import httpx


class SupabaseBlobStore:
    def __init__(self, base_url: str, secret_key: str, bucket: str, *, timeout_s: float = 60.0) -> None:
        self._base = base_url.rstrip("/") + "/storage/v1"
        self._bucket = bucket
        self._headers = {"Authorization": f"Bearer {secret_key}", "apikey": secret_key}
        self._timeout = timeout_s

    def _object_url(self, key: str) -> str:
        if key.startswith("/") or ".." in key.split("/"):
            raise ValueError(f"invalid storage key: {key!r}")
        return f"{self._base}/object/{quote(self._bucket)}/{quote(key)}"

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            r = await client.post(
                self._object_url(key),
                content=data,
                headers={**self._headers, "Content-Type": content_type, "x-upsert": "true"},
            )
            r.raise_for_status()

    async def get(self, key: str) -> bytes:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            r = await client.get(self._object_url(key), headers=self._headers)
            r.raise_for_status()
            return r.content

    async def delete(self, key: str) -> None:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            r = await client.request(
                "DELETE",
                f"{self._base}/object/{quote(self._bucket)}",
                json={"prefixes": [key]},
                headers=self._headers,
            )
            r.raise_for_status()

    async def exists(self, key: str) -> bool:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            r = await client.head(self._object_url(key), headers=self._headers)
            if r.status_code in (400, 404):
                return False
            r.raise_for_status()
            return True
