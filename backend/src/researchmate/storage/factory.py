from __future__ import annotations

from researchmate.config import Settings, StorageBackend
from researchmate.storage.base import BlobStore, LocalBlobStore
from researchmate.storage.supabase import SupabaseBlobStore

PAPERS_BUCKET = "papers"


def get_blob_store(settings: Settings) -> BlobStore:
    if settings.storage_backend is StorageBackend.LOCAL:
        return LocalBlobStore(settings.local_storage_dir)
    if not settings.supabase_url or settings.supabase_secret_key is None:
        raise RuntimeError("STORAGE_BACKEND=supabase requires SUPABASE_URL and SUPABASE_SECRET_KEY")
    return SupabaseBlobStore(settings.supabase_url, settings.supabase_secret_key.get_secret_value(), PAPERS_BUCKET)
