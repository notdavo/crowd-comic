"""Start or end a comic by hand (#12).

    uv run python -m crowdcomic.story new "BRIEF"        # Sonnet writes the bible → draft comic
    uv run python -m crowdcomic.story show SLUG [--plan]  # premise, cast (and the hidden plan)
    uv run python -m crowdcomic.story sheet SLUG [--out FILE]  # draw the cast reference sheet
    uv run python -m crowdcomic.story open SLUG           # the opening round (pages 1-2)
    uv run python -m crowdcomic.story end SLUG            # mark finished, cancel its open round
    uv run python -m crowdcomic.story close ROUND_ID      # test mode: stop taking ideas now

Then step the pages with `python -m crowdcomic.pipeline tick --round ROUND_ID`. The draft
comic goes live (active) when its opening pages publish. AI_MODE decides fake ($0) or real
(paid, budget-guarded) calls; point it at prod with `uv run --env-file .env.prod ...`."""

import argparse
import asyncio
import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from crowdcomic.ai.router import ModelRouter
from crowdcomic.ai.service import build_ai, open_adapters
from crowdcomic.budget.ledger import PgBudgetLedger
from crowdcomic.comic import reference_sheet_path
from crowdcomic.db.pool import open_pool
from crowdcomic.logging_setup import configure_logging
from crowdcomic.settings import Settings
from crowdcomic.storage import asset_store
from crowdcomic.story import genesis
from crowdcomic.story import store as db

_EXT = {"image/png": "png", "image/webp": "webp", "image/jpeg": "jpg"}


def _print(obj: Any) -> None:
    print(json.dumps(obj, indent=2, default=str, ensure_ascii=False))


async def _main(args: argparse.Namespace) -> int:
    settings = Settings()
    configure_logging("WARNING")
    if settings.database_url is None:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    print(f"ai_mode={settings.ai_mode}", file=sys.stderr)
    pool = await open_pool(settings.database_url.get_secret_value())
    try:
        await pool.wait(timeout=15)
        secret = settings.supabase_secret_key
        async with open_adapters(settings) as adapters, httpx.AsyncClient(timeout=60) as http:
            ai = build_ai(settings, PgBudgetLedger(pool), ModelRouter.load(), adapters)
            assets = asset_store(
                settings.supabase_url, secret.get_secret_value() if secret else None, http
            )

            if args.cmd == "new":
                bible = await genesis.write_bible(ai, args.brief)
                comic_id = await db.create_draft(pool, bible)
                print(f"draft comic {comic_id}", file=sys.stderr)
                _print(bible.model_dump())
                return 0
            if args.cmd == "close":
                ok = await db.close_round(pool, uuid.UUID(args.round))
                print("closed" if ok else "not open (nothing changed)")
                return 0 if ok else 1

            c = await db.comic(pool, args.slug)
            if args.cmd == "show":
                hidden = {"story_plan"} if not args.plan else set()
                _print({k: v for k, v in c.items() if k not in hidden})
                return 0
            if args.cmd == "end":
                n = await db.end_comic(pool, c["id"])
                print(f"{c['slug']}: completed, {n} open round(s) cancelled")
                return 0
            if args.cmd == "open":
                round_id = await db.open_opening(pool, c["id"], datetime.now(UTC))
                print(f"opening round {round_id} (pages 1-2, scripting)")
                return 0
            if args.cmd == "sheet":
                if assets is None:
                    print("SUPABASE_URL / SUPABASE_SECRET_KEY are required", file=sys.stderr)
                    return 2
                cast = [(m["name"], m["visual_descriptor"]) for m in c["cast"]]
                prompt = genesis.sheet_prompt(c["style_guide"], cast)
                img = await ai.image(genesis.SHEET_TASK, prompt, comic_id=c["id"])
                path = reference_sheet_path(c["slug"], _EXT[img.mime])
                await assets.upload(path, img.data, img.mime)
                await db.set_reference_sheet(pool, c["id"], path)
                if args.out:
                    await asyncio.to_thread(Path(args.out).write_bytes, img.data)
                print(f"sheet: {path}")
                return 0
            raise AssertionError(args.cmd)
    finally:
        await pool.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m crowdcomic.story")
    sub = parser.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="write a new comic's bible (draft)")
    n.add_argument("brief")
    s = sub.add_parser("show", help="print a comic")
    s.add_argument("slug")
    s.add_argument("--plan", action="store_true", help="include the hidden story plan")
    sh = sub.add_parser("sheet", help="draw the cast reference sheet")
    sh.add_argument("slug")
    sh.add_argument("--out", help="also save the image here")
    o = sub.add_parser("open", help="open the opening round (pages 1-2)")
    o.add_argument("slug")
    e = sub.add_parser("end", help="mark a comic finished")
    e.add_argument("slug")
    c = sub.add_parser("close", help="close a round's idea collection now")
    c.add_argument("round")
    args = parser.parse_args(argv)
    if sys.platform == "win32":  # psycopg's async driver needs a selector loop
        return asyncio.run(_main(args), loop_factory=asyncio.SelectorEventLoop)
    return asyncio.run(_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
