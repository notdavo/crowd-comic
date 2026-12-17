"""The tick (V9, #77): pg_cron calls POST /internal/tick every 10 minutes, and each call does a
little work. docs/ARCHITECTURE.md §2.1-2.2.

1. Open rounds past `closes_at` become `closed`.
2. One round that has pipeline work is claimed (SKIP LOCKED + lease) and **one step** runs:
   * `closed`: no ideas in play → `no_ideas` (D5 handling comes with V11), else → `reviewing`.
   * `reviewing`: first-pass moderation for ideas saved while AI was off, then one Haiku batch
     review of the borderline ones (capped per round) → `clustering`.
   * `clustering`: embed accepted ideas (stored, so a retry doesn't pay again), group them, rank by
     unique supporters, label the top 3 → `scripting` (V10 picks it up from there).
3. Budget refused (kill switch, daily or comic budget) → `waiting_budget`, resumed 30 min later.
   Any other error → retried with backoff, `failed` after 5 attempts.

Nothing here is triggered by a visitor: only the tick secret, an admin, or the CLI start it."""

import logging
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

import numpy as np

from crowdcomic.ai.service import AI
from crowdcomic.ai.types import ModelRefused, OutputTruncated
from crowdcomic.budget.ledger import BudgetRefused, RefusalCode
from crowdcomic.db.app_settings import SettingsReader
from crowdcomic.moderation.service import PendingStore, moderate_pending
from crowdcomic.pipeline import labels as labels_mod
from crowdcomic.pipeline import review as review_mod
from crowdcomic.pipeline.cluster import agglomerate, rank_groups
from crowdcomic.pipeline.store import Claimed, PgPipeline

log = logging.getLogger(__name__)

EMBED_TASK = "embedding"
EMBED_BATCH = 256
MAX_CLUSTER_IDEAS = 2000
PENDING_LIMIT = 1000

Outcome = Literal["idle", "disabled", "advanced", "waiting_budget", "retry", "failed", "lost_lease"]
_BUDGET_CODES: tuple[RefusalCode, ...] = (
    "ai_disabled",
    "daily_budget_exhausted",
    "comic_budget_exhausted",
)


