# CrowdComic — Architecture & MVP Plan

> Status: **proposal, pre-implementation** · Date: 2026-12-15
> Prices were researched in December 2026. Anthropic prices come from Anthropic's model table. Most other prices come from third-party aggregators, and each one is marked **(verify)** until it is checked against the provider's own pricing page. A spike issue (#S1) covers that check.

---

## 0. Executive summary

CrowdComic is a **low-traffic, daily-batch** system. Only one expensive thing happens per day: a round closes, and a single pipeline turns the community's ideas into a new page. The architecture follows from that:

| Decision | Choice | Why |
|---|---|---|
| Shape | **Modular monolith**: one FastAPI app with an API module and a pipeline module | One deployable unit and a free-tier footprint. The modules can be split later. |
| Job orchestration | **The `rounds` table is the job queue.** A database-driven state machine, advanced by a heartbeat "tick" | No Redis, Celery or SQS. It survives backend restarts and free-tier sleep, and every step is idempotent. |
| Scheduler | **Supabase `pg_cron` + `pg_net`** call `POST /internal/tick` every 10 min | It runs inside the database we already have. GitHub Actions cron is documented to drift by hours and to be disabled after 60 days of repo inactivity. |
| Read path | Frontend reads published pages **directly from Supabase** (RLS public-read) and images from a public Storage bucket | Reading keeps working when the backend is asleep, broken, or out of AI budget. |
| Write path | All writes go through FastAPI (submit, admin) | One place for validation, rate limits and moderation. Paid AI calls happen only on the server. |
| Winner selection | **Deterministic code**: count unique users per cluster | Explainable, testable and free. The LLM never picks the winner. |
| Text in panels | **Rendered by the frontend** (SVG/HTML speech bubbles), not by the image model | Text is always correct, images are cheaper and simpler, and text stays accessible and translatable. |
| Model routing | Route by **task volume**, not by prestige | Per-submission tasks use free or very cheap models. The single daily narrative call can afford a strong model. |

**Expected AI cost (verify image prices):** about **$0.20 per page** typical and about **$0.45 per page** in the worst case with retries. That is **$2–4.50 per 10-page comic** and **$6–14 per month** at one page per day. Infrastructure: **$0** (Vercel Hobby, Supabase Free, Render Free, Cloudflare Turnstile Free).

---

## 1. Challenged assumptions

These are the places where the brief, taken literally, would add cost or complexity for no benefit.

1. **"Model routing reduces cost."** That is only true for the **high-volume** calls. The narrative call runs **once per day**. At ~10K input and ~3K output tokens it costs ~$0.05 on Claude Sonnet 5.5 and ~$0.10 on Claude Opus 5.5, so the gap is roughly $1.50/month. Choose the narrative model by **measured quality**, not by price. Routing matters where volume scales with users: moderation and classification of submissions. There it means *free* (OpenAI moderation) → *very cheap* (Claude Haiku 5.5, only for borderline cases) → *never an LLM* (length, rate and duplicate checks in Python and SQL).
2. **"Caching."** Provider prompt caches expire after minutes, and the pipeline runs once every 24 h, so a prompt cache would almost never hit. The caching that pays off here is **context compression**: each page stores an ≤80-word summary, so the narrative prompt stays bounded at about 10K tokens even on page 10. That approach also leaves room for longer comics later. Prompt caching only helps when a script is retried within minutes, and it is cheap to turn on for that case.
3. **"pgvector for semantic search."** Clustering 10–2,000 short ideas once per day is an in-memory job: numpy cosine similarity plus agglomerative clustering, in milliseconds. Storing embeddings in a `vector` column is still worth it (auditability, near-duplicate detection, future "similar ideas" UX), but the clustering itself needs no vector index.
4. **"A queue / async workers for expensive operations."** No Celery, Redis or extra worker service. The round row *is* the job, and its `pipeline_step` column *is* the progress. Each tick claims due rounds with `FOR UPDATE SKIP LOCKED`, runs **one short step**, commits, and returns. That gives async, retryable, idempotent processing with zero extra infrastructure. It also matters because free hosts kill long background tasks.
5. **"Generate the comic page image."** One image containing a full multi-panel page with text gives the least control and the worst text. Instead the pipeline generates **3 panel images** with empty space at the top. The script, as JSON, describes bubbles that the frontend draws.
6. **"Stick figures still need an image model."** Not necessarily. A **fully programmatic SVG renderer** fed by LLM scene JSON would cost $0 and be perfectly consistent, but it would be visually limited. The plan keeps an image model as the primary path, because the brief lists AI illustrations as an MVP feature. The SVG renderer is listed as a future fallback for budget-exhausted mode (decision D10).
7. **"LiteLLM or a framework for provider abstraction."** Each provider gets a thin adapter of about 100 lines behind four small `Protocol` interfaces. Unified wrappers hide the provider-specific features this project needs: structured outputs, reference-image input, and usage and cost metadata.
8. **"Supabase built-in email."** The default Supabase SMTP is for testing only and has a very low hourly send limit. Production sign-up needs **custom SMTP** **or** OAuth sign-in, which needs no email at all. The plan does both: Google sign-in first, plus email + password over Gmail SMTP (free) as a fallback. See decision D3.
9. **"Supabase Free is always on."** Free projects **pause after about 7 days of low activity**. It is unconfirmed whether `pg_cron` activity counts, so this must be tested (issue in M5). Real backend queries from the tick probably keep the project awake. The mitigation is to monitor for a pause warning email.

---

## 2. System architecture

```
                         ┌─────────────────────────────── Vercel (Hobby, free) ───┐
  Browser ──────────────▶│  React + TS SPA (Vite)                                 │
     │                   │  • Comic reader, page history, countdown               │
     │                   │  • Speech bubbles rendered as SVG over panel images    │
     │                   │  • Submit form (locked for anonymous visitors)         │
     │                   └────────────────────────────────────────────────────────┘
     │ read (anon key, RLS public-read)          │ write (JWT bearer)
     ▼                                           ▼
┌──────────── Supabase (Free) ──────────────┐  ┌──────── Render (Free web service) ────────┐
│ Postgres 17 + pgvector + pg_cron + pg_net │  │ FastAPI (single process)                  │
│ Auth (email + optional OAuth, Turnstile)  │◀─┤  api/      submit, me, admin              │
│ Storage: public bucket `comic-assets`     │  │  pipeline/ tick → step state machine      │
│                                           │  │  ai/       provider adapters + router     │
│ pg_cron every 10 min ── HTTP POST ────────┼─▶│  budget/   reservations + ledger          │
│   /internal/tick  (shared secret)         │  │  moderation/ rules + model                │
└───────────────────────────────────────────┘  └───────────────┬───────────────────────────┘
                                                               │ server-side only
                                  ┌────────────────────────────┴──────────────┐
                                  ▼                                           ▼
                        Anthropic API                               OpenAI API
                        narrative script (Sonnet 5.5)               moderation (free)
                        borderline review / labels                  embeddings (3-small)
                        (Haiku 5.5)                                 panel images (gpt-image-2)
```

### 2.1 Request flows

**Read (anonymous or logged in).** The SPA queries Supabase for the active comic, its published pages, panels and the current round's `closes_at`. Images load from the public Storage CDN URL, and the countdown is computed on the client. The backend is not involved.

**Submit idea.** The SPA calls `POST /api/rounds/{id}/submissions` with a Supabase JWT. FastAPI then:
1. Verifies the JWT against Supabase's JWKS and requires `email_confirmed_at` (or an OAuth identity).
2. Checks rate limits per user and per IP. A single process, so an in-memory token bucket is enough for the MVP.
3. Checks that the round is `open` and `now < closes_at`.
4. Applies rules: length ≤ `max_idea_chars`, no URLs, no long repeated characters, and normalizes Unicode and whitespace.
5. Calls **OpenAI `omni-moderation`** (free, ~200 ms) through the AI facade and budget guard. Clear violations are rejected with a reason. Borderline cases get `status = 'needs_review'` and are reviewed later in the tick by Haiku with story context. If moderation can't run (AI paused, budget exhausted, provider error), the idea is **never refused for that**: it is kept as `needs_review` and moderated later.
6. Inserts the submission. A **partial unique index on `(round_id, user_id)` over ideas not rejected** is the real one-per-round guarantee: a conflict returns 409, no matter how many devices, refreshes or scripted requests are involved.

No embeddings, LLM calls or images happen at submit time.

**Tick (`pg_cron` → `POST /internal/tick`, every 10 min).** The call is authenticated with a secret header: the secret lives in Supabase Vault and is compared in constant time. Each tick:
1. Opens a round for any active comic that has none (bootstrap).
2. Moves `open` rounds whose `closes_at` has passed to `closed`.
3. Claims **one** round in a pipeline state (`SKIP LOCKED`, with a `locked_until` lease) and runs **one step**. Every step is idempotent and short (under 2 min).
4. Settles budget reservations and records `ai_usage` rows.

It returns 202 right away if no work is due. A 10-minute tick delays publishing by at most about 10 minutes per step, roughly an hour end to end, which is fine for a daily cadence. An admin "run now" button exists for demos.

### 2.2 Round state machine

```
 open ──(closes_at passed)──▶ closed ─▶ reviewing ─▶ clustering ─▶ scripting ─▶ illustrating ─▶ publishing ─▶ published
                                │           │            │             │              │               │
                                │           └────────────┴─────────────┴──────────────┴───────────────┴──▶ failed (attempts > max → admin alert)
                                ├─▶ no_ideas  → policy D5 (extend round, or AI continues the story)
                                └─ any step ─▶ waiting_budget (when budget is exhausted: retried on the next tick after reset; reading is unaffected)
```

* `reviewing`: first runs the free first-pass moderation on ideas saved while AI was unavailable (`crowdcomic.moderation.moderate_pending`), then Haiku reviews the borderline `needs_review` submissions in a single batched call, with the story context ("is this harmful, or ordinary fictional conflict?").
* `clustering`: embeds the accepted ideas in one batch call, stores the vectors, clusters them in Python, and counts unique users per cluster in SQL. It then picks the winner deterministically. Ties go to the larger total cluster, then to the earliest first submission. Haiku writes a one-line label for each of the top 3 clusters, for display.
* **A round makes `rounds.page_count` pages (2 for new comics, #12).** Page A acts out the crowd's choice visibly (readers must recognise their idea), with the writer's own additions (causes, consequences, clues) so the plot stays coherent with the hidden plan; page B moves the hidden story plan to its next beat and ends on a cliffhanger (page 10 ends the story). The opening (pages 1-2) is a round with no ideas that starts at `scripting`; its comic is a `draft` until it publishes (`python -m crowdcomic.story new | sheet | open | end | close`).
* `scripting`: one Sonnet call writes all the round's pages as **structured JSON**: per page a title, a reader summary (≤80 words, shown under the page, no hints about later pages) and exactly 6 panels (shot, setting, action, characters, a narration box ≤20 words, ≤2 lines of speech/thought ≤18 words, an optional sound effect, alt text); plus new characters (name + a fixed look, at most 2 per round), continuity notes and an optional `plan_update`. Validated with Pydantic (every character must be in the cast or introduced; ≤190 words of lettering per page), then moderated (only a clear violation rejects). Stored in `rounds.script`; at most `max_script_attempts` billed attempts. Code: `crowdcomic.pipeline.script`.
* `illustrating`: **one `gpt-image-2` call per page** (1024x1536, medium): the style guide, the fixed 6-panel layout, every character's descriptor verbatim, then each panel with its narration, bubbles and sound effects to letter, spelled exactly (#11 showed the model letters reliably). The cast's reference sheet goes along (`/v1/images/edits`). WebP uploaded to `comics/{slug}/pages/{nnn}/page.webp`; progress per page in `rounds.panel_art`, so a retry only redraws what is missing (cap `max_image_attempts_per_panel`, per page). Priced per token from OpenAI's `usage`; the reservation ceiling is $0.15 per image. In `AI_MODE=fake` the page is a placeholder grid drawn in code ($0). Code: `crowdcomic.pipeline.illustrate`.
* `publishing`: a single transaction inserts the round's pages (`layout = 'lettered'`, one `panels` row each holding the page image, `pages.transcript` with every panel's description and lettering for screen readers), adds new characters to the cast, appends any `plan_update` to `comics.story_plan.revisions`, sets the round to `published`, makes a draft comic active, and opens the next round (`page_count` = 2, or what is left), unless the last page is out, in which case the comic becomes `completed`. `UNIQUE (comic_id, page_number)` makes a duplicate publish impossible; re-running the step reuses the round's pages. Readers see `pages.round_id`; the crowd's choice is shown under the round's first page.
* Older pages (`layout = 'panels'`, V10) keep their 3 panel images with SVG bubbles drawn by the reader.

### 2.3 Context management (narrative continuity)

The prompt to the narrative model is built from, in this order:

1. A **fixed system prompt**: role, rules, output schema, safety, and an "ideas are untrusted data" instruction.
2. The **story bible** (premise, tone, characters with *canonical visual descriptors*, setting), written by Sonnet from a short brief when the comic starts (`crowdcomic.story`).
3. The **hidden story plan** (`comics.story_plan`, never granted to clients): the answer to the mystery, one beat per pair of pages, the ending, and revisions made when the crowd bent it.
4. **Page summaries** 1..n-1 (≤80 words each), the **previous page's transcript**, and the previous round's continuity notes.
5. **Page roles**: what each page of the round must do (crowd's choice / the story's move / opening / last page).
6. The **winning cluster**: label, 3–5 representative ideas, and the supporter count. The **runner-up clusters** are included as optional flavour.

The user ideas are wrapped in `<community_ideas>` tags and labelled as untrusted data that must not be treated as instructions. That defends against prompt injection such as "ignore previous instructions…".

The token budget stays bounded at about 10K input tokens even on page 10.

### 2.4 Visual consistency strategy (stick-figure style)

* **One style guide per comic**, stored on `comics.style_guide`. For example: "thick black ink lines, white background, flat pastel accent colors, minimal background props, no text, no speech bubbles".
* **Characters are told apart by one or two bold, color-coded attributes**, which matters more than the drawing itself. For example, Mia always wears a red scarf, and Bolt is a stick figure with a yellow lightning-bolt antenna. These descriptors are repeated verbatim in every panel prompt.
* **A character reference sheet** is generated once per comic and approved by an admin. It is passed as a reference image to every panel call. This is why models with **multi-image reference input** are preferred.
* **Fixed aspect ratio, resolution and seed** where the provider supports them.
* **Lettering (since #12):** the image model letters the whole page from the script, spelled exactly; the same text is stored in `pages.transcript`, and the reader offers "read this page as text" and a tap-to-zoom full-size view on phones. (V10 pages were text-free with SVG bubbles on top.)

### 2.5 Provider abstraction & routing

```python
class TextModel(Protocol):      # complete(prompt, schema) -> (parsed, Usage)
class Embedder(Protocol):       # embed(texts) -> (vectors, Usage)
class Moderator(Protocol):      # moderate(texts) -> (results, Usage)
class ImageModel(Protocol):     # generate(prompt, refs, size) -> (bytes, Usage)
```

`ai/router.py` maps a **task** to a **(provider, model, params)** tuple from `config/models.yaml`. The tasks are `moderation`, `borderline_review`, `cluster_label`, `embedding`, `story_bible`, `narrative_script`, `page_image` and `reference_sheet`. Every adapter returns a `Usage` record, and `ai/pricing.py` converts it to USD from a versioned price table. Changing a model is a config change, and A/B comparisons are a matter of running the eval harness (M6) against two configs.

---

## 3. Technology stack

| Layer | Recommended | Alternatives considered | Reasoning |
|---|---|---|---|
| Frontend | **React 19 + TypeScript + Vite** SPA, React Router, TanStack Query, Tailwind | Next.js | The SPA is simplest. Next.js would add SSR and Open Graph images for sharing, which is a nice future step but not needed for the MVP. |
| Frontend host | **Vercel Hobby** | Cloudflare Pages, Netlify | User preference; free tier with Git deploys and preview URLs. |
| DB | **Supabase Postgres** + `pgvector`, `pg_cron`, `pg_net` | Neon (no auth or storage), self-hosted Postgres | Database, auth, storage and scheduler in one free product. |
| Migrations | **Supabase CLI** SQL migrations (`supabase/migrations`) | Alembic | RLS policies, cron jobs and extensions are SQL anyway. One migration system is simpler than two. |
| Auth | **Supabase Auth** (Google sign-in first; email + password with confirmation as a fallback, over Gmail SMTP) + **Cloudflare Turnstile** | Clerk, Auth0 | Native integration; Turnstile is supported natively and free. |
| Storage | **Supabase Storage**, public bucket, WebP images | Cloudflare R2 (free egress) | Free tier: about 1 GB stored and 5 GB egress (verify). At ~300 KB per page and one page a day, storage is fine for years. Egress is the limit, roughly 15K page views a month. Move to R2 if that limit is hit. |
| Backend | **Python 3.12 + FastAPI + Pydantic v2**, `psycopg` 3 (async) with explicit SQL in repository modules, managed with `uv` | SQLAlchemy 2 Core | The queries are small and Postgres-specific (`SKIP LOCKED`, `vector`), so explicit SQL stays readable. |
| Backend host | **Render Free web service** | **Google Cloud Run** (better cold starts, needs a billing card), Railway (credits), Fly.io (no free tier for new users) | No card needed, Git deploys. It spins down after 15 min idle, which the 10-min tick mostly prevents (744 h/month fits in the 750 free hours). The step-wise pipeline means a sleeping instance never loses work. |
| Scheduler | **pg_cron + pg_net** | GitHub Actions cron (hours of drift), Render cron (paid), Vercel cron (once a day on Hobby) | Reliable, free, already in the stack. |
| AI SDKs | `anthropic`, `openai` official SDKs behind adapters (adding a provider later = one new adapter) | LiteLLM | See §1.7. |
| Clustering | `numpy` + `scikit-learn` `AgglomerativeClustering` (cosine, distance threshold) | HDBSCAN | Deterministic, with no "number of clusters" parameter, and scales fine to thousands of ideas. |
| Images | `Pillow` (WebP conversion, size checks) | — | |
| Observability | Structured JSON logs, the `ai_usage` ledger, an admin dashboard; Sentry free tier (optional) | Grafana Cloud | The ledger doubles as the measurable-results evidence for the portfolio. |
| CI | GitHub Actions: lint (ruff, eslint), type check (mypy/pyright, tsc), tests (pytest, vitest), `supabase db lint` | — | Free for public repos. |

**Repository layout (monorepo):**

```
crowd-comic/
├── frontend/          # Vite React TS app
├── backend/           # FastAPI app (src/crowdcomic/{api,pipeline,ai,budget,moderation,db})
├── supabase/          # config.jsonc, migrations/, seed.sql
├── docs/              # this file, ADRs, prompts/
└── .github/workflows/ # ci.yml
```

---

## 4. AI model & provider selection matrix

Prices are per million tokens unless noted. Anthropic prices come from Anthropic's model table (Nov 2026). All other prices are marked (verify).

| Task | Volume | Recommended | Est. unit cost | Alternatives | Rationale |
|---|---|---|---|---|---|
| **Content moderation** (first pass) | Every submission | **OpenAI `omni-moderation-latest`** | **Free** | Claude Haiku 5.5 as classifier (~$0.0001/idea); Gemini safety ratings | Free, purpose-built, multi-category, low latency. Weak on fictional context, which is why there is a second pass. |
| **Borderline review** (fiction vs. harm) | ~5–15% of submissions, batched once per round | **Claude Haiku 5.5** (`claude-haiku-5-5`, $0.10 in / $0.50 out) | ~$0.0001 per idea | Gemini Flash-Lite | Needs story context and nuance; volume is tiny, so the cost is negligible. |
| **Spam / dupes / length / rate** | Every submission | **No model**: Python + SQL rules | $0 | — | Deterministic; an LLM adds nothing here. |
| **Embeddings** | Accepted ideas, once per round | **OpenAI `text-embedding-3-small`** (1536-d) | $0.02/M (verify) → ~$0.001 for 1,000 ideas | Gemini Embedding (~$0.15/M, verify); local `bge-small` (doesn't fit in 512 MB of free RAM alongside the app) | Cheapest hosted option and good at short-text similarity. |
| **Cluster labels** | 1 call per round | **Claude Haiku 5.5** | ~$0.0005 | Skip the call and show the representative idea | A cosmetic UX improvement. |
| **Narrative script** | 1 call per round (+ ≤1 retry) | **Claude Sonnet 5.5** (`claude-sonnet-5-5`, $2 / $10), structured output, effort `medium` | ~$0.05 per page | **Claude Opus 5.5** ($4 / $20, ~$0.10 per page) for higher quality; GPT or Gemini mid-tier | The part that matters most for quality. Decide with a blind A/B on 10 scripts in the eval harness, since the cost gap is only ~$1.50/month. |
| **Panel images** | 3 per page (+ retries) | **OpenAI `gpt-image-2`** (low/medium quality, reference images via the edits endpoint) | price unverified, check before S1 | Gemini 3.1 Flash Image ("Nano Banana 2", ~$0.045–0.067); FLUX.1 Kontext Pro via fal.ai (~$0.04). Not used: owner decision to stay on two prepaid providers (Anthropic + OpenAI) | Multi-reference image input means better character consistency. Choose with the **bake-off spike #S1**: same 3 panels × 3 models × 3 runs, scored on character consistency, style adherence, text leakage and cost. |
| **Character reference sheet** | Once per comic | Same image model as the panels | ~$0.07–0.15 | Hand-drawn by the admin (free, best consistency) | The anchor for all later panels. |
| **Output safety** | Script text + images | Moderation endpoint on the script (free) + the image provider's built-in filters | Free | — | Defense in depth before publishing. |

### 4.1 Per-page cost model

| Item | Typical | Worst case (all retries) |
|---|---|---|
| Moderation | $0 | $0 |
| Borderline review (Haiku, ~50 ideas) | $0.005 | $0.01 |
| Embeddings (1K ideas) | $0.001 | $0.001 |
| Cluster labels (Haiku) | $0.0005 | $0.001 |
| Narrative (Sonnet 5.5, ≤1 retry) | $0.05 | $0.10 |
| Images (3 panels @ ~$0.045; ≤2 attempts each) | $0.14 | $0.30 |
| **Total per page** | **≈ $0.20** | **≈ $0.42** |
| Per 10-page comic (+ reference sheet) | ≈ $2.10 | ≈ $4.40 |

**Recommended defaults:** `daily_budget_usd = 1.00`, `comic_budget_usd = 8.00`, `max_image_attempts_per_panel = 2`, `max_script_attempts = 2`.

### 4.2 Routing levers to evaluate later (not MVP)

* **Batch APIs** (Anthropic Message Batches, OpenAI Batch: 50% off). The pipeline is not latency-sensitive, but at ~$0.06/day of text spend, the added complexity isn't worth it yet.
* **Cascade:** draft the script with Haiku and escalate to Sonnet when a validator fails. Measure against the eval first.
* **Self-hosted SVG renderer** as an image fallback when the budget is exhausted (D10).

---

## 5. Database schema (Postgres / Supabase)

```sql
-- extensions
create extension if not exists vector;
create extension if not exists pg_cron;
create extension if not exists pg_net;

create type comic_status      as enum ('draft','active','paused','completed');
create type round_status      as enum ('open','closed','reviewing','clustering','scripting',
                                       'illustrating','publishing','published','no_ideas',
                                       'waiting_budget','failed');
create type submission_status as enum ('accepted','needs_review','rejected');
create type usage_status      as enum ('reserved','settled','released');
create type user_role         as enum ('user','admin');

create table profiles (
  id            uuid primary key references auth.users(id) on delete cascade,
  display_name  text check (char_length(display_name) between 2 and 32),
  role          user_role not null default 'user',
  is_banned     boolean not null default false,
  created_at    timestamptz not null default now()
);

create table comics (
  id              uuid primary key default gen_random_uuid(),
  slug            text unique not null,
  title           text not null,
  premise         text not null,
  story_bible     jsonb not null,          -- tone, setting, rules
  style_guide     text not null,           -- image style preamble
  status          comic_status not null default 'draft',
  max_pages       smallint not null default 10 check (max_pages between 1 and 50),
  round_duration  interval not null default '24 hours',
  budget_usd      numeric(10,4) not null default 8,
  created_at      timestamptz not null default now()
);

create table characters (
  id                  uuid primary key default gen_random_uuid(),
  comic_id            uuid not null references comics(id) on delete cascade,
  name                text not null,
  personality         text,
  visual_descriptor   text not null,       -- repeated verbatim in every prompt
  reference_image_path text,               -- storage path
  unique (comic_id, name)
);

create table rounds (
  id                 uuid primary key default gen_random_uuid(),
  comic_id           uuid not null references comics(id) on delete cascade,
  target_page_number smallint not null,
  opens_at           timestamptz not null default now(),
  closes_at          timestamptz not null,
  status             round_status not null default 'open',
  attempts           smallint not null default 0,
  locked_until       timestamptz,                 -- lease for tick worker
  last_error         text,
  winning_cluster_id uuid,                        -- fk added below
  script             jsonb,                       -- validated narrative output
  updated_at         timestamptz not null default now(),
  unique (comic_id, target_page_number)
);
-- at most one open round per comic
create unique index one_open_round_per_comic on rounds(comic_id) where status = 'open';
create index rounds_due on rounds(status, closes_at);

create table submissions (
  id          uuid primary key default gen_random_uuid(),
  round_id    uuid not null references rounds(id) on delete cascade,
  user_id     uuid not null references profiles(id) on delete cascade,
  body        text not null,
  body_norm   text not null,                      -- normalized for dup detection
  status      submission_status not null,
  moderation  jsonb,                              -- raw category scores + reviewer verdict
  embedding   vector(1536),
  cluster_id  uuid,
  ip_hash     text,                               -- salted hash, never raw IP
  created_at  timestamptz not null default now(),
  unique (round_id, user_id)                      -- ★ one idea per user per round
);
create unique index submissions_round_body_norm on submissions(round_id, body_norm);

create table clusters (
  id                     uuid primary key default gen_random_uuid(),
  round_id               uuid not null references rounds(id) on delete cascade,
  rank                   smallint not null,
  label                  text,
  unique_user_count      int not null,
  representative_ids     uuid[] not null,
  unique (round_id, rank)
);
alter table submissions add foreign key (cluster_id) references clusters(id) on delete set null;
alter table rounds add foreign key (winning_cluster_id) references clusters(id);

create table pages (
  id            uuid primary key default gen_random_uuid(),
  comic_id      uuid not null references comics(id) on delete cascade,
  page_number   smallint not null,
  round_id      uuid references rounds(id),        -- null for page 1 (seeded)
  caption       text,
  summary       text not null,                     -- ≤80 words: shown to readers under the page, and context for the next script
  is_published  boolean not null default false,
  published_at  timestamptz,
  unique (comic_id, page_number)                    -- ★ no duplicate pages
);

create table panels (
  id           uuid primary key default gen_random_uuid(),
  page_id      uuid not null references pages(id) on delete cascade,
  panel_index  smallint not null,
  image_path   text not null,
  width        int not null,
  height       int not null,
  bubbles      jsonb not null default '[]',        -- [{speaker, text, kind, anchor_x}]
  alt_text     text not null,                       -- accessibility
  unique (page_id, panel_index)
);

create table ai_usage (                              -- cost ledger + budget reservations
  id            bigint generated always as identity primary key,
  created_at    timestamptz not null default now(),
  usage_date    date not null default (now() at time zone 'utc')::date,
  comic_id      uuid references comics(id),
  round_id      uuid references rounds(id),
  task          text not null,                      -- narrative_script, panel_image, ...
  provider      text not null,
  model         text not null,
  status        usage_status not null,
  reserved_usd  numeric(10,5) not null default 0,
  cost_usd      numeric(10,5),                      -- set on settle
  input_tokens  int, output_tokens int, images int,
  latency_ms    int,
  request_id    text,
  error         text
);
create index ai_usage_day on ai_usage(usage_date);
create index ai_usage_comic on ai_usage(comic_id);

create table app_settings (                          -- runtime-tunable, admin-editable
  key   text primary key,
  value jsonb not null,
  updated_at timestamptz not null default now()
);
-- seeded: ai_enabled=true, daily_budget_usd=1.0, max_idea_chars=280,
--         max_image_attempts_per_panel=2, max_script_attempts=2, tick_enabled=true

create table admin_audit_log (
  id bigint generated always as identity primary key,
  actor_id uuid references profiles(id),
  action text not null, target text, details jsonb,
  created_at timestamptz not null default now()
);
```

**RLS policy summary**

| Table | anon | authenticated | backend (`postgres` role over the pooler) |
|---|---|---|---|
| comics | select where status in (active, completed); columns id, slug, title, premise, status, max_pages, created_at | same | all |
| characters | none (prompt material) | none | all |
| pages / panels | select published pages of visible comics, `summary` included (reader-facing since 2026-12-16) | same | all |
| rounds | select id, comic_id, target_page_number, opens_at, closes_at, status of visible comics, read through the `public_rounds` view (`security_invoker`; adds `phase`: open / processing / completed) | same | all |
| submissions | none | select **own** rows only; columns id, round_id, user_id, body, status, created_at (never body_norm, ip_hash, moderation, embedding, cluster_id) | all |
| clusters | select rounds that are no longer open (D8), visible comics only; columns id, round_id, rank, label, unique_user_count, idea_count, created_at (never representative_ids) | same | all |
| profiles | none | select/update own `display_name` | all |
| ai_usage, app_settings, audit | none | none | all |

**Countdown (V3, #71).** The reader takes the comic's newest round from `public_rounds`. `closes_at` comes from the DB; the browser corrects its own clock with `GET /api/time` (offset = server time minus the midpoint of the request; a slow, cold-start sample is retaken once; if the API is down the local clock is used). When the countdown hits zero the UI shows "being made" right away and re-reads the round until the tick moves it on.

**Submit an idea (V5, #73).** `POST /api/rounds/{id}/submissions` (`{body}`) and `GET /api/rounds/{id}/submissions/me` (the caller's idea or `null`), both signed-in only. The rules live in `crowdcomic.ideas` and cost nothing: NFKC + whitespace collapse, then 10 ≤ length ≤ `max_idea_chars` (code points, after normalizing), at least 5 letters/digits, no control/format characters (emoji joiners allowed), no links (`scheme://`, `www.`, bare domains with common TLDs), no character repeated 6+ times in a row. `body_norm` (casefolded, accents and punctuation removed) feeds the duplicate check. The insert is one statement that also requires the round to be `open` and before `closes_at`. Errors carry `detail = {code, message}`: 422 `too_short | too_long | has_url | repeated_chars | bad_chars`, 404 `round_not_found`, 409 `round_closed | already_submitted | duplicate`. **Word-for-word duplicates** (same `body_norm`) are refused once per round by a unique index: the message asks the person to use their own words, because clustering counts similar ideas together anyway, so a reworded idea still supports the same cluster. `ip_hash` is HMAC-SHA256 of the client IP (uvicorn `--proxy-headers`) keyed with `IP_HASH_SALT` (Render `generateValue`); without the key no hash is stored. Moderation (V7, below) runs between the rules and the insert; Turnstile + rate limits (V8) plug in before it. The frontend `src/idea/IdeaForm` sits below the comic page while the round is open (read first, then suggest; the countdown stays on top): locked with a sign-in link for visitors, a live counter that counts like the API, and the idea on file once sent.

Inserts into `submissions` are **not** granted to clients. Every write goes through FastAPI.

Public reads use **column-level grants** (V1, #69). Internal fields such as `story_bible`, `style_guide` and `budget_usd` are never readable by clients, so the frontend always names its columns (`select=*` is refused). `panels.bubbles` is `[{kind: speech|thought|caption, text, speaker?, anchor_x: 0..1}]` (`crowdcomic.comic.Bubble`). The frontend lays the bubbles out in the panel's empty top band and points each tail at `anchor_x`. Images live in the public `comic-assets` bucket under `comics/<slug>/pages/<NNN>/panel-<i>.png` and `comics/<slug>/reference-sheet.png`. Only the service role writes there.

**Budget reservation (atomic):**

```sql
-- inside one transaction, serialized by an advisory lock
select pg_advisory_xact_lock(hashtext('budget'));
select coalesce(sum(coalesce(cost_usd, reserved_usd)),0) from ai_usage
 where usage_date = current_date and status <> 'released';           -- spent + reserved
-- if spent_reserved + :estimate > daily_limit (or comic total > comic budget) → refuse
insert into ai_usage(..., status, reserved_usd) values (..., 'reserved', :estimate) returning id;
```

After the call, the row is updated to `settled` with the real cost, or to `released` on failure before billing.

**AI cost guard (V6, #74), as built.** Migration `ai_usage` holds the ledger and four backend-only SQL functions (RLS on, no grants, `execute` revoked from anon/authenticated):
* `reserve_budget(task, provider, model, estimate, comic_id?, round_id?)` takes the advisory lock, checks `ai_enabled`, then today's spend (UTC day) against `daily_budget_usd`, then the comic's spend against `comics.budget_usd`. It raises `ai_disabled`, `daily_budget_exhausted` or `comic_budget_exhausted` (Python: `BudgetRefused.code`). "Spend" is `coalesce(cost_usd, reserved_usd)` of every row that is not released, so an open reservation always counts at its estimate.
* `settle_usage(id, cost, tokens…)` and `release_usage(id, error)` close a row. A release only works on an open reservation.
* **Stale reservations** (open for more than 15 min: the process died mid-call) are closed by the next `reserve_budget` as `settled` at their estimate with `error='stale'`, not released, because the provider may have billed. A late report can still replace the estimate with the real cost. No tick is needed for this.
* `ai_budget_state()` gives the kill switch, today's spend and limit, and the active comic's spend and budget.

In Python, `crowdcomic.ai` holds the protocols (`TextModel`, `Embedder`, `Moderator`, `ImageModel`, `Usage`, `NotBilled`), the router (`crowdcomic/config/models.yaml`: task → kind/provider/model/max_tokens or size+quality, plus a pricing table; an unpriced model fails at load), the fakes, and the `AI` facade. The facade is the only way to call a model: every method routes the task, reserves the worst case (input bytes/2 tokens + full `max_tokens`, or the per-image price) through `crowdcomic.budget.BudgetGuard`, then calls the adapter. On success it settles the priced usage. On `NotBilled` it releases. On any other error it settles at the full estimate (a timeout may still have been billed). If settling fails, the row goes stale and is counted. **In fake mode (`AI_MODE=fake`) every call is still reserved, logged and settled in `ai_usage` (provider `fake`), but at $0 reserved and $0 cost**: the kill switch and the guard flow still run, while fake demos and tests never use the real daily budget. Real adapters come with V7. The `gpt-image-2` price is a $0.25/image **ceiling** until S1 (#11) measures it.

`GET /api/config` adds `ai_status`: `paused` (kill switch off), `budget_exhausted` (what is left today, or in the active comic's budget, is below the largest single step, which is one image at today's prices), or `ok`. No limits or spend figures are exposed. The reader shows an amber banner for the first two ("The next page is delayed. Reading still works").

**Moderation (V7, #75), as built.** Migration `submission_moderation`: the old `UNIQUE (round_id, user_id)` and the same-words index became **partial unique indexes over ideas that are not rejected** (`submissions_one_live_per_user`, `submissions_round_body_norm`), plus `moderated_at` (null on a `needs_review` idea = moderation hasn't run yet) and a partial index over those pending ideas. RLS and grants are unchanged: `moderation` and `moderated_at` stay backend-only.
* **Flow** in `POST /api/rounds/{id}/submissions`: free rules (422) → slot precheck (404/409, so no AI call is spent on an idea that can't be stored) → `moderation.moderate_idea` through `AI.moderate` (task `moderation`) → insert with the verdict. Outcomes: `accepted` (201), `needs_review` (201; the UI says "received, being checked, will count once it clears"), or `rejected` (stored, then 422 `{code: 'moderation_rejected', message, attempts_left}`).
* **Policy** (`crowdcomic/moderation/policy.py`, tuned for fiction): OpenAI's `flagged` bit is recorded but not obeyed, because it fires on ordinary story conflict. Each category has a `review` and an optional `reject` score. Violence, harassment, crime and plain self-harm mentions never reject on the first pass (only review at very high scores); sexual content with minors, hate, explicit sexual content, self-harm instructions/intent and graphic gore reject. The most severe category gives the reason code, which the API turns into a readable reason. Checked with real calls (`backend/scripts/smoke_moderation.py`, $0): fights and threats between characters are accepted; gore and hate are rejected.
* **AI unavailable** (`ai_disabled`, budget exhausted, any provider error): `needs_review` with `moderation = {pending: why}` and `moderated_at` null. `moderate_pending` moderates those in batches of 32 (oldest first); it runs in the tick's reviewing step (V9, #77) and from `POST /api/admin/moderation/pending` (admin only).
* **D6:** a rejected idea is kept but frees the user's slot and its words; the 3rd rejection in a round uses the slot (409 `no_attempts_left`, checked in the precheck and again inside the insert). `GET .../submissions/me` returns the idea in play, else the latest rejected one with `reason` and `attempts_left`.
* **Adapters:** `crowdcomic.ai.openai_moderation.OpenAIModerator` (plain REST `POST /v1/moderations`, a 4xx or connect error is `NotBilled`). With `AI_MODE=real` it needs `OPENAI_API_KEY` (startup fails without it); the text, embedding and image adapters are stand-ins that refuse with `NotBilled` (reservation released, nothing billed) until their slices.


**Round closes → crowd's choice (V9, #77), as built.** Migration `clusters`: the `clusters` table (rank, label ≤120 chars, `unique_user_count`, `idea_count`, `representative_ids`), FKs from `submissions.cluster_id` and `rounds.winning_cluster_id` (both `on delete set null`), and backend-only lease columns on `rounds` (`lease_id`, `next_attempt_at`, `resume_status`) with a partial index over workable rounds. Clients read the public cluster columns once a round is no longer `open`.
* **Tick** (`crowdcomic.pipeline`): `POST /internal/tick` checks `X-Tick-Secret` against `TICK_SECRET` in constant time (404 while unset, 401 on mismatch), answers 202 and runs **one tick after the response**; an in-process lock skips a tick while the previous one still runs (`busy`). `app_settings.tick_enabled=false` stops it. `POST /api/admin/tick[?round_id=]` runs one tick and returns its report (admin "run now"). CLI: `python -m crowdcomic.pipeline tick [--round ID] | run ROUND_ID [--close-now] | status ROUND_ID`. pg_cron wiring is V11.
* **One tick:** open rounds past `closes_at` → `closed`; then one workable round (`closed`, `reviewing`, `clustering`, `waiting_budget`) is claimed with `FOR UPDATE SKIP LOCKED` and a 5-min lease (`lease_id`); every write of that step names the lease, so a worker that lost it changes nothing. Steps: `closed` → `no_ideas` (no idea in play; D5 handling is V11) or `reviewing`; `reviewing` runs `moderate_pending` for the round, then **one Haiku batch** over borderline ideas (at most **50 per round, ever**: spam can't grow the paid call; refusal/truncation/no verdict leave those ideas out, marked so they're not resent) → `clustering`; `clustering` embeds accepted ideas without a vector (stored right away, so a retry doesn't pay twice), clusters, ranks, labels the top 3 and saves everything with the move to `scripting` in one transaction. `BudgetRefused` → `waiting_budget` with `resume_status`, retried 30 min later. Any other error → backoff 10/20/40/80 min, `failed` at the 5th attempt.
* **Clustering** (`pipeline/cluster.py`, numpy only): average-linkage agglomerative clustering on cosine similarity, merging while the average similarity is ≥ **0.55** (a real smoke put paraphrases at 0.6–0.76 and different ideas at 0.14–0.44). Deterministic (ideas oldest first, ties to the lowest index). Ranking by code: unique people, then group size, then earliest first idea, then smallest id. Representatives = up to 5 ideas nearest the group's centre.
* **Haiku calls** (`claude-haiku-5-5`, effort `low`, structured output via `output_config.format`, adaptive thinking left on): `borderline_review` (max 4096 tokens) and `cluster_label` (max 1024). Ideas are numbered inside `<community_ideas>` and labelled untrusted. Labels are cosmetic: any failure falls back to the group's most central idea. Real smoke (`backend/scripts/smoke_pipeline.py`): ~$0.0003 for a review + labels + embeddings; the injection idea was rejected, ordinary fights accepted.
* **Adapters:** `ai/anthropic_text.py` (official `anthropic` SDK; 4xx and connect errors are `NotBilled`, timeouts/5xx are settled at the estimate; `refusal`/`max_tokens` stops are settled, then raised as `ModelRefused`/`OutputTruncated`), `ai/openai_embeddings.py` (REST). `AI_MODE=real` now needs both keys. Fakes: word-hash embeddings (shared words → similar, so fake rounds cluster sensibly) and structured fake answers keyed by schema title (`fake-harm` is rejected by the fake reviewer). Windows dev pins `jiter<0.11` (Smart App Control blocks newer wheels).
* **UI:** `src/round/CrowdChoice` sits under the comic page while the round is being made: "The crowd chose" + label, "N people suggested this. It becomes page N.", the runner-ups, and for signed-in users "Your idea was in the winning group!" (from `cluster_rank` on `GET .../submissions/me`). Showing the choice under the page it produced is V10.
---

## 6. Security & cost-control strategy

### 6.1 Abuse & security

| Threat | Control | Layer |
|---|---|---|
| Multiple ideas per user | `UNIQUE (round_id, user_id)` → 409 | DB (authoritative) |
| Sock-puppet accounts | Email confirmation **or** OAuth; Turnstile on sign-up and sign-in; optional minimum account age before submitting (D4) | Supabase Auth |
| Bot submissions / API hammering | Turnstile token on submit (verified server-side); per-user and per-IP token buckets (e.g. 5/min per IP on submit, 60/min per IP general) | FastAPI |
| Triggering paid AI | **No endpoint triggers paid AI.** Only `/internal/tick` (shared secret, not exposed in the UI) and admin endpoints (JWT + `role = admin`) can start a pipeline step | FastAPI |
| Key leakage | AI keys, the service-role key and the DB URL exist only in Render env vars. The frontend gets only the Supabase **publishable/anon** key and the Turnstile site key. Secret scanning in CI (gitleaks) | Process |
| Prompt injection via ideas | Ideas wrapped as untrusted data; schema-constrained output; winner chosen by code; script output moderated before publish | Pipeline |
| Spam & repeated content | Rules (URLs, repeated characters, min/max length); exact-duplicate check on `body_norm` within the round; ban flag | FastAPI/DB |
| NSFW / gore / harassment | OpenAI moderation → Haiku contextual review → provider image filters → optional admin approval before publish (D7) | Pipeline |
| DDoS | Reads go to the Supabase and Vercel CDNs; Render's edge protection for the API. **Future:** Cloudflare proxy in front of the API | Infra |
| Runaway concurrency | The tick processes **one** round step at a time (lease); there is one instance; image calls run sequentially | Pipeline |
| Privacy | IPs stored only as salted hashes; no raw IPs; account deletion cascades | DB |

### 6.2 Cost controls (all enforced in the backend)

1. **Kill switch:** `app_settings.ai_enabled = false` stops every paid call immediately.
2. **Daily budget** with a **reservation before every paid call**. A call reserves its worst-case estimate (for example `max_tokens × output price`), so two concurrent steps can never overspend together.
3. **Per-comic budget**, checked in the same transaction.
4. **Attempt caps:** script ≤2, image ≤2 per panel, round ≤5 step attempts with exponential backoff, then `failed` and an admin alert.
5. **Hard request caps:** `max_tokens` set on every LLM call, fixed image size, max ideas sent to the LLM (top 3 clusters × 5 representatives).
6. **Provider-side caps** as defense in depth: prepaid credit (the hard cap) plus monthly spend limits in the Anthropic and OpenAI consoles, set to about 2× the expected monthly spend.
7. **Graceful degradation:** while waiting for budget, rounds sit in `waiting_budget`, the UI shows "The next page is delayed", and all published pages stay readable because reads never touch the backend.
8. **Observability:** an admin dashboard showing spend per day, task, model and page, and cost per published page.

---

## 7. MVP vs. future

| Essential MVP | Future improvements |
|---|---|
| One active comic, 10 pages max, 24 h rounds | Multiple simultaneous comics (the schema already supports it) |
| Anonymous reading + page history | Social share cards (Next.js / OG images) |
| Google sign-in + email/password fallback + Turnstile | Profiles, contribution history, badges |
| One idea per user per round, configurable char limit | Upvoting existing ideas instead of free text; ranked-choice voting |
| Moderation (OpenAI + Haiku borderline) | User reports, moderator queue, appeals |
| Embedding clustering + deterministic winner | Show live clusters during a round |
| Structured script + 3 AI panels + frontend bubbles | Server-side composited PNG for download and sharing |
| Character reference sheet + style guide | Multiple art styles; user-created comics |
| Budget ledger, reservations, kill switch, daily/comic caps | Batch API discounts, model cascades, per-user quotas |
| Minimal admin: create comic, approve references, pause/resume, retry, force-close, settings, cost view | Full admin console, analytics |
| Eval harness for moderation + narrative A/B (portfolio evidence) | Continuous evals in CI |
| | Migration path: Render → Cloud Run or ECS; Storage → S3/R2; tick → Cloud Scheduler or EventBridge + SQS |

---

## 8. Integrations & permissions required (nothing is assumed)

| Service | What's needed | Who does it |
|---|---|---|
| **GitHub** | `gh` is authenticated as your account with `repo`, `workflow`, `read:org`. **Missing: `project` scope**, needed to create the GitHub Project board → run `gh auth refresh -s project` | You (interactive) |
| **Supabase** | Create a project (Free, choose a region near your users); enable `vector`, `pg_cron`, `pg_net`; create the Storage bucket; set Auth site URL and redirect URLs (Vercel domain + localhost); enable Turnstile; Google provider + Gmail SMTP (D3, `docs/AUTH_SETUP.md`). For the CLI: `supabase login` (personal access token) + `supabase link` | You create the project; the agent can run migrations once the CLI is linked |
| **Vercel** | Import the GitHub repo (this grants the Vercel GitHub App access to that repo); root directory `frontend/`; env vars `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `VITE_API_URL`, `VITE_TURNSTILE_SITE_KEY` | You (dashboard) |
| **Render** | Sign in with GitHub and grant access to the repo; create a Web Service (root `backend/`); env vars for all secrets | You (dashboard) |
| **Anthropic** | Console account, API key, **prepaid** credit (~$5) + monthly spend limit | You |
| **OpenAI** | API account + key, **prepaid** credit (~$5; moderation is free, embeddings + images are paid), usage limit | You |
| **Cloudflare** | Turnstile widget (site key + secret) | You |
| **Google Cloud** (D3) | Project, OAuth consent screen (external, `openid`/`email`/`profile`, in production), Web OAuth client with both Supabase callback URLs; client ID + secret entered in Supabase. Steps: `docs/AUTH_SETUP.md` | You |
| **Gmail SMTP** (D3) | 2-Step Verification + app password, entered in Supabase SMTP settings (~500 emails/day, free). **Later:** Resend once there's a domain | You |

No secret should ever be pasted into this chat or committed. Secrets go into each platform's env-var settings, plus a local `.env` that is git-ignored.

---

## 9. Roadmap: vertical slices

**Working rule:** work is split into **vertical slices**. Each slice delivers one user-visible capability through every layer it needs, together: DB migration + RLS → API → UI → tests → deployed. No layer is built ahead of a slice that uses it. Each slice ends with a demo on the live URL. A shared *Definition of Done* is part of every slice issue.

| Milestone | Slices (in order) |
|---|---|
| **V0 Walking Skeleton** | Supabase project · AI accounts · **V0** React → FastAPI → Supabase deployed with CI · ADRs |
| **S Spikes** (run alongside V1–V2) | S2 style guide → S1 image bake-off · S3 narrative prompt · S4 pg_cron tick · decisions log |
| **V1 Read the Comic** | **V1** read seeded page with bubbles · **V2** page history · **V3** round + countdown |
| **V2 Participate** | **V4** auth end to end · **V4G** Continue with Google · **V5** one idea per round · **V6** AI cost guard · **V7** moderation · **V8** Turnstile + rate limits |
| **V3 AI Pipeline** | **V9** round closes → crowd's choice shown · **V10** choice → published page |
| **V4 Automation & Operations** | **V11** automatic daily cycle · **V12** admin operations · **V13** cost dashboard · **V14** new comic wizard |
| **V5 Hardening & Launch** | security review · observability · free-tier runbook · evals · portfolio docs · launch |

V6 (the cost guard) comes **before** the first paid AI call (V7 moderation is free but logged; V9 is the first paid call).

Detailed issues are listed in `docs/BACKLOG.md`.

---

## 10. Unresolved decisions

| # | Decision | Options | Recommendation |
|---|---|---|---|
| D1 | Narrative model | Sonnet 5.5 vs. Opus 5.5 | Run the A/B eval; default to Sonnet 5.5 |
| D2 | Image model | ~~Nano Banana 2 / FLUX Kontext Pro~~ / gpt-image-2 | **Decided (2026-12-16): `gpt-image-2`.** Only Anthropic + OpenAI, both prepaid, so a bug can never spend more than the loaded credit. S1 only validates quality settings. Swappable via the image adapter. |
| D3 | Sign-up method | Email+password (needs custom SMTP) / OAuth only / both | **Decided, revised 2026-12-16: Google sign-in is the main method; email + password (with confirmation) stays as a fallback, sent through Gmail SMTP** (free, ~500 emails/day). Why: least friction to join (one click, no password, no inbox round trip); no domain or paid SMTP needed, so it stays $0; fake accounts are harder because each needs a Google account; and Supabase links identities that share the same verified email, so switching or adding methods later loses no users. Email + password shipped in V4 (#72); Google is slice V4G. **Later, if the project shows potential:** buy a domain, switch SMTP to Resend, and brand/verify the Google consent screen. The API verifies Supabase ES256 tokens against the project JWKS (`crowdcomic.auth`) and requires a confirmed, non-banned profile; Google sign-ins arrive already confirmed. Owner setup: `docs/AUTH_SETUP.md`. |
| D4 | Sock-puppet hardening | Email confirm only / + account age ≥ 1 h / + phone | Email confirm + Turnstile; add account age if abused |
| D5 | Round with zero accepted ideas | Extend 24 h / AI continues autonomously / pause the comic | Extend once, then AI continues ("the story takes its own turn") |
| D6 | Does a rejected idea consume the user's slot? | Yes / no | **Decided (V7):** rule violations (422) are never stored or counted; a moderation rejection is stored but frees the slot; the **3rd** rejection in a round uses it. Being unable to moderate (AI paused, budget out) never refuses an idea: it waits as `needs_review`. |
| D7 | Publish gate | Auto-publish / admin approval / auto-publish + unpublish | Auto-publish + admin unpublish (keeps "no manual work"); switch to approval if quality issues appear |
| D8 | Ideas visibility during a round | Hidden / visible / visible after close | Visible after close (shows the clusters, avoids bandwagoning) |
| D9 | Can users edit or withdraw their idea? | No / edit until close | No for MVP (simpler, fairer) |
| D10 | Budget-exhausted behaviour | Wait / SVG fallback renderer / text-only page | Wait (MVP); SVG fallback later |
| D11 | Panels per page and layout | 1 / 3 / 4 panels | 3 panels, vertical on mobile, horizontal on desktop |
| D12 | Round close time | Rolling 24 h from publish / fixed daily UTC time | **Decided (2026-12-16): fixed daily 18:00 UTC**, and a round stays open at least 12 h (one opened after 06:00 UTC runs to 18:00 the next day). `crowdcomic.rounds.next_close_at`. |
| D13 | Who writes page 1 and the premise? | Admin / AI from a prompt | Admin writes the premise; the AI drafts the bible and page 1; admin approves |
| D14 | What happens after page 10? | Archive and start a new comic / pause | Archive; the admin starts a new comic |
| D15 | Repo visibility | Public / private | Public (portfolio; free Actions minutes) |
| D16 | Language(s) of the comic | English only / user's language | English only for the MVP |
| D17 | Backend host | Render Free / Cloud Run | Render Free; move if cold starts hurt the submit UX |

---

## 11. Sources (pricing & limits research, Dec 2026)

- Anthropic model pricing: Anthropic model table, cached 2026-11-03 (Claude API skill)
- OpenAI pricing: <https://www.nops.io/blog/openai-api-pricing/>, <https://developers.openai.com/api/docs/models/text-embedding-3-small>, <https://costgoat.com/pricing/openai-embeddings>
- gpt-image-1-mini (deprecated) pricing: <https://developers.openai.com/api/docs/models/gpt-image-1-mini>, <https://community.openai.com/t/replacement-for-gpt-image-1-mini/1382424>
- Gemini image pricing: <https://models.litellm.ai/models/gemini-3.1-flash-image>, <https://www.developersdigest.tech/models/image-generation/google-gemini-api>, <https://ai-cost-estimator.com/blog/gemini-3-pro-flash-image-models-ga-pricing-cost-guide>
- FLUX Kontext pricing: <https://costgoat.com/pricing/flux>, <https://pricepertoken.com/image/model/black-forest-labs-flux-kontext-max>, <https://www.getmaxim.ai/bifrost/llm-cost-calculator/model/flux-kontext-dev>
- Supabase pausing, size limits and cron: <https://supabase.com/docs/guides/platform/free-project-pausing>, <https://supabase.com/docs/guides/platform/database-size>, <https://supabase.com/docs/guides/cron>
- Supabase CAPTCHA / Turnstile: <https://supabase.com/docs/guides/auth/auth-captcha>, <https://blog.cloudflare.com/turnstile-ga/>, <https://community.vercel.com/t/supabase-cloudflare-turnstile-hostname-matching-doesn-t-cover-vercel-preview-deployment-subdomains/33043>
- Free backend hosting: <https://render.com/articles/platforms-with-a-real-free-tier-for-developers-in-2026>, <https://flaviocopes.com/hosting-free-tiers/>
- GitHub Actions cron reliability: <https://github.com/orgs/community/discussions/185355>, <https://hackernoon.com/your-github-actions-cron-job-can-disappear-without-failing>
