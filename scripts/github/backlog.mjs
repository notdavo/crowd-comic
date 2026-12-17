// Single source of truth for the CrowdComic backlog — VERTICAL SLICES.
// Every slice ships DB + API + UI + tests together and is deployed and demoable when done.
// Items not reworked into slices (manual setup, spikes, decisions, hardening, launch, future)
// are reused from backlog-v1-horizontal.mjs by key, with new milestones/deps.
// `supersedes` lists v1 keys whose issues get closed in favour of the slice.
import { ITEMS as V1, LABELS as V1_LABELS } from "./backlog-v1-horizontal.mjs";

export const MILESTONES = [
  { title: "V0 Walking Skeleton", description: "Thinnest end-to-end path: React → FastAPI → Supabase, deployed with CI, accounts ready." },
  { title: "S Spikes", description: "De-risk image generation, visual style, narrative prompt and scheduler. Exit: decisions backed by data." },
  { title: "V1 Read the Comic", description: "Visitors read a seeded comic, browse history and see the countdown." },
  { title: "V2 Participate", description: "Users sign up and submit one moderated idea per round; AI spend guarded from the first paid call." },
  { title: "V3 AI Pipeline", description: "A closed round becomes the crowd's choice and then a published page — end to end." },
  { title: "V4 Automation & Operations", description: "Unattended daily cycle; admins can operate, monitor costs and start new comics." },
  { title: "V5 Hardening & Launch", description: "Security, observability, free-tier risks, evals, docs and the first public comic." },
];

export const LABELS = [...V1_LABELS, { name: "vertical-slice", color: "0e8a16", description: "End-to-end: DB + API + UI + tests, deployable" },
  { name: "area:design", color: "f7c6e0", description: "Visual design, look & feel" }];

export const DOD = `**Definition of Done (every slice)**
- [ ] DB: migration + RLS policies + SQL/RLS tests (if the slice touches data)
- [ ] API: endpoints + Pydantic schemas + pytest (unit + integration against local Supabase)
- [ ] UI: components wired to the real API/DB + vitest; Playwright E2E for the main path
- [ ] Deployed to Vercel + Render and demoed on the live URL
- [ ] Docs/ADR updated if a decision was made`;

const slice = (key, milestone, title, deps, supersedes, story, parts) => ({
  key, milestone, title, deps, supersedes,
  labels: ["vertical-slice", "type:feature", ...Object.keys(parts).map((p) => `area:${p}`), "mvp"],
  body: `**User story:** ${story}\n\n` +
    Object.entries(parts).map(([area, tasks]) => `**${area.toUpperCase()}**\n${tasks.map((t) => `- [ ] ${t}`).join("\n")}`).join("\n\n") +
    `\n\n${DOD}\n\n_Ref: [docs/ARCHITECTURE.md]({{ARCH_URL}})_`,
});

