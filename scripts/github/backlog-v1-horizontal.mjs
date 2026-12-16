// Single source of truth for the CrowdComic backlog.
// Used by create-issues.mjs (GitHub issues + project) and render-backlog.mjs (docs/BACKLOG.md).
// `deps` reference other items' `key`; they are rendered as "Depends on #N" once numbers are known.

export const MILESTONES = [
  { title: "M0 Foundations", description: "Repo, tooling, accounts, CI. Exit: CI green, Supabase linked, both apps deploy a hello build." },
  { title: "S Spikes", description: "De-risk image generation, visual style, narrative prompt and scheduler. Exit: decisions backed by data." },
  { title: "M1 Reader", description: "Anonymous reading of a seeded comic. Exit: published pages readable on Vercel with bubbles and history." },
  { title: "M2 Auth & Submissions", description: "Logged-in users submit one moderated idea per round. Exit: duplicates rejected by DB; anonymous visitors see a locked input." },
  { title: "M3 AI Pipeline", description: "A manual pipeline run turns ideas into a published page. Exit: reviewed → clustered → scripted → illustrated → published." },
  { title: "M4 Automation & Budget", description: "Fully automatic daily cycle with cost guards. Exit: a 24 h round closes and publishes unattended; budget exhaustion degrades gracefully." },
  { title: "M5 Admin & Hardening", description: "Operable and safe in public. Exit: admin panel, rate limits, security review, free-tier risks validated." },
  { title: "M6 Launch & Portfolio", description: "Measurable, explainable project. Exit: eval results, cost report, README/ADRs, first public comic." },
];

export const LABELS = [
  { name: "type:feature", color: "1d76db", description: "New functionality" },
  { name: "type:chore", color: "c5def5", description: "Setup, tooling, maintenance" },
  { name: "type:spike", color: "fbca04", description: "Time-boxed research / experiment" },
  { name: "type:security", color: "b60205", description: "Security or abuse prevention" },
  { name: "type:docs", color: "0075ca", description: "Documentation" },
  { name: "type:decision", color: "5319e7", description: "Product/technical decision to make" },
  { name: "area:frontend", color: "bfdadc", description: "React app" },
  { name: "area:backend", color: "bfd4f2", description: "FastAPI app" },
  { name: "area:db", color: "d4c5f9", description: "Postgres schema, RLS, migrations" },
  { name: "area:ai", color: "f9d0c4", description: "Model providers, prompts, evals" },
  { name: "area:pipeline", color: "fef2c0", description: "Round state machine / tick" },
  { name: "area:infra", color: "e4e669", description: "Hosting, CI, accounts" },
  { name: "manual-setup", color: "ededed", description: "Needs a human with account access" },
  { name: "mvp", color: "0e8a16", description: "Required for the first release" },
  { name: "future", color: "cccccc", description: "Post-MVP improvement" },
];

const arch = (s) => `\n\n_Ref: [docs/ARCHITECTURE.md §${s}]({{ARCH_URL}})_`;

