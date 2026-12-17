"""Anthropic text adapter (V9, #77): Claude through the official `anthropic` SDK.

Used for the borderline review and cluster labels (Haiku 5.5) now, the narrative script later.
Structured output goes through `output_config.format` (a JSON schema the answer must match);
`effort` goes in the same object. Thinking stays at the model's default (adaptive).

Billing rules for the guard: a 4xx refusal of the request, or a connection that never reached the
API, is `NotBilled`; a timeout or a 5xx may have been billed, so it is re-raised as is. A
`refusal` or `max_tokens` stop is returned (with its usage) and turned into an error by the
facade after settling."""

from collections.abc import Sequence
from typing import Any, Literal, cast

import anthropic
from anthropic.types import OutputConfigParam

from crowdcomic.ai.types import NotBilled, TextResult, Usage

Effort = Literal["low", "medium", "high", "xhigh", "max"]
_EFFORTS: Sequence[str] = ("low", "medium", "high", "xhigh", "max")


class AnthropicText:
    def __init__(
        self,
        api_key: str,
        *,
        timeout: float = 300.0,  # a two-page script can take a couple of minutes
        max_retries: int = 2,
        http_client: Any = None,  # tests pass a mock transport client
    ) -> None:
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key, timeout=timeout, max_retries=max_retries, http_client=http_client
        )

    async def aclose(self) -> None:
        await self._client.close()

    async def complete(
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        max_tokens: int,
        schema: dict[str, Any] | None = None,
        effort: str | None = None,
    ) -> TextResult:
        oc: OutputConfigParam = {}
        if effort is not None:
            if effort not in _EFFORTS:
                raise NotBilled(f"bad effort {effort!r}")
            oc["effort"] = cast(Effort, effort)
        if schema is not None:
            oc["format"] = {"type": "json_schema", "schema": schema}
        try:
            msg = await self._client.messages.create(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config=oc if oc else anthropic.omit,
            )
        except anthropic.APITimeoutError:
            raise  # may have been billed: the guard settles at the estimate
        except anthropic.APIConnectionError as exc:
            raise NotBilled(f"connect: {type(exc).__name__}") from exc
        except anthropic.APIStatusError as exc:
            # Never echo the body: it may quote the prompt (user ideas).
            if exc.status_code < 500:
                raise NotBilled(f"anthropic {exc.status_code}") from exc
            raise RuntimeError(f"anthropic {exc.status_code}") from exc
        text = "".join(b.text for b in msg.content if b.type == "text")
        usage = Usage(
            input_tokens=msg.usage.input_tokens,
            output_tokens=msg.usage.output_tokens,
            request_id=msg._request_id,
        )
        return TextResult(text=text, usage=usage, stop_reason=str(msg.stop_reason or "end_turn"))
