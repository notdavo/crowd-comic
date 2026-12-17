"""The tick (V9 #77, V10 #78): pg_cron calls POST /internal/tick every 10 minutes, and each
call does a little work. docs/ARCHITECTURE.md §2.1-2.2.

1. Open rounds past `closes_at` become `closed`.
2. One round that has pipeline work is claimed (SKIP LOCKED + lease) and **one step** runs:
   * `closed`: no ideas in play → `no_ideas` (D5 handling comes with V11), else → `reviewing`.
   * `reviewing`: first-pass moderation for ideas saved while AI was off, then one Haiku batch
     review of the borderline ones (capped per round) → `clustering`.
   * `clustering`: embed accepted ideas (stored, so a retry doesn't pay again), group them, rank by
     unique supporters, label the top 3 → `scripting`.
   * `scripting`: the narrative model writes the round's pages (validated, then moderated) →
     stored on the round → `illustrating`. At most `max_script_attempts` billed attempts.
   * `illustrating`: one lettered image per page not drawn yet (concurrently), uploaded to a
     fixed path and recorded on the round as it lands, so a retry only redraws what is missing.
     At most `max_image_attempts_per_panel` billed attempts per page, then `failed`.
   * `publishing`: one transaction publishes the pages, adds new characters, keeps any change
     to the hidden plan, marks the round `published` and opens the next round (or completes
     the comic after its last page). An opening round (pages 1-2, made by `crowdcomic.story`)
     starts at `scripting` and also makes its draft comic active.
3. Budget refused (kill switch, daily or comic budget) → `waiting_budget`, resumed 30 min later.
   Any other error → retried with backoff, `failed` after 5 attempts.

Nothing here is triggered by a visitor: only the tick secret, an admin, or the CLI start it."""

import asyncio
import logging
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

import numpy as np

from crowdcomic.ai.service import AI
from crowdcomic.ai.types import ModelRefused, NotBilled, OutputTruncated
from crowdcomic.budget.ledger import BudgetRefused, RefusalCode
from crowdcomic.db.app_settings import SettingsReader
from crowdcomic.moderation.service import PendingStore, moderate_pending
from crowdcomic.pipeline import illustrate
from crowdcomic.pipeline import labels as labels_mod
from crowdcomic.pipeline import review as review_mod
from crowdcomic.pipeline import script as script_mod
from crowdcomic.pipeline.cluster import agglomerate, rank_groups
from crowdcomic.pipeline.script import RoundScript
from crowdcomic.pipeline.store import Claimed, PgPipeline, PublishedPage
from crowdcomic.storage import AssetStore

log = logging.getLogger(__name__)

EMBED_TASK = "embedding"
EMBED_BATCH = 256
MAX_CLUSTER_IDEAS = 2000
PENDING_LIMIT = 1000
DEFAULT_SCRIPT_ATTEMPTS = 2
DEFAULT_IMAGE_ATTEMPTS = 2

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


class GiveUp(Exception):
    """An attempt cap was reached: the round goes straight to `failed` for a person to look at."""


@dataclass(frozen=True)
class Next:
    status: str
    saved: bool = False  # the step already moved the round (saved with its results)


def _not_counted(exc: BaseException) -> bool:
    """Errors that cost nothing (refused before any provider call) don't use up an attempt."""
    return isinstance(exc, BudgetRefused | NotBilled)


def _setting_int(values: dict[str, Any], key: str, default: int) -> int:
    v = values.get(key, default)
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 1 else default


