"""OpenAI image adapter (V10, #78): `gpt-image-2` over plain REST, like the other OpenAI adapters.

Without reference images: POST /v1/images/generations (JSON). With them (the cast's reference
sheet): POST /v1/images/edits (multipart, one `image[]` part per reference). Both return the
picture as base64 in `data[0].b64_json`, with token `usage` (priced per token). WebP is asked
for directly, so nothing is converted here. Size and quality come from config/models.yaml (#11).

Billing rules for the guard: a 4xx (including a content-policy refusal of the prompt) or a
connection that never reached the API is `NotBilled`; a timeout or 5xx may have been billed."""

import base64
from collections.abc import Sequence

import httpx

from crowdcomic.ai.types import ImageResult, NotBilled, Usage

BASE = "https://api.openai.com/v1/images"
FORMAT = "webp"
COMPRESSION = 90
# One image can take a minute or two; the shared client's 30 s default is too short.
TIMEOUT = httpx.Timeout(240.0, connect=10.0)


def _int(v: object) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0


def _usage(raw: object, request_id: str | None) -> Usage:
    """OpenAI's token usage: {input_tokens, output_tokens, input_tokens_details: {text_tokens,
    image_tokens}}. Without it the call is booked at the per-image ceiling."""
    if not isinstance(raw, dict):
        return Usage(images=1, request_id=request_id)
    details = raw.get("input_tokens_details")
    details = details if isinstance(details, dict) else {}
    total_in = _int(raw.get("input_tokens"))
    image_in = _int(details.get("image_tokens"))
    text_in = _int(details.get("text_tokens")) if "text_tokens" in details else total_in - image_in
    return Usage(
        input_tokens=max(text_in, 0),
        image_input_tokens=image_in,
        output_tokens=_int(raw.get("output_tokens")),
        images=1,
        request_id=request_id,
    )


class OpenAIImage:
    def __init__(self, client: httpx.AsyncClient, api_key: str, base: str = BASE) -> None:
        self._client = client
        self._key = api_key
        self._base = base

    async def generate(
        self,
        *,
        model: str,
        prompt: str,
        size: str,
        quality: str,
        references: Sequence[bytes] = (),
    ) -> ImageResult:
        params = {
            "model": model,
            "prompt": prompt,
            "size": size,
            "quality": quality,
            "n": "1",
            "output_format": FORMAT,
            "output_compression": str(COMPRESSION),
        }
        headers = {"Authorization": f"Bearer {self._key}"}
        try:
            if references:
                files = [
                    ("image[]", (f"ref-{i}.png", data, "image/png"))
                    for i, data in enumerate(references)
                ]
                res = await self._client.post(
                    f"{self._base}/edits",
                    headers=headers,
                    data=params,
                    files=files,
                    timeout=TIMEOUT,
                )
            else:
                body: dict[str, object] = {
                    **params,
                    "n": 1,
                    "output_compression": COMPRESSION,
                }
                res = await self._client.post(
                    f"{self._base}/generations", headers=headers, json=body, timeout=TIMEOUT
                )
        except httpx.ConnectError as exc:
            raise NotBilled(f"connect: {type(exc).__name__}") from exc
        if res.status_code >= 400:
            # Never echo the body: it may quote the prompt (built from user ideas).
            if res.status_code < 500:
                raise NotBilled(f"openai images {res.status_code}")
            raise RuntimeError(f"openai images {res.status_code}")
        data = res.json()
        items = data.get("data") or []
        if not items or not items[0].get("b64_json"):
            raise RuntimeError("openai images: no image in the answer")
        return ImageResult(
            data=base64.b64decode(items[0]["b64_json"]),
            usage=_usage(data.get("usage"), res.headers.get("x-request-id")),
            mime=f"image/{FORMAT}",
        )
