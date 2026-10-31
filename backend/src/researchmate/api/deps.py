from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncConnection

from researchmate.config import Settings, get_settings
from researchmate.db.session import get_engine
from researchmate.storage.base import BlobStore
from researchmate.storage.factory import get_blob_store


async def get_conn() -> AsyncIterator[AsyncConnection]:
    """One transaction per request; committed when the handler returns normally."""
    async with get_engine().begin() as conn:
        yield conn


def get_store(settings: Settings = Depends(get_settings)) -> BlobStore:  # noqa: B008
    return get_blob_store(settings)
