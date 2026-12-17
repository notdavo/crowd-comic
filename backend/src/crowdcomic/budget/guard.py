"""Budget guard (V6, #74): reserve -> call -> settle/release, for every AI call.

Rules:
* No reservation, no call. A refusal (kill switch, daily or comic budget) raises BudgetRefused
  and the provider is never contacted.
* Success: settle at the real cost from the pricing table.
* NotBilled: the provider surely charged nothing, so the reservation is released.
* Any other failure: the outcome is unknown (a timeout may still have been billed), so the
  reservation is settled at its full estimate. Never undercount.
* If settling itself fails, the row stays `reserved`; the next reservation counts it as stale at
  its estimate after 15 min.
* Fake mode (`free=True`): the same flow (kill switch, ledger row, settle) at $0 reserved and $0
  settled, so demos and tests never use the real daily budget.
"""

import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Literal

from crowdcomic.ai.router import ModelRouter, Route
from crowdcomic.ai.types import NotBilled, Usage
from crowdcomic.budget.ledger import BudgetLedger, BudgetState, Settlement

log = logging.getLogger(__name__)

AiStatus = Literal["ok", "paused", "budget_exhausted"]


class BudgetGuard:
    def __init__(
        self,
        ledger: BudgetLedger,
        router: ModelRouter,
        provider_label: str | None = None,
        *,
        free: bool = False,
    ) -> None:
        self._ledger = ledger
        self._router = router
        # Fake mode records `fake` as the provider so the ledger never mixes fake and real spend.
        self._provider_label = provider_label
        self._free = free

    async def run[T](
        self,
        route: Route,
        estimate_usd: Decimal,
        call: Callable[[], Awaitable[tuple[T, Usage]]],
        *,
        comic_id: uuid.UUID | None = None,
        round_id: uuid.UUID | None = None,
    ) -> T:
        if self._free:
            estimate_usd = Decimal(0)
        usage_id = await self._ledger.reserve(
            task=route.task,
            provider=self._provider_label or route.provider,
            model=route.model,
            estimate_usd=estimate_usd,
            comic_id=comic_id,
            round_id=round_id,
        )
        start = time.perf_counter()

        def elapsed() -> int:
            return round((time.perf_counter() - start) * 1000)

        try:
            result, usage = await call()
        except NotBilled as exc:
            await self._safe(self._ledger.release(usage_id, f"not billed: {exc}"[:500]), usage_id)
            raise
        except Exception as exc:
            s = Settlement(cost_usd=estimate_usd, latency_ms=elapsed(), error=type(exc).__name__)
            await self._safe(self._ledger.settle(usage_id, s), usage_id)
            raise
        cost = Decimal(0) if self._free else self._router.cost(route, usage)
        if cost > estimate_usd:
            log.warning(
                "ai call cost more than reserved",
                extra={"task": route.task, "cost": str(cost), "reserved": str(estimate_usd)},
            )
        s = Settlement(
            cost_usd=cost,
            input_tokens=usage.input_tokens + usage.image_input_tokens,
            output_tokens=usage.output_tokens,
            images=usage.images,
            latency_ms=elapsed(),
            request_id=usage.request_id,
        )
        await self._safe(self._ledger.settle(usage_id, s), usage_id)
        return result

    @staticmethod
    async def _safe(op: Awaitable[bool], usage_id: int) -> None:
        try:
            if not await op:
                log.warning("ledger row was not open", extra={"usage_id": usage_id})
        except Exception:  # the result is already paid for; the stale cleanup will count it
            log.exception("ledger update failed", extra={"usage_id": usage_id})


def ai_status(state: BudgetState, next_step_usd: Decimal) -> AiStatus:
    """What readers are told: AI switched off, or not enough budget left for the next step."""
    if not state.ai_enabled:
        return "paused"
    if state.daily_limit - state.daily_used < next_step_usd:
        return "budget_exhausted"
    if state.comic_limit is not None and state.comic_limit - state.comic_used < next_step_usd:
        return "budget_exhausted"
    return "ok"