@dataclass
class TickReport:
    closed: list[str] = field(default_factory=list)
    round_id: str | None = None
    step: str | None = None
    outcome: Outcome = "idle"
    status: str | None = None  # the round's status after the step
    detail: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class Pipeline:
    def __init__(
        self, store: PgPipeline, ideas: PendingStore, ai: AI, settings: SettingsReader
    ) -> None:
        self._store = store
        self._ideas = ideas
        self._ai = ai
        self._settings = settings

    async def tick(self, *, only_round: uuid.UUID | None = None) -> TickReport:
        report = TickReport()
        enabled = (await self._settings.get_many(["tick_enabled"])).get("tick_enabled", True)
        if enabled is False:
            report.outcome = "disabled"
            return report
        report.closed = [str(i) for i in await self._store.close_due(only_round)]
        claimed = await self._store.claim(only_round)
        if claimed is None:
            return report
        report.round_id, report.step = str(claimed.id), claimed.status
        await self._run(claimed, report)
        log.info("tick", extra={"tick": report.as_dict()})
        return report

    async def _run(self, r: Claimed, report: TickReport) -> None:
        try:
            next_status = await self._step(r, report)
        except BudgetRefused as exc:
            ok = await self._store.wait_for_budget(r, exc.code)
            report.outcome, report.status = (
                ("waiting_budget", "waiting_budget")
                if ok
                else (
                    "lost_lease",
                    None,
                )
            )
            report.detail["reason"] = exc.code
            return
        except Exception as exc:
            log.exception("tick step failed", extra={"round_id": str(r.id), "step": r.status})
            status = await self._store.retry_later(r, f"{r.status}: {type(exc).__name__}: {exc}")
            if status is None:
                report.outcome = "lost_lease"
            else:
                report.outcome = "failed" if status == "failed" else "retry"
                report.status = status
            report.detail["error"] = type(exc).__name__
            return
        if next_status is None:  # the step already moved the round (saved with its results)
            report.outcome, report.status = "advanced", "scripting"
            return
        ok = await self._store.advance(r, next_status)
        report.outcome, report.status = ("advanced", next_status) if ok else ("lost_lease", None)

    async def _step(self, r: Claimed, report: TickReport) -> str | None:
        if r.status == "closed":
            return "reviewing" if await self._store.live_idea_count(r.id) else "no_ideas"
        if r.status == "reviewing":
            await self._review(r, report)
            return "clustering"
        if r.status == "clustering":
            return await self._cluster(r, report)
        raise RuntimeError(f"no step for status {r.status}")

    async def _review(self, r: Claimed, report: TickReport) -> None:
        run = await moderate_pending(self._ai, self._ideas, limit=PENDING_LIMIT, round_id=r.id)
        report.detail["first_pass"] = asdict(run)
        if run.stopped in _BUDGET_CODES:
            raise BudgetRefused(run.stopped)
        if run.stopped is not None:
            raise RuntimeError(f"first-pass moderation stopped: {run.stopped}")

        items = await self._store.review_queue(r.id, review_mod.REVIEW_CAP)
        report.detail["reviewed"] = len(items)
        if not items:
            return
        story = await self._store.story(r.comic_id)
        try:
            verdicts = await review_mod.review_batch(
                self._ai, story, items, comic_id=r.comic_id, round_id=r.id
            )
        except (ModelRefused, OutputTruncated) as exc:
            # Billed, and asking again would likely end the same way: these ideas sit out.
            await self._store.record_review(r.id, [], [i.id for i in items], type(exc).__name__)
            report.detail["review_skipped"] = type(exc).__name__
            return
        answered = {v.id for v in verdicts}
        missing = [i.id for i in items if i.id not in answered]
        await self._store.record_review(r.id, verdicts, missing, "no_verdict")
        report.detail["review"] = {
            "accepted": sum(v.decision == "accept" for v in verdicts),
            "rejected": sum(v.decision == "reject" for v in verdicts),
            "no_verdict": len(missing),
        }

    async def _cluster(self, r: Claimed, report: TickReport) -> str | None:
        stored = await self._store.accepted_ideas(r.id, MAX_CLUSTER_IDEAS)
        if not stored:
            return "no_ideas"
        todo = [s for s in stored if s.embedding is None]
        vectors_by_id = {s.idea.id: s.embedding for s in stored if s.embedding is not None}
        for start in range(0, len(todo), EMBED_BATCH):
            batch = todo[start : start + EMBED_BATCH]
            vecs = await self._ai.embed(EMBED_TASK, [s.idea.body for s in batch], round_id=r.id)
            pairs = [(s.idea.id, v) for s, v in zip(batch, vecs, strict=True)]
            # Paid for: keep them even if a later part of the step fails.
            await self._store.save_embeddings(pairs)
            vectors_by_id.update(pairs)
        ideas = [s.idea for s in stored]
        matrix = np.array([vectors_by_id[i.id] for i in ideas], dtype=np.float64)
        groups = rank_groups(ideas, matrix, agglomerate(matrix))

        bodies = {i.id: i.body for i in ideas}
        top = groups[: labels_mod.LABELLED]
        top_labels = await labels_mod.label_groups(
            self._ai,
            [[bodies[x] for x in g.representative_ids] for g in top],
            comic_id=r.comic_id,
            round_id=r.id,
        )
        rest = [
            labels_mod.fallback_label(bodies[g.representative_ids[0]])
            for g in groups[labels_mod.LABELLED :]
        ]
        report.detail["clusters"] = {
            "ideas": len(ideas),
            "embedded": len(todo),
            "groups": len(groups),
            "top_supporters": [g.unique_user_count for g in top],
        }
        if not await self._store.save_clusters(r, groups, top_labels + rest, "scripting"):
            raise RuntimeError("lease lost while saving clusters")
        return None