const SLICES = [
  slice("V0", "V0 Walking Skeleton", "Slice: walking skeleton — React app → FastAPI → Supabase, deployed with CI", ["M0-5"],
    ["M0-1", "M0-2", "M0-3", "M0-4", "M0-6", "M0-7"],
    "As a developer, I can push to main and see the frontend on Vercel call the backend on Render, which reads from Supabase.",
    {
      infra: ["Monorepo: frontend/, backend/, supabase/, docs/, .github/; README quick start; .env.example per app",
        "CI: ruff+mypy+pytest, eslint+tsc+vitest+build, supabase db lint, gitleaks; branch protection on main",
        "Connect Vercel (root frontend/, SPA rewrite) and Render (root backend/, health check) to the repo — manual, owner"],
      db: ["First migration: app_settings table with defaults (max_idea_chars, ai_enabled, daily_budget_usd…)"],
      backend: ["FastAPI + uv + pydantic-settings + async psycopg pool; JSON logs with request id",
        "GET /health and GET /api/config (public settings from app_settings); CORS allow-list"],
      frontend: ["Vite React TS + Tailwind + Router + TanStack Query + supabase-js; typed env",
        "Home page shows API status + max_idea_chars fetched from /api/config"],
    }),
  slice("V1", "V1 Read the Comic", "Slice: read a seeded comic page with speech bubbles", ["V0", "S2"],
    ["M1-1", "M1-2", "M1-3", "M1-4", "M1-5", "M1-6"],
    "As a visitor (no login), I open the site and read the current comic page with crisp speech bubbles.",
    {
      db: ["Migration: profiles (+auth trigger), comics, characters, pages, panels; unique(comic_id, page_number)",
        "RLS: anon reads active/completed comics, published pages + panels only; pgTAP tests",
        "Storage bucket comic-assets (public read, service-role write, deterministic paths)"],
      backend: ["Seed script: comic + characters + reference sheet + page 1 panels upload (idempotent)"],
      frontend: ["Generated DB types; hooks useActiveComic / usePage", "Panel layout (3 panels, responsive) + <SpeechBubble> SVG component (speech/thought/caption, auto-wrap, tail to anchor_x)",
        "Alt text, loading/error states"],
    }),
  slice("V2", "V1 Read the Comic", "Slice: browse page history with deep links", ["V1"],
    ["M1-7", "M1-9"],
    "As a visitor, I can go back to page 1 and navigate any published page by URL or keyboard.",
    {
      db: ["Index for pages by (comic_id, page_number) where published; verify RLS hides unpublished pages"],
      frontend: ["Routes / and /c/:slug/p/:n; prev/next, thumbnails index, ← → keys", "Lighthouse a11y ≥ 95, perf ≥ 90 mobile"],
    }),
  slice("V3", "V1 Read the Comic", "Slice: participation round with live countdown", ["V1"],
    ["M1-8"],
    "As a visitor, I see how long remains until the next page is generated.",
    {
      db: ["Migration: rounds (+ statuses enum, one-open-round partial unique index, unique(comic_id, target_page_number)); public_rounds view + RLS"],
      backend: ["Seed opens round 1 (closes_at per D12); GET /api/time for clock-skew correction"],
      frontend: ["useCurrentRound; <Countdown> with skew correction; states open / processing / completed"],
    }),
  slice("V4", "V2 Participate", "Slice: sign up, sign in and verified identity in the API", ["V0"],
    ["M2-1", "M2-2", "M2-3"],
    "As a visitor, I can create an account, confirm my email, sign in, and the API knows who I am.",
    {
      infra: ["Manual (owner): Supabase Auth email confirmation, redirect URLs, custom SMTP or OAuth (D3)"],
      db: ["profiles auto-created on sign-up (trigger); RLS own-row select/update display_name"],
      backend: ["JWT verification via Supabase JWKS (aud/iss/exp); CurrentUser + require_admin dependencies; rejects banned/unconfirmed",
        "GET /api/me returns profile"],
      frontend: ["Sign up / sign in / sign out UI, confirm-email state, return to comic", "Header shows display name from /api/me"],
    }),
  // D3 revised 2026-12-16: Google is the main sign-in; email + password (Gmail SMTP) stays as fallback.
  slice("V4G", "V2 Participate", "Slice: Continue with Google", ["V4"],
    [],
    "As a visitor, I click \"Continue with Google\" on /signin, approve once, and land back where I was, signed in, with my Google name as display name.",
    {
      infra: ["Manual (owner), following docs/AUTH_SETUP.md: Google Cloud project, OAuth consent screen (external; openid/email/profile; published to production), Web OAuth client with both Supabase callback URLs",
        "Manual (owner), dev + prod Supabase: Google provider (client ID/secret), URL configuration (Site URL, redirect URLs), Confirm email on, min password 8, Gmail SMTP with an app password",
        "Owner confirms setup is done before the build starts; quick email check from AUTH_SETUP.md part D passes"],
      db: ["Migration: handle_new_user display_name falls back to Google metadata (full_name / name) when display_name is absent; still trimmed and length-capped; SQL test"],
      backend: ["pytest: a Google-shaped user (email_confirmed_at set, provider google) passes CurrentUser; /api/me returns the Google display name"],
      frontend: ["\"Continue with Google\" button on /signin (primary, above the email form): signInWithOAuth({ provider: 'google', redirectTo: origin + safe ?next= })",
        "Session pickup after the redirect returns to ?next= (only same-origin paths); error state if the user cancels or the provider fails",
        "Email + password form stays as \"or use email\" fallback; vitest for the button, redirectTo and the error state",
        "Live check on prod: Google sign-in → back to the comic page signed in → /api/me shows the name; then an email + password user with the same address is linked, not duplicated"],
    }),
  slice("V5", "V2 Participate", "Slice: submit one idea per round (locked for visitors)", ["V3", "V4"],
    ["M2-4", "M2-6", "M2-8"],
    "As a signed-in user, I submit one idea for the next page; visitors see a locked input inviting them to sign in.",
    {
      db: ["Migration: submissions with UNIQUE(round_id, user_id), body_norm, ip_hash, embedding vector(1536); RLS own rows; concurrency test"],
      backend: ["POST /api/rounds/{id}/submissions: round open, length/URL/repeat/duplicate rules, 409 on second idea",
        "GET /api/rounds/{id}/submissions/me"],
      frontend: ["Idea form with live char counter; anonymous locked state + sign-in CTA; already-submitted state; error states"],
    }),
  slice("V6", "V2 Participate", "Slice: AI cost guard — provider router, cost ledger, budget reservations, kill switch", ["V0", "M0-8"],
    ["M3-1", "M4-1", "M4-2"],
    "As the owner, no AI call can ever run without a budget reservation, and I can see when AI is paused.",
    {
      db: ["Migration: ai_usage ledger; reserve_budget / settle_usage / release_usage functions (advisory lock, daily + per-comic limits); concurrency tests"],
      ai: ["Protocols TextModel/Embedder/Moderator/ImageModel, Usage record; config/models.yaml task router; pricing table; fake providers"],
      backend: ["Guard wrapper: reserve → call → settle/release; refuses when ai_enabled=false; stale reservation cleanup",
        "public config exposes ai_status (ok / paused / budget_exhausted)"],
      frontend: ["Banner when AI is paused or budget exhausted (\"next page delayed — reading still works\")"],
    }),
  slice("V7", "V2 Participate", "Slice: moderated submissions with clear feedback", ["V5", "V6"],
    ["M2-5"],
    "As a user, harmful ideas are rejected with a clear reason, while ordinary fictional conflict is accepted.",
    {
      ai: ["OpenAI omni-moderation adapter through the router (cost 0, still logged); thresholds tuned for fiction"],
      backend: ["Submission flow: rules → moderation → accepted / needs_review / rejected; rejected-slot policy (D6)"],
      db: ["submissions.status + moderation jsonb populated; tests"],
      frontend: ["Rejection reason + retry UX; needs_review shown as accepted-pending"],
    }),
  // Deferred to launch (owner, 2026-12-16): spam can't cost money (submit only calls free moderation;
  // paid calls run in the tick under the budget guard + prepaid credit), so the product comes first.
  slice("V8", "V5 Hardening & Launch", "Slice: abuse protection — Turnstile and rate limits", ["V7"],
    ["M2-7"],
    "As the owner, bots can't spam sign-ups or submissions. Deferred to launch hardening: build it before the link is shared widely.",
    {
      infra: ["Manual (owner): Cloudflare Turnstile widget; enable CAPTCHA in Supabase Auth"],
      backend: ["Per-IP/per-user token buckets (429 + Retry-After); server-side Turnstile verification on submit; salted ip_hash"],
      frontend: ["Turnstile widget on sign-up/sign-in/submit; 429 handling"],
    }),
  slice("V9", "V3 AI Pipeline", "Slice: round closes and the crowd's choice is shown", ["V7"],
    ["M3-4", "M3-5", "M3-6"],
    "As a visitor, after a round closes I see the winning direction, how many people backed it, and the runner-ups.",
    {
      db: ["Migration: clusters table; rounds lease columns; RLS public read of clusters for closed rounds"],
      pipeline: ["POST /internal/tick (secret) + state machine: claim with SKIP LOCKED, one step per tick, retries/backoff",
        "Steps: reviewing (moderate_pending for ideas saved while AI was off, then Haiku batch review of borderline needs_review, capped per round so spam can't grow the paid batch) → clustering (embed batch, agglomerative, unique-user count, deterministic tie-break, Haiku labels)",
        "CLI to run a round manually"],
      ai: ["Anthropic text adapter (structured output, effort, refusal handling) + OpenAI embeddings adapter, both behind the budget guard"],
      frontend: ["Under the current page: \"The crowd chose…\" label, supporter count, runner-ups, \"your idea was in the winning group\""],
    }),
  slice("V10", "V3 AI Pipeline", "Slice: the winning idea becomes a published page", ["V9", "S1", "S3"],
    ["M3-2", "M3-3", "M3-7", "M3-8", "M3-9", "M3-10"],
    "As a visitor, the next page (art + dialogue) appears in the reader after the round is processed.",
    {
      ai: ["Image adapter for gpt-image-2 with the settings from S1 (refs, size, WebP)"],
      pipeline: ["scripting step: context builder (bible, summaries, pacing, untrusted ideas) → narrative model → Pydantic validation → output moderation",
        "illustrating step: per-panel prompts with verbatim character descriptors + refs, attempt caps, resumable, deterministic storage paths",
        "publishing step: one transaction inserts page + panels and opens the next round (or completes the comic)"],
      db: ["rounds.script; publish idempotency test (run twice → one page)"],
      frontend: ["\"Drawing the next page…\" state; new page appears without reload (refetch on status change)"],
      backend: ["E2E test with fake providers: seed → 20 submissions → all steps → page visible via public read"],
    }),
  slice("V11", "V4 Automation & Operations", "Slice: fully automatic daily cycle", ["V10", "S4"],
    ["M4-3", "M4-4", "M4-5"],
    "As a visitor, a new page appears every day with nobody pressing buttons, and I'm told why if it's delayed.",
    {
      db: ["pg_cron + pg_net job every 10 min calling /internal/tick with secret from Vault; pruning jobs"],
      pipeline: ["Edge cases: no ideas (D5), failed after max attempts → alert, waiting_budget resumes after reset, comic completion at page 10 (D14)"],
      frontend: ["Status messages: processing, delayed (budget), failed (\"we're on it\"), comic completed + archive link"],
    }),
  slice("V12", "V4 Automation & Operations", "Slice: admin can operate the comic", ["V11"],
    ["M5-1", "M5-2"],
    "As an admin, I can pause/resume, retry or force-close a round, unpublish a page, ban a user, and change settings — all audited.",
    {
      db: ["admin_audit_log; settings validation"],
      backend: ["Admin endpoints (require_admin) for comics, rounds, pages, submissions, settings, kill switch; 403 tests"],
      frontend: ["/admin route guarded by role; round/pipeline status, action buttons with confirmations, settings form"],
    }),
  slice("V13", "V4 Automation & Operations", "Slice: admin cost & operations dashboard", ["V12"],
    ["M5-3"],
    "As an admin, I see spend per day/task/model, cost per page, budget left today, and failure rates.",
    {
      db: ["SQL views/aggregates over ai_usage"],
      backend: ["GET /api/admin/costs, /api/admin/ops; CSV export"],
      frontend: ["Dashboard page with charts and tables"],
    }),
  slice("V14", "V4 Automation & Operations", "Slice: admin creates a new comic and approves character references", ["V12"],
    [],
    "As an admin, when a comic finishes I can start a new one: premise, AI-drafted story bible, character references I approve, and page 1.",
    {
      backend: ["Endpoints: create draft comic, generate bible draft (narrative model, budget-guarded), upload/generate references, approve, activate"],
      db: ["comics.status draft → active transitions; constraints"],
      frontend: ["Admin wizard: premise → bible review → references → page 1 → activate"],
    }),
  // Owner request 2026-12-16: decide the site's look together once the full flow works, before launch.
  slice("V15", "V5 Hardening & Launch", "Slice: visual design of the site (owner review first)", ["V10"],
    [],
    "As a visitor, the site looks like a finished comic product, not a prototype: a consistent visual identity around the comic page.",
    {
      design: ["**Start with a discussion with the owner** (Claude raises it when the flow is nearly done): references, mood, what to keep from the prototype",
        "Visual identity: typography, palette, logo/wordmark, round banner, page frame, header/footer; light/dark decision",
        "Mockup of home, reader, submit and round states, approved by the owner before building"],
      frontend: ["Apply the approved design (Tailwind theme tokens + components); keep a11y (contrast, focus) and mobile-first",
        "Update vitest/Playwright selectors and visual checks; Lighthouse ≥ 95 on mobile"],
    }),
];