export const ITEMS = [
  // ───────────────────────── M0 Foundations ─────────────────────────
  {
    key: "M0-1", milestone: "M0 Foundations", labels: ["type:chore", "area:infra", "mvp"],
    title: "Initialize monorepo structure and conventions",
    body: `Create the monorepo skeleton described in the architecture.

**Tasks**
- [ ] \`frontend/\`, \`backend/\`, \`supabase/\`, \`docs/\`, \`.github/workflows/\`
- [ ] Root README (short pitch + local dev quick start), LICENSE, \`.gitignore\` (incl. \`.env*\`), \`.editorconfig\`
- [ ] \`.env.example\` files per app listing every variable (no values)
- [ ] Branch protection on \`main\` (PR + green CI)

**Acceptance criteria**
- Fresh clone + README steps reach a running "hello" for both apps.
- No secrets in the repo; \`.env\` is ignored.` + arch("3"),
  },
  {
    key: "M0-2", milestone: "M0 Foundations", labels: ["type:chore", "area:backend", "mvp"], deps: ["M0-1"],
    title: "Scaffold FastAPI backend (uv, ruff, mypy, pytest)",
    body: `**Tasks**
- [ ] \`uv\` project, Python 3.12, package \`crowdcomic\` with modules \`api, pipeline, ai, budget, moderation, db\`
- [ ] \`pydantic-settings\` config (env-driven, fails fast on missing secrets in prod)
- [ ] \`GET /health\` (no DB) and \`GET /health/db\`
- [ ] Async \`psycopg\` 3 pool pointed at Supabase pooler
- [ ] ruff, mypy (strict on new code), pytest + coverage
- [ ] JSON structured logging with request id

**Acceptance criteria**
- \`uv run pytest\` and \`uv run mypy\` pass; \`/health\` returns 200.` + arch("3"),
  },
  {
    key: "M0-3", milestone: "M0 Foundations", labels: ["type:chore", "area:frontend", "mvp"], deps: ["M0-1"],
    title: "Scaffold React + TypeScript frontend (Vite, Tailwind, Router, TanStack Query)",
    body: `**Tasks**
- [ ] Vite React TS template, strict \`tsconfig\`
- [ ] Tailwind, React Router, TanStack Query, \`@supabase/supabase-js\`
- [ ] eslint + prettier + vitest + Testing Library
- [ ] Typed env access (\`VITE_SUPABASE_URL\`, \`VITE_SUPABASE_ANON_KEY\`, \`VITE_API_URL\`, \`VITE_TURNSTILE_SITE_KEY\`)

**Acceptance criteria**
- \`npm run build\`, \`npm run lint\`, \`npm test\` pass.`,
  },
  {
    key: "M0-4", milestone: "M0 Foundations", labels: ["type:chore", "area:infra", "mvp"], deps: ["M0-2", "M0-3"],
    title: "CI pipeline: lint, typecheck, test, secret scan",
    body: `GitHub Actions workflow on PR and push to \`main\`.

**Tasks**
- [ ] Backend job: ruff, mypy, pytest
- [ ] Frontend job: eslint, tsc, vitest, build
- [ ] DB job: \`supabase db lint\` + migration apply against a local Supabase (later issues add RLS tests)
- [ ] gitleaks secret scan
- [ ] Cache uv / npm

**Acceptance criteria**
- A PR shows all checks; failing lint blocks merge.`,
  },
  {
    key: "M0-5", milestone: "M0 Foundations", labels: ["type:chore", "area:db", "area:infra", "manual-setup", "mvp"], deps: ["M0-1"],
    title: "Create Supabase project and link the CLI",
    body: `**Manual steps (owner)**
- [ ] Create a Free project (pick a region close to the expected audience)
- [ ] Enable extensions: \`vector\`, \`pg_cron\`, \`pg_net\`
- [ ] \`supabase login\` + \`supabase link --project-ref …\`
- [ ] Record URL + publishable/anon key (frontend) and DB pooler URL + secret key (backend) in the respective platform env settings, **never in git**

**Repo**
- [ ] \`supabase/config.toml\`, empty \`migrations/\`, \`seed.sql\`
- [ ] Doc: local dev with \`supabase start\`

**Acceptance criteria**
- \`supabase db push\` works from a dev machine; local stack starts.` + arch("8"),
  },
  {
    key: "M0-6", milestone: "M0 Foundations", labels: ["type:chore", "area:infra", "manual-setup", "mvp"], deps: ["M0-3"],
    title: "Connect Vercel to the repo and deploy the frontend",
    body: `**Manual steps (owner)**
- [ ] Import the GitHub repo in Vercel (grants the Vercel GitHub App access to this repo only)
- [ ] Root directory \`frontend/\`, framework Vite
- [ ] Set env vars for Production and Preview
- [ ] SPA rewrite (\`vercel.json\`) so deep links work

**Acceptance criteria**
- Push to \`main\` deploys; PRs get preview URLs.` + arch("8"),
  },
  {
    key: "M0-7", milestone: "M0 Foundations", labels: ["type:chore", "area:infra", "manual-setup", "mvp"], deps: ["M0-2"],
    title: "Connect Render to the repo and deploy the backend",
    body: `**Manual steps (owner)**
- [ ] Sign in to Render with GitHub; grant access to this repo only
- [ ] Web Service (Free), root \`backend/\`, start: \`uvicorn crowdcomic.main:app --host 0.0.0.0 --port $PORT\`
- [ ] Health check path \`/health\`
- [ ] Env vars: DB URL, Supabase JWKS URL, AI keys, \`TICK_SECRET\`, \`IP_HASH_SALT\`, CORS origin

**Acceptance criteria**
- Push to \`main\` deploys; \`/health\` reachable from the Vercel app (CORS restricted to the Vercel domain + localhost).

**Note:** Google Cloud Run is the fallback if cold starts hurt (decision D17).` + arch("3"),
  },
  {
    key: "M0-8", milestone: "M0 Foundations", labels: ["type:chore", "area:ai", "manual-setup", "mvp"],
    title: "Create AI provider accounts, API keys and provider-side spend limits",
    body: `Defense in depth: provider-side caps back up the backend budget guard.

**Manual steps (owner)**
- [ ] Anthropic Console: API key, monthly spend limit (~$10)
- [ ] OpenAI: API key, small prepaid credit (embeddings), usage limit (~$5); moderation is free
- [ ] Google AI Studio: paid-tier project key for image generation, budget alert (~$15)
- [ ] Image-provider account if spike S1 picks a non-Google model (e.g. fal.ai)
- [ ] Store keys only in Render env vars + local git-ignored \`.env\`

**Acceptance criteria**
- A smoke script (run locally) calls each provider once and prints the cost.` + arch("8"),
  },
  {
    key: "M0-9", milestone: "M0 Foundations", labels: ["type:docs", "mvp"], deps: ["M0-1"],
    title: "Record initial Architecture Decision Records (ADRs)",
    body: `Explainable decisions are a core portfolio goal.

**ADRs to write (docs/adr/)**
- [ ] 0001 Modular monolith instead of microservices
- [ ] 0002 Rounds table as job queue + pg_cron tick (vs. Celery/Redis/GitHub Actions cron)
- [ ] 0003 Reads straight from Supabase via RLS; writes only through FastAPI
- [ ] 0004 Deterministic winner selection (code, not LLM)
- [ ] 0005 Bubbles rendered by frontend, not image model
- [ ] 0006 Thin provider adapters instead of LiteLLM
- [ ] 0007 Task-based model routing` + arch("1"),
  },

  // ───────────────────────── Spikes ─────────────────────────
  {
    key: "S1", milestone: "S Spikes", labels: ["type:spike", "area:ai", "mvp"], deps: ["M0-8", "S2"],
    title: "Spike: image model bake-off for consistent stick-figure panels",
    body: `Choose the panel image model with data (decision D2). **Time-box: 1 day, budget ≤ $5.**

**Candidates** (verify current prices on the official pages first; Dec 2026 figures came from aggregators)
- Gemini 3.1 Flash Image ("Nano Banana 2") @ 0.5K and 1K (~$0.045–0.067)
- Gemini 3.1 Flash Lite Image (~$0.034)
- FLUX.1 Kontext Pro via fal.ai (~$0.04)
- OpenAI gpt-image-2 @ low quality (price unverified; gpt-image-1-mini is deprecated)

**Method**
- [ ] Fixed style preamble + character sheet from S2 as reference image(s)
- [ ] 3 scripted panels × 4 models × 3 runs
- [ ] Score 1–5: character consistency, style adherence, empty top band for bubbles, unwanted text, composition; record cost + latency
- [ ] Write results table to \`docs/spikes/S1-image-models.md\`

**Acceptance criteria**
- Model chosen and recorded as an ADR; \`config/models.yaml\` default updated.` + arch("4"),
  },
  {
    key: "S2", milestone: "S Spikes", labels: ["type:spike", "area:ai", "mvp"],
    title: "Spike: define the stick-figure style guide and first comic's characters",
    body: `**Tasks**
- [ ] Draft the style preamble (line weight, palette, background rules, "no text, no bubbles", empty top band)
- [ ] Draft the first comic premise + 2–3 characters, each with **1–2 bold color-coded identifiers** (e.g. red scarf, yellow antenna)
- [ ] Produce a character reference sheet (AI-generated or hand-drawn)
- [ ] Store in \`docs/comics/<slug>/\`

**Acceptance criteria**
- The owner approves the style guide + sheet; it is used as input to S1.` + arch("2.4"),
  },
  {
    key: "S3", milestone: "S Spikes", labels: ["type:spike", "area:ai", "mvp"], deps: ["M0-8"],
    title: "Spike: narrative script prompt + JSON schema prototype (Sonnet 5.5 vs Opus 5.5)",
    body: `**Tasks**
- [ ] Pydantic schema: page { panels[3] { characters, setting, action, camera, bubbles[{speaker, text ≤15 words, kind}] }, caption, summary ≤80 words, continuity_notes }
- [ ] System prompt with untrusted-ideas handling and pacing ("page n of 10")
- [ ] 5 fixture scenarios (incl. prompt-injection idea, finale page)
- [ ] Run with \`claude-sonnet-5-5\` and \`claude-opus-5-5\` (structured outputs, effort medium); log tokens + cost
- [ ] Blind-rate coherence, continuity, brevity

**Acceptance criteria**
- Prompt + schema committed under \`docs/prompts/\`; preliminary D1 recommendation written.` + arch("2.3"),
  },
  {
    key: "S4", milestone: "S Spikes", labels: ["type:spike", "area:infra", "area:pipeline", "mvp"], deps: ["M0-5", "M0-7"],
    title: "Spike: validate pg_cron + pg_net → Render tick, and free-tier sleep behaviour",
    body: `**Tasks**
- [ ] pg_cron job every 10 min calling a dummy \`/internal/tick\` with a secret header stored in Supabase Vault
- [ ] Observe for 48 h: delivery rate, Render cold-start latency, whether the instance stays warm
- [ ] Check \`net._http_response\` for failures; document pruning of \`cron.job_run_details\`

**Acceptance criteria**
- Findings in \`docs/spikes/S4-scheduler.md\`; go/no-go for pg_cron (fallback: Cloud Scheduler / external cron).` + arch("2.1"),
  },

  // ───────────────────────── M1 Reader ─────────────────────────
  {
    key: "M1-1", milestone: "M1 Reader", labels: ["type:feature", "area:db", "mvp"], deps: ["M0-5"],
    title: "DB migration: core schema (profiles, comics, characters, rounds, pages, panels, app_settings)",
    body: `Implement the schema from the architecture doc (submissions, clusters and ai_usage come in later issues).

**Tasks**
- [ ] Enums, tables, constraints: \`unique(comic_id, page_number)\`, \`unique(comic_id, target_page_number)\`, partial unique index *one open round per comic*
- [ ] \`profiles\` auto-created by trigger on \`auth.users\` insert
- [ ] Seed \`app_settings\` defaults
- [ ] \`updated_at\` triggers

**Acceptance criteria**
- Migration applies cleanly locally and in CI; constraint tests prove duplicate pages/open rounds are rejected.` + arch("5"),
  },
  {
    key: "M1-2", milestone: "M1 Reader", labels: ["type:security", "area:db", "mvp"], deps: ["M1-1"],
    title: "RLS policies for public reading + automated RLS tests",
    body: `**Tasks**
- [ ] Enable RLS on every table (default deny)
- [ ] anon/auth: select active/completed comics, published pages + their panels, \`public_rounds\` view (no internal columns)
- [ ] Profiles: own row only
- [ ] pgTAP (or SQL) tests run in CI: anon cannot read unpublished pages, ai_usage, app_settings, other users' rows

**Acceptance criteria**
- Tests pass in CI; a manual check with the anon key confirms only public data is visible.` + arch("5"),
  },
  {
    key: "M1-3", milestone: "M1 Reader", labels: ["type:feature", "area:db", "area:infra", "mvp"], deps: ["M0-5"],
    title: "Storage bucket for comic assets with path conventions",
    body: `**Tasks**
- [ ] Public-read bucket \`comic-assets\`; writes only via service role
- [ ] Path convention \`comic/{comic_id}/page/{n}/panel/{k}.webp\`, \`comic/{comic_id}/refs/{character}.webp\` (deterministic → retries overwrite, never duplicate)
- [ ] Max object size limit, allowed MIME \`image/webp\`, \`image/png\`
- [ ] Cache-control headers

**Acceptance criteria**
- Upload via backend helper works; public URL renders; anon upload is rejected.` + arch("2.2"),
  },
  {
    key: "M1-4", milestone: "M1 Reader", labels: ["type:feature", "area:db", "mvp"], deps: ["M1-1", "M1-3", "S2"],
    title: "Seed the first comic: story bible, characters, page 1",
    body: `**Tasks**
- [ ] Script (\`backend/scripts/seed_comic.py\`) that creates comic, characters, uploads reference sheet + page-1 panels, inserts page 1 (published) and opens round 1
- [ ] Idempotent (safe to re-run)

**Acceptance criteria**
- Local and production DB show one active comic with page 1 and an open round.`,
  },
  {
    key: "M1-5", milestone: "M1 Reader", labels: ["type:feature", "area:frontend", "mvp"], deps: ["M0-3", "M1-2"],
    title: "Frontend data layer: Supabase client and typed query hooks",
    body: `**Tasks**
- [ ] Generate DB types (\`supabase gen types typescript\`)
- [ ] Hooks: \`useActiveComic\`, \`usePages(comicId)\`, \`usePage(comicId, n)\`, \`useCurrentRound(comicId)\`
- [ ] Error + loading states; stale times tuned (pages immutable → long cache)

**Acceptance criteria**
- Hooks unit-tested with a mocked client.`,
  },
  {
    key: "M1-6", milestone: "M1 Reader", labels: ["type:feature", "area:frontend", "mvp"], deps: ["M1-5"],
    title: "Comic page viewer with SVG speech-bubble renderer",
    body: `Render panels and overlay bubbles programmatically (no text in images).

**Tasks**
- [ ] Panel layout: 3 panels — vertical stack on mobile, row on desktop (D11)
- [ ] \`<SpeechBubble>\` SVG component: speech / thought / caption kinds, auto-wrap, font-size fit, tail toward \`anchor_x\`
- [ ] Bubbles placed in the reserved top band; caption box above/below panels
- [ ] Alt text from \`panels.alt_text\`
- [ ] Visual regression snapshots for a few fixtures

**Acceptance criteria**
- Long and short dialogue both render legibly at 360 px and 1440 px widths.` + arch("2.4"),
  },
  {
    key: "M1-7", milestone: "M1 Reader", labels: ["type:feature", "area:frontend", "mvp"], deps: ["M1-6"],
    title: "Page history navigation and deep links",
    body: `**Tasks**
- [ ] Routes \`/\` (latest page of active comic), \`/c/:slug/p/:n\`
- [ ] Prev/next, page index (thumbnails), keyboard ← →
- [ ] "Start from the beginning" entry point

**Acceptance criteria**
- Every published page is reachable and shareable by URL.`,
  },
  {
    key: "M1-8", milestone: "M1 Reader", labels: ["type:feature", "area:frontend", "mvp"], deps: ["M1-5"],
    title: "Countdown to next page",
    body: `**Tasks**
- [ ] Countdown from \`rounds.closes_at\`; correct for client clock skew (server time from a lightweight endpoint or response \`Date\` header)
- [ ] States: open (countdown), processing ("The crowd has spoken — drawing the next page…"), waiting_budget ("delayed"), completed
- [ ] Refetch round status when countdown hits zero

**Acceptance criteria**
- Unit tests for formatting and skew correction.`,
  },
  {
    key: "M1-9", milestone: "M1 Reader", labels: ["type:feature", "area:frontend", "mvp"], deps: ["M1-6", "M1-7"],
    title: "Accessibility and responsive polish for the reader",
    body: `- [ ] Keyboard navigation, focus states, ARIA labels; bubbles readable by screen readers (dialogue as text)
- [ ] Lighthouse a11y ≥ 95, performance ≥ 90 on mobile
- [ ] WebP images with width/height to avoid layout shift`,
  },

  // ───────────────────────── M2 Auth & Submissions ─────────────────────────
  {
    key: "M2-1", milestone: "M2 Auth & Submissions", labels: ["type:security", "area:infra", "manual-setup", "mvp"], deps: ["M0-5", "M0-6"],
    title: "Configure Supabase Auth: email confirmation, Turnstile, redirects, SMTP/OAuth",
    body: `Depends on decision D3.

**Manual steps (owner)**
- [ ] Enable email confirmation; site URL + redirect URLs (Vercel prod, localhost)
- [ ] Create Cloudflare Turnstile widget; enable CAPTCHA in Supabase Auth
- [ ] Custom SMTP (e.g. Resend free tier) — Supabase's built-in SMTP is for testing only
- [ ] Optional: Google / GitHub OAuth provider
- [ ] Note: Turnstile hostname list doesn't cover Vercel preview subdomains — document workaround

**Acceptance criteria**
- Sign-up → confirmation email → sign-in works in production.` + arch("6.1"),
  },
  {
    key: "M2-2", milestone: "M2 Auth & Submissions", labels: ["type:feature", "area:frontend", "mvp"], deps: ["M2-1", "M1-5"],
    title: "Frontend auth UI: sign up, sign in, sign out, confirm-email state",
    body: `- [ ] Modal/page with email+password (+ OAuth buttons if enabled) and Turnstile widget
- [ ] Session handling via supabase-js; header shows user / sign-out
- [ ] "Check your inbox" and "email not confirmed" states
- [ ] Return the user to the comic page after auth

**Acceptance criteria**
- E2E test (Playwright, local Supabase) for sign-up → sign-in.`,
  },
  {
    key: "M2-3", milestone: "M2 Auth & Submissions", labels: ["type:security", "area:backend", "mvp"], deps: ["M0-2", "M2-1"],
    title: "Backend JWT verification and current-user dependency",
    body: `- [ ] Verify Supabase access tokens against JWKS (cache keys, validate \`aud\`, \`exp\`, \`iss\`)
- [ ] \`CurrentUser\` dependency loads profile; rejects banned users and unconfirmed emails
- [ ] \`require_admin\` dependency (role = admin)

**Acceptance criteria**
- Unit tests: expired, wrong issuer, tampered, unconfirmed, banned → 401/403.` + arch("6.1"),
  },
  {
    key: "M2-4", milestone: "M2 Auth & Submissions", labels: ["type:feature", "area:db", "mvp"], deps: ["M1-1"],
    title: "DB migration: submissions table with one-idea-per-round constraint",
    body: `- [ ] \`submissions\` per architecture (incl. \`embedding vector(1536)\`, \`body_norm\`, \`ip_hash\`)
- [ ] **\`unique (round_id, user_id)\`** — the authoritative one-per-round guarantee
- [ ] RLS: authenticated users can select **their own** rows only; no client inserts
- [ ] Index for exact-duplicate lookup \`(round_id, body_norm)\`

**Acceptance criteria**
- Concurrency test: two simultaneous inserts for the same user/round → exactly one succeeds.` + arch("5"),
  },
  {
    key: "M2-5", milestone: "M2 Auth & Submissions", labels: ["type:feature", "area:ai", "area:backend", "mvp"], deps: ["M0-2", "M0-8"],
    title: "Moderation module: rule checks + OpenAI omni-moderation adapter",
    body: `- [ ] Rules: length bounds (configurable \`max_idea_chars\`), URL/email/phone detection, repeated chars, Unicode normalization, exact-duplicate in round
- [ ] OpenAI \`omni-moderation-latest\` adapter returning category scores + \`Usage\`
- [ ] Threshold config → \`accepted\` / \`needs_review\` / \`rejected\` (violence thresholds tuned for fiction; sexual/minors & hate strict)
- [ ] User-facing rejection reasons that don't leak thresholds

**Acceptance criteria**
- Unit tests with fixture ideas ("the knight slays the dragon" → accepted or needs_review, explicit content → rejected).` + arch("4"),
  },
  {
    key: "M2-6", milestone: "M2 Auth & Submissions", labels: ["type:feature", "area:backend", "mvp"], deps: ["M2-3", "M2-4", "M2-5"],
    title: "Submission endpoint: POST /api/rounds/{id}/submissions",
    body: `- [ ] Validate: round open & \`now < closes_at\`, rules, moderation
- [ ] Insert; map unique violation → **409 "You already shared an idea this round"**
- [ ] \`GET /api/rounds/{id}/submissions/me\` for the form state
- [ ] Rejected-slot policy per decision D6
- [ ] No embeddings, LLM or image calls on this path

**Acceptance criteria**
- Integration tests: happy path, closed round, too long, duplicate user, flagged content, anonymous → 401.` + arch("2.1"),
  },
  {
    key: "M2-7", milestone: "M2 Auth & Submissions", labels: ["type:security", "area:backend", "mvp"], deps: ["M2-6"],
    title: "Rate limiting and Turnstile verification on submit",
    body: `- [ ] Token buckets per IP and per user (in-memory, single instance; interface allows Redis later)
- [ ] Limits configurable: submit 5/min/IP, general 60/min/IP
- [ ] Server-side Turnstile token verification on submit
- [ ] Salted IP hash stored with submissions; never raw IP
- [ ] 429 with \`Retry-After\`

**Acceptance criteria**
- Load test script shows limits enforced; tests cover bypass attempts (missing/invalid token).` + arch("6.1"),
  },
  {
    key: "M2-8", milestone: "M2 Auth & Submissions", labels: ["type:feature", "area:frontend", "mvp"], deps: ["M2-2", "M2-6"],
    title: "Idea submission form (locked for anonymous visitors)",
    body: `- [ ] Textarea with live character counter (limit from \`app_settings\`)
- [ ] Anonymous: disabled input + message "Sign in to help decide what happens next" + sign-in / create-account CTA
- [ ] Logged in & already submitted: show their idea + "come back when the page is published"
- [ ] Error states: rejected (reason), closed, rate-limited, network
- [ ] Turnstile token attached

**Acceptance criteria**
- Component tests for all states; E2E for the happy path.`,
  },

  // ───────────────────────── M3 AI Pipeline ─────────────────────────
  {
    key: "M3-1", milestone: "M3 AI Pipeline", labels: ["type:feature", "area:ai", "area:backend", "mvp"], deps: ["M0-2"],
    title: "AI provider abstraction, task router and pricing table",
    body: `- [ ] Protocols: \`TextModel\`, \`Embedder\`, \`Moderator\`, \`ImageModel\`; common \`Usage\` record
- [ ] \`config/models.yaml\`: task → provider, model, params (max_tokens, effort, size)
- [ ] \`ai/pricing.py\`: versioned USD price table; \`estimate()\` (for reservations) and \`actual()\` (from usage)
- [ ] Fake providers for tests (deterministic outputs, configurable failures)

**Acceptance criteria**
- Swapping a model for a task is a config-only change; unit tests for cost maths.` + arch("2.5"),
  },
  {
    key: "M3-2", milestone: "M3 AI Pipeline", labels: ["type:feature", "area:ai", "mvp"], deps: ["M3-1", "M2-5"],
    title: "Text, embedding and moderation adapters (Anthropic + OpenAI)",
    body: `- [ ] Anthropic adapter (official \`anthropic\` SDK): structured outputs via \`output_config.format\`, adaptive thinking + explicit \`effort\`, \`max_tokens\` cap, refusal stop-reason handling, usage capture, typed error chain
- [ ] OpenAI embeddings adapter (\`text-embedding-3-small\`, batched)
- [ ] Move moderation adapter behind \`Moderator\`
- [ ] Timeouts + SDK retries (no hand-rolled retry loops)

**Acceptance criteria**
- Contract tests against recorded fixtures; optional live smoke test behind an env flag.`,
  },
  {
    key: "M3-3", milestone: "M3 AI Pipeline", labels: ["type:feature", "area:ai", "mvp"], deps: ["M3-1", "S1"],
    title: "Image generation adapter for the model chosen in spike S1",
    body: `- [ ] Adapter for the winning provider (e.g. \`google-genai\` Flash Image, or fal FLUX Kontext)
- [ ] Inputs: prompt, reference images, size, seed (if supported)
- [ ] Output validation (dimensions, non-empty, MIME) and WebP conversion with Pillow
- [ ] Usage → cost per image

**Acceptance criteria**
- Generates a panel from fixtures locally; fake adapter covers tests.`,
  },
  {
    key: "M3-4", milestone: "M3 AI Pipeline", labels: ["type:feature", "area:pipeline", "area:backend", "mvp"], deps: ["M1-1", "M2-4"],
    title: "Round state machine core: tick endpoint, leasing, step dispatch, retries",
    body: `- [ ] \`POST /internal/tick\` authenticated by constant-time compare of \`X-Tick-Secret\`
- [ ] Bootstrap open round for active comics without one; close due rounds
- [ ] Claim **one** round in a pipeline state with \`FOR UPDATE SKIP LOCKED\` + \`locked_until\` lease
- [ ] Dispatch one step; on error increment \`attempts\`, exponential backoff, \`failed\` after max
- [ ] Each step idempotent and < 2 min

**Acceptance criteria**
- Tests: concurrent ticks never process the same round; crash mid-step resumes on next tick.` + arch("2.2"),
  },
  {
    key: "M3-5", milestone: "M3 AI Pipeline", labels: ["type:feature", "area:pipeline", "area:ai", "mvp"], deps: ["M3-4", "M3-2"],
    title: "Pipeline step: reviewing (contextual review of borderline ideas with Haiku)",
    body: `- [ ] Batch all \`needs_review\` submissions of the round into one \`claude-haiku-5-5\` call with story context
- [ ] Structured verdict per idea: accept / reject + reason (fiction vs. real harm guidelines)
- [ ] Skip the call when there is nothing to review

**Acceptance criteria**
- Fixture tests; verdicts stored in \`submissions.moderation\`.`,
  },
  {
    key: "M3-6", milestone: "M3 AI Pipeline", labels: ["type:feature", "area:pipeline", "area:ai", "mvp"], deps: ["M3-5"],
    title: "Pipeline step: clustering and deterministic winner selection",
    body: `- [ ] DB migration: \`clusters\` table
- [ ] Embed accepted ideas in one batch; store vectors
- [ ] Agglomerative clustering (cosine, distance threshold in config) with numpy/scikit-learn
- [ ] Unique-user count per cluster in SQL; tie-break: total size → earliest first submission
- [ ] Haiku one-line labels for top 3 clusters (fallback: representative idea text)
- [ ] Zero accepted ideas → \`no_ideas\` (handled in M4-4)

**Acceptance criteria**
- Unit tests with synthetic embeddings prove grouping + winner logic; deterministic for same input.` + arch("2.2"),
  },
  {
    key: "M3-7", milestone: "M3 AI Pipeline", labels: ["type:feature", "area:pipeline", "area:ai", "mvp"], deps: ["M3-6", "S3"],
    title: "Pipeline step: scripting (context builder, narrative LLM, validation)",
    body: `- [ ] Context builder: system prompt, story bible, page summaries, previous script, pacing, winning cluster + runners-up wrapped as untrusted data
- [ ] Call narrative model (D1) with structured output; validate with Pydantic; ≤2 attempts
- [ ] Moderate the generated text before accepting
- [ ] Store in \`rounds.script\`

**Acceptance criteria**
- Prompt-injection fixture does not alter instructions; final page (n = max) resolves the story.` + arch("2.3"),
  },
  {
    key: "M3-8", milestone: "M3 AI Pipeline", labels: ["type:feature", "area:pipeline", "area:ai", "mvp"], deps: ["M3-7", "M3-3", "M1-3"],
    title: "Pipeline step: illustrating (panel prompts, references, attempts, upload)",
    body: `- [ ] Prompt = style preamble + character visual descriptors (verbatim) + panel description + "empty top band, no text"
- [ ] Attach reference images for characters present
- [ ] ≤ \`max_image_attempts_per_panel\`; persist progress per panel so retries skip finished panels
- [ ] Upload WebP to deterministic storage paths

**Acceptance criteria**
- Interrupted run resumes without regenerating completed panels.` + arch("2.4"),
  },
  {
    key: "M3-9", milestone: "M3 AI Pipeline", labels: ["type:feature", "area:pipeline", "area:db", "mvp"], deps: ["M3-8"],
    title: "Pipeline step: publishing (transactional page insert + next round)",
    body: `- [ ] One transaction: insert \`pages\` + \`panels\`, round → \`published\`, open next round (closes_at per D12) or mark comic \`completed\` at max pages
- [ ] Duplicate publish impossible (\`unique(comic_id, page_number)\`); re-run is a no-op

**Acceptance criteria**
- Test: running publish twice yields one page.`,
  },
  {
    key: "M3-10", milestone: "M3 AI Pipeline", labels: ["type:feature", "area:pipeline", "mvp"], deps: ["M3-9"],
    title: "Manual pipeline runner + end-to-end test with fake providers",
    body: `- [ ] CLI \`python -m crowdcomic.pipeline run --round <id> [--until-step]\`
- [ ] E2E test: seed comic → 20 fake submissions → run all steps with fake providers → page published
- [ ] One live run against real providers (manual, logged cost)

**Acceptance criteria**
- E2E test in CI; live run documented with cost breakdown.`,
  },

  // ───────────────────────── M4 Automation & Budget ─────────────────────────
  {
    key: "M4-1", milestone: "M4 Automation & Budget", labels: ["type:feature", "area:db", "mvp"], deps: ["M1-1"],
    title: "Cost ledger and atomic budget reservations (ai_usage)",
    body: `- [ ] Migration: \`ai_usage\` table + indexes
- [ ] SQL function \`reserve_budget(task, provider, model, estimate, comic_id, round_id)\` with advisory lock; checks daily + per-comic limits (spent + reserved)
- [ ] \`settle_usage(id, cost, tokens…)\`, \`release_usage(id, error)\`
- [ ] Release stale reservations (> 15 min)

**Acceptance criteria**
- Concurrency test: parallel reservations never exceed the limit.` + arch("5"),
  },
  {
    key: "M4-2", milestone: "M4 Automation & Budget", labels: ["type:feature", "area:backend", "area:ai", "mvp"], deps: ["M4-1", "M3-1"],
    title: "Budget guard on every paid call + kill switch + waiting_budget state",
    body: `- [ ] Wrapper in the router: reserve → call → settle/release; refuses when \`ai_enabled = false\`
- [ ] \`BudgetExceeded\` moves round to \`waiting_budget\`; tick retries after UTC midnight reset
- [ ] Hard caps: \`max_tokens\` on every LLM call, fixed image size, max ideas sent to LLM
- [ ] Free calls (moderation) still logged with cost 0

**Acceptance criteria**
- Test: with daily limit $0.01 the pipeline stops before any paid call and the reader still works.` + arch("6.2"),
  },
  {
    key: "M4-3", milestone: "M4 Automation & Budget", labels: ["type:feature", "area:infra", "area:pipeline", "mvp"], deps: ["M3-4", "S4"],
    title: "Schedule the tick with pg_cron + pg_net (secret in Supabase Vault)",
    body: `- [ ] Migration creating the cron job (every 10 min) and Vault secret reference
- [ ] \`tick_enabled\` setting respected
- [ ] Prune \`cron.job_run_details\` and \`net._http_response\` weekly

**Acceptance criteria**
- A 24 h round in staging closes and publishes with no human action.` + arch("2.1"),
  },
  {
    key: "M4-4", milestone: "M4 Automation & Budget", labels: ["type:feature", "area:pipeline", "mvp"], deps: ["M3-9"],
    title: "Round lifecycle edge cases: no ideas, failures, comic completion",
    body: `- [ ] \`no_ideas\` policy per D5 (extend once, then AI continues the story autonomously)
- [ ] \`failed\` after max attempts → admin alert (email or log-based alert)
- [ ] Comic completion at page 10 per D14
- [ ] Closing time per D12

**Acceptance criteria**
- Tests for each path.`,
  },
  {
    key: "M4-5", milestone: "M4 Automation & Budget", labels: ["type:feature", "area:frontend", "mvp"], deps: ["M1-8", "M3-6"],
    title: "Frontend: round status messaging and 'what the crowd chose'",
    body: `- [ ] Show processing / delayed (budget) / completed states
- [ ] Under each published page: winning direction label, supporter count, runner-up labels (D8)
- [ ] Show the user whether their idea was in the winning cluster

**Acceptance criteria**
- Component tests for each round status.`,
  },

  // ───────────────────────── M5 Admin & Hardening ─────────────────────────
  {
    key: "M5-1", milestone: "M5 Admin & Hardening", labels: ["type:feature", "area:backend", "mvp"], deps: ["M2-3", "M4-2"],
    title: "Admin API endpoints",
    body: `All require \`role = admin\` and write to \`admin_audit_log\`.
- [ ] Comics: create/update draft, activate, pause/resume
- [ ] Characters: upload/approve reference images
- [ ] Rounds: view status, retry step, force-close, run tick now
- [ ] Pages: unpublish (D7)
- [ ] Settings: budgets, char limit, ai_enabled, tick_enabled
- [ ] Submissions: ban user, reject idea

**Acceptance criteria**
- Non-admin → 403 for every endpoint (tested).`,
  },
  {
    key: "M5-2", milestone: "M5 Admin & Hardening", labels: ["type:feature", "area:frontend", "mvp"], deps: ["M5-1"],
    title: "Minimal admin UI",
    body: `- [ ] Route \`/admin\` guarded by role
- [ ] Panels: comic setup, current round + pipeline step, retry/force-close buttons, settings form, kill switch
- [ ] Clear confirmation dialogs for destructive actions`,
  },
  {
    key: "M5-3", milestone: "M5 Admin & Hardening", labels: ["type:feature", "area:frontend", "area:backend", "mvp"], deps: ["M5-1"],
    title: "Cost and operations dashboard",
    body: `- [ ] Spend per day / task / model / comic; cost per published page; budget remaining today
- [ ] Token and image counts, latency, failure rate per task
- [ ] Export CSV (portfolio evidence)`,
  },
  {
    key: "M5-4", milestone: "M5 Admin & Hardening", labels: ["type:security", "area:backend", "area:frontend", "mvp"], deps: ["M2-7", "M5-1"],
    title: "Security review and hardening pass",
    body: `- [ ] Secrets audit (frontend bundle contains only publishable keys), gitleaks clean
- [ ] CORS allow-list, security headers (CSP on Vercel), HTTPS only
- [ ] RLS tests extended to every table; no client write grants
- [ ] Prompt-injection test suite on scripting
- [ ] Dependency scanning (Dependabot, \`pip-audit\`, \`npm audit\`)
- [ ] Verify no unauthenticated path can trigger a paid call (route inventory)

**Acceptance criteria**
- Findings documented and fixed or ticketed.` + arch("6"),
  },
  {
    key: "M5-5", milestone: "M5 Admin & Hardening", labels: ["type:chore", "area:backend", "area:infra", "mvp"], deps: ["M3-4"],
    title: "Observability: structured logs, error tracking, failure alerts",
    body: `- [ ] Request + pipeline step logs with round id and cost
- [ ] Optional Sentry free tier for backend + frontend
- [ ] Alert (email) when a round enters \`failed\` or \`waiting_budget\``,
  },
  {
    key: "M5-6", milestone: "M5 Admin & Hardening", labels: ["type:chore", "area:infra", "mvp"], deps: ["M4-3"],
    title: "Validate free-tier operational risks and write a runbook",
    body: `- [ ] Supabase pausing: does tick traffic prevent the 7-day inactivity pause? (observe ≥ 8 days)
- [ ] Render: instance hours stay < 750/month; cold-start impact on submit
- [ ] Storage egress projection (5 GB/month) vs. page views
- [ ] Email sending limits with chosen SMTP
- [ ] Runbook: restore paused project, rotate keys, manual round recovery

**Acceptance criteria**
- \`docs/RUNBOOK.md\` committed.`,
  },

  // ───────────────────────── M6 Launch & Portfolio ─────────────────────────
  {
    key: "M6-1", milestone: "M6 Launch & Portfolio", labels: ["type:feature", "area:ai", "mvp"], deps: ["M3-7", "M2-5"],
    title: "Evaluation harness: moderation, clustering and narrative A/B",
    body: `Measurable results for the portfolio and to settle D1.
- [ ] Moderation set (~100 labelled ideas incl. harmless fictional violence) → precision/recall per stage (rules, OpenAI, Haiku)
- [ ] Clustering set (paraphrase groups) → adjusted Rand index vs. threshold
- [ ] Narrative A/B: Sonnet 5.5 vs Opus 5.5 on 10 scenarios, blind pairwise rating + cost
- [ ] Results written to \`docs/evals/\`

**Acceptance criteria**
- Reproducible via one command; costs reported.`,
  },
  {
    key: "M6-2", milestone: "M6 Launch & Portfolio", labels: ["type:docs", "mvp"], deps: ["M6-1", "M5-3"],
    title: "Portfolio documentation: README, architecture diagram, cost report, demo",
    body: `- [ ] README: pitch, screenshots/GIF, architecture diagram, model routing table, cost per page (real numbers), security model
- [ ] Link ADRs, evals, runbook
- [ ] "What I'd do at scale" section (AWS migration path)`,
  },
  {
    key: "M6-3", milestone: "M6 Launch & Portfolio", labels: ["type:chore", "manual-setup", "mvp"], deps: ["M5-4", "M5-6", "M4-3"],
    title: "Launch the first public comic",
    body: `- [ ] Final premise, bible, reference sheet approved
- [ ] Page 1 published, round 1 open, budget limits set
- [ ] Monitor the first 3 rounds daily`,
  },

  // ───────────────────────── Decisions ─────────────────────────
  {
    key: "D", milestone: "S Spikes", labels: ["type:decision", "mvp"],
    title: "Product & technical decisions log (D1–D17)",
    body: `Tick each decision when settled; record the outcome in docs/ARCHITECTURE.md §10 (and an ADR when it's technical).

- [ ] D1 Narrative model (Sonnet 5.5 vs Opus 5.5) — via M6-1/S3
- [ ] D2 Image model — via S1
- [ ] D3 Sign-up method (email+SMTP / OAuth / both)
- [ ] D4 Sock-puppet hardening level
- [ ] D5 Round with zero accepted ideas
- [ ] D6 Does a rejected idea consume the user's slot?
- [ ] D7 Publish gate (auto / admin approval / auto + unpublish)
- [ ] D8 Ideas visibility during a round
- [ ] D9 Edit/withdraw ideas
- [ ] D10 Budget-exhausted behaviour
- [ ] D11 Panels per page & layout
- [ ] D12 Round close time (rolling vs fixed UTC)
- [ ] D13 Who writes page 1 and the premise
- [ ] D14 What happens after page 10
- [ ] D15 Repo visibility
- [ ] D16 Comic language(s)
- [ ] D17 Backend host (Render vs Cloud Run)` + arch("10"),
  },

  // ───────────────────────── Future ─────────────────────────
  ...[
    ["F1", "Multiple simultaneous comics (UI + scheduling)", "Schema already supports it; add comic browser, per-comic rounds, fair tick scheduling."],
    ["F2", "Upvote existing ideas / ranked-choice voting", "Let users support an existing idea instead of writing a new one; improves signal and reduces clustering load."],
    ["F3", "Social share cards (Open Graph images per page)", "Server-rendered OG images (Next.js or an edge function) so shared links preview the page."],
    ["F4", "Server-side composited page PNG export", "Pillow/SVG compositing of panels + bubbles for download and sharing."],
    ["F5", "Programmatic SVG stick-figure renderer as budget-exhausted fallback", "LLM emits scene JSON (poses, positions, props); renderer draws it at $0 image cost (D10)."],
    ["F6", "Cost optimization: Batch APIs and model cascades", "Anthropic Message Batches / OpenAI Batch (50% off) for non-urgent steps; Haiku-draft → Sonnet-escalate cascade measured against evals."],
    ["F7", "User profiles and contribution history", "Public profile, ideas submitted, wins, badges."],
    ["F8", "User reports, moderator queue and appeals", "Report published pages/ideas; moderator role; audit trail."],
    ["F9", "Edge protection and storage migration (Cloudflare proxy, R2)", "Cloudflare in front of the API for DDoS/WAF; move assets to R2 for free egress if Supabase egress becomes a limit."],
    ["F10", "Multiple art styles and user-created comics", "Per-comic style presets; let trusted users propose new comics."],
    ["F11", "Internationalization", "UI translations; bubbles already rendered as text, so comics can be translated."],
    ["F12", "Scale-out path (AWS)", "Document and prototype: ECS/Fargate or Lambda for API, SQS for pipeline steps, EventBridge Scheduler for ticks, S3 + CloudFront for assets, RDS Postgres + pgvector."],
  ].map(([key, title, desc]) => ({
    key, milestone: null, labels: ["future"], title,
    body: `${desc}\n\n_Post-MVP. Do not start before M6 is done._`,
  })),
];
