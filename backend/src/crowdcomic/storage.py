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
