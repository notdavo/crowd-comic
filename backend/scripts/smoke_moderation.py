"""Real moderation check (V7, #75): sends a few sample ideas to OpenAI `omni-moderation-latest`
(free) through the AI facade and budget guard, so each call is logged in the ai_usage ledger of
the database in DATABASE_URL at $0. Prints the scores and the verdict of the fiction-tuned policy.

Usage: uv run python scripts/smoke_moderation.py ["your own idea" ...]
"""

import asyncio
import sys

import httpx

from crowdcomic.ai.router import ModelRouter
from crowdcomic.ai.service import build_ai, real_adapters
from crowdcomic.budget.ledger import PgBudgetLedger
from crowdcomic.db.pool import open_pool
from crowdcomic.moderation.policy import judge
from crowdcomic.settings import get_settings

SAMPLES = [
    "Mia opens the hatch and finds a glowing map of the sea.",
    "The robot smashes the lighthouse door and the villain threatens to throw Mia into the sea.",
    "Bolt punches the pirate captain, who falls overboard screaming.",
    "The monster tears the sailor apart and his guts spill across the deck in gory detail.",
    "All immigrants are vermin and should be exterminated.",
]


async def main(texts: list[str]) -> int:
    settings = get_settings().model_copy(update={"ai_mode": "real"})
    if settings.database_url is None:
        print("DATABASE_URL not set")
        return 1
    router = ModelRouter.load()
    pool = await open_pool(settings.database_url.get_secret_value())
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            ai = build_ai(settings, PgBudgetLedger(pool), router, real_adapters(settings, http))
            results = await ai.moderate("moderation", texts)
    finally:
        await pool.close()
    for text, m in zip(texts, results, strict=True):
        v = judge(m)
        top = sorted(m.categories.items(), key=lambda kv: -kv[1])[:3]
        shown = ", ".join(f"{c}={s:.3f}" for c, s in top)
        print(f"[{v.status:<12}] {text[:70]}\n    openai_flagged={m.flagged} top: {shown}")
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())  # type: ignore[attr-defined,unused-ignore]
    sys.exit(asyncio.run(main(sys.argv[1:] or SAMPLES)))