class Pipeline:
    def __init__(
        self,
        store: PgPipeline,
        ideas: PendingStore,
        ai: AI,
        settings: SettingsReader,
        assets: AssetStore | None = None,
    ) -> None:
        self._store = store
        self._ideas = ideas
        self._ai = ai
        self._settings = settings
        self._assets = assets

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
        except GiveUp as exc:
            log.error("round gave up", extra={"round_id": str(r.id), "step": r.status})
            ok = await self._store.fail(r, f"{r.status}: {exc}")
            report.outcome, report.status = ("failed", "failed") if ok else ("lost_lease", None)
            report.detail["error"] = str(exc)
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
        ok = next_status.saved or await self._store.advance(r, next_status.status)
        report.outcome, report.status = (
            ("advanced", next_status.status) if ok else ("lost_lease", None)
        )

    async def _step(self, r: Claimed, report: TickReport) -> Next:
        if r.status == "closed":
            return Next("reviewing" if await self._store.live_idea_count(r.id) else "no_ideas")
        if r.status == "reviewing":
            await self._review(r, report)
            return Next("clustering")
        if r.status == "clustering":
            return await self._cluster(r, report)
        if r.status == "scripting":
            return await self._script(r, report)
        if r.status == "illustrating":
            return await self._illustrate(r, report)
        if r.status == "publishing":
            return await self._publish(r, report)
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

    async def _cluster(self, r: Claimed, report: TickReport) -> Next:
        stored = await self._store.accepted_ideas(r.id, MAX_CLUSTER_IDEAS)
        if not stored:
            return Next("no_ideas")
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
        return Next("scripting", saved=True)

    async def _limits(self) -> tuple[int, int]:
        values = await self._settings.get_many(
            ["max_script_attempts", "max_image_attempts_per_panel"]
        )
        return (
            _setting_int(values, "max_script_attempts", DEFAULT_SCRIPT_ATTEMPTS),
            _setting_int(values, "max_image_attempts_per_panel", DEFAULT_IMAGE_ATTEMPTS),
        )

    async def _script(self, r: Claimed, report: TickReport) -> Next:
        max_attempts, _ = await self._limits()
        if r.script_attempts >= max_attempts:
            raise GiveUp(f"no usable script after {r.script_attempts} attempts")
        ctx = await self._store.script_context(r)
        try:
            script = await script_mod.write_script(self._ai, ctx, round_id=r.id)
        except Exception as exc:
            if not _not_counted(exc):
                await self._store.count_script_attempt(r)
            raise
        report.detail["script"] = {
            "captions": [p.caption for p in script.pages],
            "attempt": r.script_attempts + 1,
        }
        if not await self._store.save_script(r, script.model_dump(), "illustrating"):
            raise RuntimeError("lease lost while saving the script")
        return Next("illustrating", saved=True)

    def _require_assets(self) -> AssetStore:
        if self._assets is None:
            raise RuntimeError("storage not configured (SUPABASE_URL / SUPABASE_SECRET_KEY)")
        return self._assets

    def _loaded_script(self, r: Claimed) -> RoundScript:
        if r.script is None:
            raise RuntimeError("round has no script")
        return RoundScript.model_validate(r.script)

    async def _illustrate(self, r: Claimed, report: TickReport) -> Next:
        assets = self._require_assets()
        _, max_attempts = await self._limits()
        script = self._loaded_script(r)
        ctx = await self._store.script_context(r)
        art = r.panel_art
        pages = list(zip(ctx.page_numbers, script.pages, strict=True))
        todo = [(n, page) for n, page in pages if not art.get(str(n), {}).get("path")]
        for n, _ in todo:
            used = int(art.get(str(n), {}).get("attempts", 0))
            if used >= max_attempts:
                raise GiveUp(f"page {n}: no image after {used} attempts")

        refs: dict[str, bytes] = {}
        for _, page in todo:
            for path in illustrate.reference_paths(ctx, page):
                if path not in refs:
                    refs[path] = await assets.download(path)

        async def draw(n: int, page: script_mod.PageScript) -> None:
            used = int(art.get(str(n), {}).get("attempts", 0))
            try:
                img = await self._ai.image(
                    illustrate.TASK,
                    illustrate.page_prompt(ctx, script, page),
                    references=[refs[p] for p in illustrate.reference_paths(ctx, page)],
                    comic_id=r.comic_id,
                    round_id=r.id,
                )
            except Exception as exc:
                if not _not_counted(exc):
                    await self._store.record_panel(r, n, {"attempts": used + 1})
                raise
            path = illustrate.art_path(ctx, n, img.mime)
            width, height = illustrate.image_size(img.data)
            await assets.upload(path, img.data, img.mime)
            entry = {"path": path, "width": width, "height": height, "attempts": used + 1}
            if not await self._store.record_panel(r, n, entry):
                raise RuntimeError("lease lost while saving page art")

        results = await asyncio.gather(*(draw(n, p) for n, p in todo), return_exceptions=True)
        errors = [e for e in results if isinstance(e, BaseException)]
        report.detail["pages"] = {"drawn": len(todo) - len(errors), "failed": len(errors)}
        for e in errors:  # budget first: it parks the round instead of counting as an error
            if isinstance(e, BudgetRefused):
                raise e
        if errors:
            raise errors[0]
        return Next("publishing")

    async def _publish(self, r: Claimed, report: TickReport) -> Next:
        script = self._loaded_script(r)
        pages = []
        for i, ps in enumerate(script.pages):
            n = r.target_page_number + i
            entry = r.panel_art.get(str(n)) or {}
            if not entry.get("path"):
                raise RuntimeError(f"page {n} has no art")
            pages.append(
                PublishedPage(
                    page_number=n,
                    caption=ps.caption,
                    summary=ps.summary,
                    image_path=entry["path"],
                    width=int(entry["width"]),
                    height=int(entry["height"]),
                    alt_text=f"Comic page {n}, \u201c{ps.caption}\u201d, in six panels. "
                    "The full text of the page follows.",
                    transcript=ps.transcript(),
                )
            )
        ok = await self._store.publish(
            r,
            pages=pages,
            new_characters=[c.model_dump() for c in script.new_characters],
            plan_update=script.plan_update,
            now=datetime.now(UTC),
        )
        if not ok:
            raise RuntimeError("lease lost while publishing")
        report.detail["pages"] = [p.page_number for p in pages]
        return Next("published", saved=True)
