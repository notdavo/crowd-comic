"""OpenAI embeddings adapter (V9, #77): `text-embedding-3-small` over plain REST, like the
moderation adapter. POST /v1/embeddings with a list of texts returns one vector per text (each
tagged with its `index`) and `usage.prompt_tokens`, which is what gets billed."""

from collections.abc import Sequence

import httpx

from crowdcomic.ai.types import EmbedResult, NotBilled, Usage

URL = "https://api.openai.com/v1/embeddings"


class OpenAIEmbedder:
    def __init__(self, client: httpx.AsyncClient, api_key: str, url: str = URL) -> None:
        self._client = client
        self._key = api_key
        self._url = url

    async def embed(self, *, model: str, texts: Sequence[str]) -> EmbedResult:
        if not texts:
            return EmbedResult(vectors=[], usage=Usage())
        try:
            res = await self._client.post(
                self._url,
                headers={"Authorization": f"Bearer {self._key}"},
                json={"model": model, "input": list(texts), "encoding_format": "float"},
            )
        except httpx.ConnectError as exc:
            raise NotBilled(f"connect: {type(exc).__name__}") from exc
        if res.status_code >= 400:
            if res.status_code < 500:
                raise NotBilled(f"openai {res.status_code}")
            raise RuntimeError(f"openai {res.status_code}")
        data = res.json()
        items = sorted(data["data"], key=lambda d: int(d["index"]))
        vectors = [[float(x) for x in d["embedding"]] for d in items]
        if len(vectors) != len(texts):
            raise RuntimeError("embedding count mismatch")
        tokens = int((data.get("usage") or {}).get("prompt_tokens", 0))
        return EmbedResult(
            vectors=vectors,
            usage=Usage(input_tokens=tokens, request_id=res.headers.get("x-request-id")),
        )