// Items kept from v1 (not horizontal layers), with remapped milestones/deps.
const KEEP = {
  "M0-5": { milestone: "V0 Walking Skeleton", deps: [] },
  "M0-8": { milestone: "V0 Walking Skeleton", deps: [] },
  "M0-9": { milestone: "V0 Walking Skeleton", deps: [] },
  S2: { deps: [] }, S1: {}, S3: {}, S4: { deps: ["M0-5", "V0"] }, D: {},
  "M5-4": { milestone: "V5 Hardening & Launch", deps: ["V8", "V12"] },
  "M5-5": { milestone: "V5 Hardening & Launch", deps: ["V9"] },
  "M5-6": { milestone: "V5 Hardening & Launch", deps: ["V11"] },
  "M6-1": { milestone: "V5 Hardening & Launch", deps: ["V10"] },
  "M6-2": { milestone: "V5 Hardening & Launch", deps: ["M6-1", "V13"] },
  "M6-3": { milestone: "V5 Hardening & Launch", deps: ["M5-4", "M5-6", "V11", "V15"] },
};
const ARCH = (s) => `\n\n_Ref: [docs/ARCHITECTURE.md §${s}](https://github.com/notdavo/crowd-comic/blob/main/docs/ARCHITECTURE.md)_`;

// Content overrides for kept items (owner decision 2026-12-16: only Anthropic + OpenAI, prepaid).
const OVERRIDES = {
  "M0-8": {
    title: "Create Anthropic + OpenAI accounts, API keys and prepaid spend caps",
    body: `Only two providers, both **prepaid**: the loaded credit is the hard cap, so a bug can never spend more.

**Manual steps (owner)**
- [ ] Anthropic Console: API key, prepaid credit (~$5), monthly spend limit
- [ ] OpenAI: API key, prepaid credit (~$5), usage limit (moderation is free; embeddings + images are paid)
- [ ] Put keys only in the local git-ignored \`.env\` (later: Render env vars). Never in chat or git.

**Repo**
- [ ] \`AI_MODE=fake\` is the default: tests and dev use fake adapters at $0; \`real\` only on purpose
- [ ] Smoke script (run locally, \`AI_MODE=real\`) calls each provider once and prints the cost

**Acceptance criteria**
- Smoke script succeeds for both providers; total cost < $0.10.` + ARCH("8"),
  },
  S1: {
    title: "Spike: validate gpt-image-2 for consistent stick-figure panels",
    body: `D2 is decided: **OpenAI \`gpt-image-2\`** (keeps us on two prepaid providers). This spike only tunes it. **Time-box: half a day, budget ≤ $2.**

**Method**
- [ ] Check the current gpt-image-2 price on the official page
- [ ] Fixed style preamble + character sheet from S2 as reference image(s) (edits endpoint)
- [ ] 3 scripted panels × {low, medium} quality × {with, without} reference × 2 runs
- [ ] Score 1–5: character consistency, style adherence, empty top band for bubbles, unwanted text; record cost + latency
- [ ] Results in \`docs/spikes/S1-image-settings.md\`

**Acceptance criteria**
- Quality setting + prompt recipe chosen; \`config/models.yaml\` default set.
- If results are unusable: record why and reopen D2 (the image adapter makes swapping a provider one new class).` + ARCH("4"),
  },
};
const patchD = (i) => i.key !== "D" ? i : { ...i, body: i.body.replace("- [ ] D2 Image model — via S1", "- [x] D2 Image model: gpt-image-2 (OpenAI), decided 2026-12-16; S1 tunes settings") };

const kept = V1.filter((i) => KEEP[i.key] || i.labels.includes("future"))
  .map((i) => patchD({ ...i, ...(KEEP[i.key] ?? {}), ...(OVERRIDES[i.key] ?? {}) }));

export const ITEMS = [...kept.filter((i) => i.key.startsWith("M0")), ...SLICES, ...kept.filter((i) => !i.key.startsWith("M0"))];
