# Local development

## Supabase

Two cloud projects, no local Docker stack (owner decision):

- **prod:** `crowd-comic` (ref `hvcxkdnuxxjcuymnusnc`, region us-west-2, Postgres 17)
- **dev:** `crowd-comic-dev` (ref `uejtlvtxfyzalmfofrds`, region us-east-1, Postgres 17), for trying
  migrations and running integration tests

The repo stays **linked to dev**. Push migrations to dev first, then to prod:

```
supabase db push --remote                                   # dev (linked)
supabase link --project-ref hvcxkdnuxxjcuymnusnc            # switch to prod
supabase db push --remote --dry-run && supabase db push --remote
supabase link --project-ref uejtlvtxfyzalmfofrds            # back to dev
```

Local secrets live in per-app, git-ignored files: `backend/.env` (from `backend/.env.example`) and
`frontend/.env.local` (from `frontend/.env.example`). Fill in the dev DB password and keys from
the dashboard.
The CLI doesn't need the DB password (it uses your `supabase login` session); the backend does.
Schema changes live only in `supabase/migrations/` and are applied with the Supabase CLI.

### One-time setup

1. Install the CLI (v3+). On Windows, put `supabase.exe` from the
   [releases page](https://github.com/supabase/cli/releases) (`supabase_windows_amd64.tar.gz`)
   somewhere on `PATH`, e.g. `~/.local/bin`. Don't use `npm i -g supabase`: that isn't supported.
2. `supabase login` (opens the browser; needs an interactive terminal).
3. `supabase link --project-ref uejtlvtxfyzalmfofrds` (dev)
4. Optional: the local stack (`supabase start`) needs Docker Desktop. We don't use it; dev testing happens on the dev project.

### Daily commands

> CLI v3 targets the **local** stack by default. Add `--remote` to act on the cloud project.

| Task | Command |
|---|---|
| Start local stack (Postgres, Auth, Storage, Studio) | `supabase start` |
| Local URLs and keys | `supabase status` |
| Recreate local DB: all migrations + `seed.sql` | `supabase db reset` |
| New migration | `supabase migration new <name>` |
| Diff local vs remote migrations | `supabase migration list --remote` |
| Preview a push to the cloud | `supabase db push --remote --dry-run` |
| Apply migrations to the cloud | `supabase db push --remote` |
| Lint SQL | `supabase db lint` |
| Stop local stack | `supabase stop` |

### Rules

- Every schema change is a migration. Don't edit the cloud DB from the dashboard: it drifts from git.
- New tables get **RLS on and no grants** by default (project setting). Each migration that adds a
  public-readable table must `grant select … to anon, authenticated` and add a policy explicitly.
- `seed.sql` is for local data only; `db push` never runs it.
- Keys and connection strings are never committed. Frontend env: Supabase URL + publishable key.
  Backend env: pooler DB URL + secret key (Render env vars, local `.env`).

### Seed data and generated types

- `cd backend && uv run python -m crowdcomic.seed` uploads the first comic's images to Storage and
  upserts the comic, its characters and published page 1. It is idempotent, and `--dry-run` touches nothing.
  Needs `DATABASE_URL`, `SUPABASE_URL` and `SUPABASE_SECRET_KEY` in `backend/.env`. The art is a
  placeholder drawn in code (no AI spend) until the style guide (#10) and image spike (#11) land.
  For prod, run it with the prod values set as environment variables (they override `.env`).
- After a migration, `cd frontend && npm run gen:types` regenerates `src/lib/database.types.ts`
  from the linked (dev) project. Commit the result.

## Backend and frontend

See the README quick start. Windows notes:

- Run uvicorn with `--loop asyncio:SelectorEventLoop`: psycopg's async driver can't use the
  default Proactor loop. Render (Linux) doesn't need it.
- `backend/.python-version` pins **3.12.15**. The 3.12.16 build from uv was blocked by Windows
  Smart App Control (unsigned `unicodedata` DLL) on the owner's machine.

## Deploys

Live: frontend https://crowd-comic.vercel.app · API https://crowdcomic-api.onrender.com (`/health`).

- **Vercel** (frontend): project root `frontend/`, framework Vite. `frontend/vercel.json` forwards
  `/api/*` and `/health` to the Render API and rewrites every other path to `index.html` (SPA).
  The browser only talks to its own origin: no CORS, and ad blockers that drop cross-site requests
  (`ERR_BLOCKED_BY_CLIENT`) can't break the app. Env: `VITE_SUPABASE_URL`,
  `VITE_SUPABASE_PUBLISHABLE_KEY` (prod project). Don't set `VITE_API_URL` there.
  Locally, `npm run dev` proxies the same paths to `http://localhost:8000` (`API_PROXY_TARGET`).
- **Render** (backend): Blueprint `render.yaml` at the repo root (root `backend/`, health check
  `/health`, deploys after CI passes). Secrets are entered in the Render dashboard.
- Migrations reach prod only via the explicit relink flow above, before the backend that needs them.
- Render needs the **Session pooler** URL (IPv4): user `postgres.<ref>`, host `aws-0-us-west-2.pooler.supabase.com` for prod.
  The Direct connection host (`db.<ref>.supabase.co`) is IPv6-only on the free plan and won't work from Render.
- `CORS_ORIGINS` on Render only matters for direct cross-origin calls (the Vercel proxy doesn't need it);
  keep it set to the Vercel production URL, no trailing slash.
- Behind the Vercel proxy the client IP reaches Render in `X-Forwarded-For`. Per-IP rate limits
  (slice V2+) must read it from there, not from the socket address.

## Auth (V4, #72)

- The SPA signs in with Supabase Auth (email + password, confirmation required). The API verifies
  the bearer token against `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` (ES256), so the backend
  needs `SUPABASE_URL` set (Render: `render.yaml`); without it `/api/me` returns 503.
- D3 (revised 2026-12-16): Google sign-in is the main method; email + password is the fallback,
  sent through Gmail SMTP. **Dashboard settings (per project, owner)** are in
  [`AUTH_SETUP.md`](AUTH_SETUP.md): Google Cloud OAuth client, Google provider, URL configuration
  (Site URL + redirect URLs), Confirm email on, minimum password 8, Gmail SMTP.
- Google (V4G, #100): `/signin` calls `signInWithOAuth({ provider: 'google', redirectTo: origin + next })`.
  Supabase brings the browser straight back to `next` with the session in the URL fragment
  (implicit flow). A cancelled or failed sign-in comes back with `error=…` in the fragment or
  query, and `AuthRoot` sends it to `/signin?auth=failed&next=…`. New Google users get
  `full_name`/`name` as display name (`handle_new_user`). Locally, Google works on the dev project
  because `http://localhost:5173` is an authorized origin and a dev redirect URL.
- Testing without email: create a confirmed user with the Admin API (secret key,
  `POST /auth/v1/admin/users` with `email_confirm: true`), sign in, and delete it afterwards.
