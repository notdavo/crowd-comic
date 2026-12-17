"""Minimal Supabase Storage client (service role). Backend-only: the secret key never leaves it."""

from typing import Protocol

import httpx

BUCKET = "comic-assets"


class ObjectStore(Protocol):
    def upload(self, path: str, data: bytes, content_type: str) -> None: ...


class SupabaseStorage:
    def __init__(self, supabase_url: str, secret_key: str, client: httpx.Client | None = None):
        self._base = supabase_url.rstrip("/") + "/storage/v1"
        self._headers = {"apikey": secret_key, "Authorization": f"Bearer {secret_key}"}
        self._client = client or httpx.Client(timeout=30)

    def upload(self, path: str, data: bytes, content_type: str) -> None:
        """Create or overwrite `path` in the comic-assets bucket (idempotent)."""
        res = self._client.post(
            f"{self._base}/object/{BUCKET}/{path}",
            content=data,
            headers=self._headers
            | {"Content-Type": content_type, "x-upsert": "true", "Cache-Control": "3600"},
        )
        if res.status_code >= 400:
            raise RuntimeError(f"upload {path} failed: HTTP {res.status_code} {res.text[:200]}")

    def public_url(self, path: str) -> str:
        return f"{self._base}/object/public/{BUCKET}/{path}"


class AssetStore(Protocol):
    """Async access to the comic-assets bucket, for the pipeline."""

    async def upload(self, path: str, data: bytes, content_type: str) -> None: ...

    async def download(self, path: str) -> bytes: ...


class AsyncSupabaseStorage:
    def __init__(self, supabase_url: str, secret_key: str, client: httpx.AsyncClient) -> None:
        self._base = supabase_url.rstrip("/") + "/storage/v1"
        self._headers = {"apikey": secret_key, "Authorization": f"Bearer {secret_key}"}
        self._client = client

    async def upload(self, path: str, data: bytes, content_type: str) -> None:
        """Create or overwrite `path` (idempotent: a retry replaces the same object)."""
        res = await self._client.post(
            f"{self._base}/object/{BUCKET}/{path}",
            content=data,
            headers=self._headers
            | {"Content-Type": content_type, "x-upsert": "true", "Cache-Control": "3600"},
        )
        if res.status_code >= 400:
            raise RuntimeError(f"upload {path} failed: HTTP {res.status_code} {res.text[:200]}")

    async def download(self, path: str) -> bytes:
        res = await self._client.get(f"{self._base}/object/{BUCKET}/{path}", headers=self._headers)
        if res.status_code >= 400:
            raise RuntimeError(f"download {path} failed: HTTP {res.status_code}")
        return res.content


def asset_store(
    supabase_url: str | None, secret_key: str | None, client: httpx.AsyncClient
) -> AsyncSupabaseStorage | None:
    """The bucket client when Storage is configured, else None (the illustrating step then
    waits with a clear error instead of drawing images it can't keep)."""
    if not supabase_url or not secret_key:
        return None
    return AsyncSupabaseStorage(supabase_url, secret_key, client)


class MemoryStorage:
    """In-memory AssetStore for tests and dry runs."""

    def __init__(self, files: dict[str, bytes] | None = None) -> None:
        self.files: dict[str, bytes] = dict(files or {})
        self.types: dict[str, str] = {}

    async def upload(self, path: str, data: bytes, content_type: str) -> None:
        self.files[path] = data
        self.types[path] = content_type

    async def download(self, path: str) -> bytes:
        if path not in self.files:
            raise RuntimeError(f"download {path} failed: not found")
        return self.files[path]
