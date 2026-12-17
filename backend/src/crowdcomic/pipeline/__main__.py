"""Run the pipeline by hand (V9, #77).

    uv run python -m crowdcomic.pipeline tick [--round ID]
    uv run python -m crowdcomic.pipeline run ROUND_ID [--close-now]
    uv run python -m crowdcomic.pipeline status ROUND_ID [--script]

`run` repeats ticks for one round until it has nothing left to do (`published`, `no_ideas`,
`waiting_budget`, `failed` or a backoff). `--close-now` ends the round's idea collection first.
AI_MODE from the environment decides fake ($0) or real (paid, budget-guarded) calls. Point it at
prod with `uv run --env-file .env.prod python -m crowdcomic.pipeline ...`."""

import argparse
import asyncio
import json
import sys
import uuid
from typing import Any

import httpx

from crowdcomic.ai.router import ModelRouter
from crowdcomic.ai.service import build_ai, open_adapters
from crowdcomic.budget.ledger import PgBudgetLedger
from crowdcomic.db.app_settings import PgAppSettings
from crowdcomic.db.pool import open_pool
from crowdcomic.db.submissions import PgSubmissions
from crowdcomic.logging_setup import configure_logging
from crowdcomic.pipeline.store import PgPipeline
from crowdcomic.pipeline.tick import Pipeline
from crowdcomic.settings import Settings
from crowdcomic.storage import asset_store

MAX_RUN_TICKS = 12


def _print(obj: Any) -> None:
    print(json.dumps(obj, indent=2, default=str, ensure_ascii=False))


async def _main(args: argparse.Namespace) -> int:
    settings = Settings()
    configure_logging("WARNING")
    if settings.database_url is None:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    pool = await open_pool(settings.database_url.get_secret_value())
    try:
        await pool.wait(timeout=15)
        secret = settings.supabase_secret_key
        async with open_adapters(settings) as adapters, httpx.AsyncClient(timeout=60) as http:
            router = ModelRouter.load()
            ai = build_ai(settings, PgBudgetLedger(pool), router, adapters)
            assets = asset_store(
                settings.supabase_url, secret.get_secret_value() if secret else None, http
            )
            pipeline = Pipeline(
                PgPipeline(pool), PgSubmissions(pool), ai, PgAppSettings(pool), assets
            )
            round_id = uuid.UUID(args.round) if getattr(args, "round", None) else None

            if args.cmd == "status":
                async with pool.connection() as conn:
                    cur = await conn.execute(
                        """select status::text, attempts, last_error, closes_at, next_attempt_at,
                                  (select count(*) from public.submissions s
                                    where s.round_id = r.id) as ideas,
                                  (select count(*) from public.clusters c
                                    where c.round_id = r.id) as clusters,
                                  script_attempts, panel_art, page_count, script
                             from public.rounds r where id = %s""",
                        (round_id,),
                    )
                    row = await cur.fetchone()
                if row is None:
                    print("round not found", file=sys.stderr)
                    return 1
                keys = ["status", "attempts", "last_error", "closes_at", "next_attempt_at"]
                extra = ["ideas", "clusters", "script_attempts", "panel_art", "page_count"]
                out = dict(zip([*keys, *extra, "script"], row, strict=True))
                if not args.script:
                    out.pop("script")
                _print(out)
                return 0

            if args.cmd == "tick":
                _print((await pipeline.tick(only_round=round_id)).as_dict())
                return 0

            # run
            print(f"ai_mode={settings.ai_mode}", file=sys.stderr)
            if args.close_now:
                async with pool.connection() as conn:
                    await conn.execute(
                        """update public.rounds
                              set opens_at = least(opens_at, now() - interval '1 minute'),
                                  closes_at = now()
                            where id = %s and status = 'open'""",
                        (round_id,),
                    )
            for _ in range(MAX_RUN_TICKS):
                report = await pipeline.tick(only_round=round_id)
                _print(report.as_dict())
                if report.outcome != "advanced":
                    break
            return 0
    finally:
        await pool.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m crowdcomic.pipeline")
    sub = parser.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tick", help="one tick (all rounds, or one)")
    t.add_argument("--round")
    r = sub.add_parser("run", help="tick one round until it has nothing left to do")
    r.add_argument("round")
    r.add_argument("--close-now", action="store_true", help="close its idea collection first")
    s = sub.add_parser("status", help="where a round stands")
    s.add_argument("round")
    s.add_argument("--script", action="store_true", help="also print the stored script")
    args = parser.parse_args(argv)
    if sys.platform == "win32":  # psycopg's async driver needs a selector loop
        return asyncio.run(_main(args), loop_factory=asyncio.SelectorEventLoop)
    return asyncio.run(_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
