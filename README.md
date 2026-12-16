# CrowdComic

A comic written by the crowd. Each 24 h round, everyone may submit one idea; AI moderates and
clusters the ideas, code picks the most-supported cluster, an LLM writes a 3-panel script, an
image model draws the panels, and the page is published. 10 pages per comic.

Plan and decisions: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · Backlog: [docs/BACKLOG.md](docs/BACKLOG.md) ·
Board: [GitHub project](https://github.com/users/notdavo/projects/1)

## Layout

```
frontend/   Vite + React + TS + Tailwind + TanStack Query (Vercel)
backend/    FastAPI + psycopg 3, managed with uv (Render)
supabase/   migrations/ (Postgres + RLS), config.jsonc
docs/       architecture, backlog, local dev
.github/    CI: ruff, mypy, pytest, oxlint, tsc, vitest, Playwright, supabase db lint, gitleaks
```

## Quick start

Prerequisites: [uv](https://docs.astral.sh/uv/), Node 24, Supabase CLI v3 (see
[docs/LOCAL_DEV.md](docs/LOCAL_DEV.md)). No Docker needed: local dev uses the `crowd-comic-dev`
Supabase project.

```bash
# Backend: http://localhost:8000 (docs at /docs)
cd backend
cp .env.example .env        # fill in DATABASE_URL (dev project) etc.
uv sync
uv run uvicorn crowdcomic.main:app --reload --loop asyncio:SelectorEventLoop
#   (--loop is only needed on Windows: psycopg's async driver can't use the Proactor loop)

# Frontend: http://localhost:5173
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

### Checks (the same ones CI runs)

```bash
cd backend  && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
cd frontend && npm run lint && npm run typecheck && npm test && npm run build && npm run e2e
supabase db lint --remote          # against the linked dev project
```

Backend integration tests (`-m integration`) run when `DATABASE_URL` points at a database with
the migrations applied; otherwise they skip. They only read data and roll back.

`uv run python scripts/smoke_ai.py` (in `backend/`) checks the AI keys and model access using
the free `/v1/models` endpoints only.

## Cost rules

Tests and dev use fake AI adapters (`AI_MODE=fake`). Paid AI calls happen only in the backend,
only through the budget guard, and never from an unauthenticated request.
