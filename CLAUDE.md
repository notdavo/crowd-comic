# CrowdComic — context for Claude Code sessions

A comic where the community submits one idea per 24 h round. AI moderates and clusters the ideas, the code picks the most-supported cluster, an LLM writes a 3-panel script, an image model draws the panels, and the page is published. 10 pages per comic. A low-cost portfolio project.

## Where things are
- **Plan:** `docs/ARCHITECTURE.md`. Architecture, model/cost matrix, DB schema, security and budget controls, open decisions D1–D17. Read the relevant section before building a slice.
- **Backlog source of truth:** `scripts/github/backlog.mjs`. `docs/BACKLOG.md` is generated from it (`node scripts/github/render-backlog.mjs`). `node scripts/github/create-issues.mjs --repo notdavo/crowd-comic` syncs it to GitHub idempotently: it creates new issues, updates open ones, and closes superseded ones.
- **GitHub:** repo https://github.com/notdavo/crowd-comic (public) · board https://github.com/users/notdavo/projects/1 · `gh` is authed as `notdavo` with the `project` scope.
- `scripts/github/backlog-v1-horizontal.mjs` is the old layer-by-layer plan. It is kept only for history and the supersede mapping. Don't add work there.

## How to work (owner's rules)
- **Vertical slices only.** Each issue/PR delivers one feature through every layer it needs: DB migration + RLS → FastAPI endpoint → React UI → tests → deployed. Never build all the frontend first, then the API, then the backend. Every slice issue carries a Definition of Done.
- One slice = one branch = one PR that references the issue (`Closes #N`). Commit or push only when asked.
- Never put secrets in git or chat. The frontend only ever gets the Supabase publishable/anon key and the Turnstile site key.
- Paid AI calls only on the backend, only through the budget guard (slice V6 / #74), never triggered by unauthenticated requests.

## Key architecture decisions (details in ARCHITECTURE.md)
- Modular monolith: one FastAPI app (`api`, `pipeline`, `ai`, `budget`, `moderation`, `db`), Python 3.12 + uv + psycopg 3 with explicit SQL. Migrations via the Supabase CLI.
- Frontend: Vite + React + TS + Tailwind + TanStack Query. **Reads go straight to Supabase via RLS**; writes go through FastAPI.
- The `rounds` table is the job queue. pg_cron + pg_net call `POST /internal/tick` every 10 min, and each tick runs one idempotent step. No Celery/Redis.
- The winner is chosen by code (unique users per cluster). Speech bubbles are rendered by the frontend, not by the image model.
- Model routing: OpenAI omni-moderation (free) → Claude Haiku 5.5 for borderline cases. text-embedding-3-small for embeddings. Claude Sonnet 5.5 for the narrative script (vs Opus 5.5: decision D1). Panel images: OpenAI `gpt-image-2` (D2, decided 2026-12-16; S1 #11 tunes settings). **Only two AI providers, both prepaid: Anthropic + OpenAI.** Tests/dev use fake adapters (`AI_MODE=fake`).
- Hosting: Vercel Hobby, Supabase Free, Render Free. Budget defaults: $1/day, $8/comic.

## Status (2026-12-16)
- **#68 V0 done** (PR #87 merged): FastAPI `/health` + `/api/config`, `app_settings` migration (dev + prod), React home page, CI (4 required checks), `render.yaml`, `frontend/vercel.json`, `backend/scripts/smoke_ai.py` (free check). Frontend linter is **oxlint** (create-vite default), not eslint.
- **Live:** frontend https://crowd-comic.vercel.app (Vercel, root `frontend/`) · API https://crowdcomic-api.onrender.com (Render Blueprint, Oregon, free; deploys after CI passes). Vercel forwards `/api/*` and `/health` to Render (`frontend/vercel.json`), so the browser only calls its own origin; `VITE_API_URL` is unset. Both point at the **prod** Supabase project. Render env: prod session-pooler `DATABASE_URL` (`aws-0-us-west-2`), `CORS_ORIGINS`=Vercel URL, `AI_MODE=fake`.
- #8 manual part done (2026-12-16): Anthropic + OpenAI keys in local `.env`, prepaid credit loaded, monthly limits set; free `/v1/models` check passed (Haiku/Sonnet 5.5, omni-moderation, text-embedding-3-small, gpt-image-2 available). The smoke script moves into #68.
- #5 done (PR #83 merged): Supabase project `crowd-comic` (ref `hvcxkdnuxxjcuymnusnc`, us-west-2, PG 17) linked; extensions migration pushed. Data API on, auto-grant **off**, auto-RLS **on**. Owner decision: **no Docker / local stack**. Dev project `crowd-comic-dev` (ref `uejtlvtxfyzalmfofrds`, us-east-1) has the same migration; the repo stays **linked to dev**, and prod pushes need an explicit relink. Local secrets go in git-ignored `.env` (template: `.env.example`). See `docs/LOCAL_DEV.md`.
- Supabase CLI v3 (`~/.local/bin/supabase.exe`): config is `supabase/config.jsonc`; commands hit the **local** stack unless `--remote` is passed; remote SQL from an agent needs `--read-only`.
- Env is per app: `backend/.env` and `frontend/.env.local` (filled for dev; root `.env` is legacy and unused).
- Windows: uvicorn needs `--loop asyncio:SelectorEventLoop` (psycopg async); Python pinned to 3.12.15 (3.12.16 blocked by Smart App Control).
- Git workflow: trunk-based. `main` = prod; one short-lived branch + squash-merged PR per slice; no `develop` branch. `main` is **protected**: PR required, 4 CI checks must pass (strict), linear history, applies to admins too.
- **#69 V1 done** (PR #90 merged, live 2026-12-16): migration `comics_pages_panels` (profiles+trigger, comics, characters, pages, panels, column-level grants, `comic-assets` bucket) is applied on **dev and prod** (2026-12-16). Seed `python -m crowdcomic.seed` (placeholder art drawn in code, $0) has run on both. For prod: `uv run --env-file .env.prod python -m crowdcomic.seed` (git-ignored `backend/.env.prod` holds the prod secrets). Reader at `/`: `frontend/src/comic/` (SVG bubbles, `useActiveComic`/`usePage`).
- **#70 V2 done** (PR #92 merged, live 2026-12-16): routes `/`, `/c/:slug`, `/c/:slug/p/:n` (all render `HomePage`; URL helpers in `frontend/src/comic/urls.ts`), prev/next + ←/→ keys + thumbnail index in `ComicReader`. Migration `pages_published_index` (partial index, RLS unchanged) applied on **dev and prod**. Live mobile Lighthouse: perf 96–98, a11y/BP/SEO 100.
- **#71 V3 done** (PR #94 merged, live 2026-12-16): migration `rounds` (applied on **dev and prod**; prod seed opened round 2) (`round_status` enum, one-open-round partial unique index, `unique(comic_id, target_page_number)`, `pages.round_id` FK, column grants + `public_rounds` security-invoker view with `phase`). Seed opens the round for the next page (`open_next_round`, D12 = daily 18:00 UTC, ≥12 h open). `GET /api/time` (no DB, `no-store`). Frontend `src/round/` (`useCurrentRound`, `useServerOffset`, `<Countdown>`, `<RoundStatus>` under the comic header). Tests: TanStack Query notifies through the real `setTimeout`, so fake-timer tests call `notifyManager.setScheduler(queueMicrotask)`. The DB `conn` test fixture lives in `backend/tests/conftest.py`.
- **Next:** **#72**. In parallel: #10 style guide → #11 gpt-image-2 settings spike.
- Slice order: #68 → #69 → #70/#71 → #72 → #73 → #74 → #75 → #76 → #77 → #78 → #79 → #80–#82 → hardening/launch (#49–#54).
