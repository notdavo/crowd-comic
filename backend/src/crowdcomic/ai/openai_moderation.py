"""OpenAI moderation adapter (V7, #75): the first real provider call. `omni-moderation-latest`
is free; the call is still routed and logged through the budget guard like every other.

Only the documented REST endpoint is used (no SDK): POST /v1/moderations with a list of texts,
returning one result per text with `flagged` and `category_scores`."""

from collections.abc import Sequence

import httpx

from crowdcomic.ai.types import Moderation, ModerationResult, NotBilled, Usage

URL = "https://api.openai.com/v1/moderations"


class OpenAIModerator:
    def __init__(self, client: httpx.AsyncClient, api_key: str, url: str = URL) -> None:
        self._client = client
        self._key = api_key
        self._url = url

    async def moderate(self, *, model: str, texts: Sequence[str]) -> ModerationResult:
        try:
            res = await self._client.post(
                self._url,
                headers={"Authorization": f"Bearer {self._key}"},
                json={"model": model, "input": list(texts)},
            )
        except httpx.ConnectError as exc:  # never reached the provider
            raise NotBilled(f"connect: {type(exc).__name__}") from exc
        if res.status_code >= 400:
            # A refused request (bad key, rate limit, bad input) is not billed; a 5xx is
            # reported as an ordinary error. Either way the body is not echoed (it may quote input).
            if res.status_code < 500:
                raise NotBilled(f"openai {res.status_code}")
            raise RuntimeError(f"openai {res.status_code}")
        data = res.json()
        results = [
            Moderation(
                flagged=bool(r.get("flagged")),
                categories={k: float(v) for k, v in (r.get("category_scores") or {}).items()},
            )
            for r in data["results"]
        ]
        if len(results) != len(texts):
            raise RuntimeError("moderation result count mismatch")
        return ModerationResult(
            results=results, usage=Usage(request_id=res.headers.get("x-request-id"))
        )
