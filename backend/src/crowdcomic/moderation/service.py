"""Running first-pass moderation (V7, #75). Always through the AI facade, so every call is routed,
budget-checked and logged in ai_usage like any other.

AI being unavailable never refuses an idea: it is kept as needs_review (`pending`) and
`moderate_pending` checks it later (the tick's reviewing step, or an admin run)."""

import logging
import uuid
from dataclasses import dataclass
from typing import Protocol

from crowdcomic.ai.service import AI
from crowdcomic.budget.ledger import BudgetRefused
from crowdcomic.moderation.policy import Verdict, judge, pending

log = logging.getLogger(__name__)

TASK = "moderation"
BATCH = 32  # inputs per moderation request


async def moderate_idea(ai: AI, body: str, *, round_id: uuid.UUID | None = None) -> Verdict:
    try:
        [result] = await ai.moderate(TASK, [body], round_id=round_id)
    except BudgetRefused as exc:
        log.info("moderation deferred", extra={"reason": exc.code})
        return pending(exc.code)
    except Exception as exc:  # provider down, timeout, bad key: check it later instead
        log.warning("moderation failed", extra={"error": type(exc).__name__})
        return pending("error")
    return judge(result)


@dataclass(frozen=True)
class PendingIdea:
    id: uuid.UUID
    round_id: uuid.UUID
    body: str


class PendingStore(Protocol):
    async def pending_moderation(
        self, limit: int, round_id: uuid.UUID | None = None
    ) -> list[PendingIdea]: ...

    async def record_verdict(self, submission_id: uuid.UUID, verdict: Verdict) -> bool: ...


@dataclass
class PendingRun:
    checked: int = 0
    accepted: int = 0
    needs_review: int = 0
    rejected: int = 0
    # Why the run stopped early (ai_disabled, daily_budget_exhausted, error), or None.
    stopped: str | None = None


async def moderate_pending(
    ai: AI, store: PendingStore, *, limit: int = 200, round_id: uuid.UUID | None = None
) -> PendingRun:
    """Moderate ideas that were saved while AI was unavailable, oldest first, in batches
    (all rounds, or just `round_id`)."""
    run = PendingRun()
    ideas = await store.pending_moderation(limit, round_id)
    for start in range(0, len(ideas), BATCH):
        batch = ideas[start : start + BATCH]
        try:
            results = await ai.moderate(TASK, [i.body for i in batch], round_id=round_id)
        except BudgetRefused as exc:
            run.stopped = exc.code
            break
        except Exception as exc:
            log.warning("pending moderation failed", extra={"error": type(exc).__name__})
            run.stopped = "error"
            break
        for idea, result in zip(batch, results, strict=True):
            verdict = judge(result)
            if await store.record_verdict(idea.id, verdict):
                run.checked += 1
                setattr(run, verdict.status, getattr(run, verdict.status) + 1)
    return run
