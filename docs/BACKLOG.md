# CrowdComic Backlog

> Generated from `scripts/github/backlog.mjs`, so edit that file, not this one. Each item becomes a GitHub issue (see `scripts/github/create-issues.mjs`).

**55 MVP items · 12 future items**

## M0 Foundations

_Repo, tooling, accounts, CI. Exit: CI green, Supabase linked, both apps deploy a hello build._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| M0-1 | Initialize monorepo structure and conventions | type:chore, area:infra |  |
| M0-2 | Scaffold FastAPI backend (uv, ruff, mypy, pytest) | type:chore, area:backend | M0-1 |
| M0-3 | Scaffold React + TypeScript frontend (Vite, Tailwind, Router, TanStack Query) | type:chore, area:frontend | M0-1 |
| M0-4 | CI pipeline: lint, typecheck, test, secret scan | type:chore, area:infra | M0-2, M0-3 |
| M0-5 | Create Supabase project and link the CLI | type:chore, area:db, area:infra, manual-setup | M0-1 |
| M0-6 | Connect Vercel to the repo and deploy the frontend | type:chore, area:infra, manual-setup | M0-3 |
| M0-7 | Connect Render to the repo and deploy the backend | type:chore, area:infra, manual-setup | M0-2 |
| M0-8 | Create AI provider accounts, API keys and provider-side spend limits | type:chore, area:ai, manual-setup |  |
| M0-9 | Record initial Architecture Decision Records (ADRs) | type:docs | M0-1 |

## S Spikes

_De-risk image generation, visual style, narrative prompt and scheduler. Exit: decisions backed by data._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| S1 | Spike: image model bake-off for consistent stick-figure panels | type:spike, area:ai | M0-8, S2 |
| S2 | Spike: define the stick-figure style guide and first comic's characters | type:spike, area:ai |  |
| S3 | Spike: narrative script prompt + JSON schema prototype (Sonnet 5.5 vs Opus 5.5) | type:spike, area:ai | M0-8 |
| S4 | Spike: validate pg_cron + pg_net → Render tick, and free-tier sleep behaviour | type:spike, area:infra, area:pipeline | M0-5, M0-7 |
| D | Product & technical decisions log (D1–D17) | type:decision |  |

## M1 Reader

_Anonymous reading of a seeded comic. Exit: published pages readable on Vercel with bubbles and history._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| M1-1 | DB migration: core schema (profiles, comics, characters, rounds, pages, panels, app_settings) | type:feature, area:db | M0-5 |
| M1-2 | RLS policies for public reading + automated RLS tests | type:security, area:db | M1-1 |
| M1-3 | Storage bucket for comic assets with path conventions | type:feature, area:db, area:infra | M0-5 |
| M1-4 | Seed the first comic: story bible, characters, page 1 | type:feature, area:db | M1-1, M1-3, S2 |
| M1-5 | Frontend data layer: Supabase client and typed query hooks | type:feature, area:frontend | M0-3, M1-2 |
| M1-6 | Comic page viewer with SVG speech-bubble renderer | type:feature, area:frontend | M1-5 |
| M1-7 | Page history navigation and deep links | type:feature, area:frontend | M1-6 |
| M1-8 | Countdown to next page | type:feature, area:frontend | M1-5 |
| M1-9 | Accessibility and responsive polish for the reader | type:feature, area:frontend | M1-6, M1-7 |

## M2 Auth & Submissions

_Logged-in users submit one moderated idea per round. Exit: duplicates rejected by DB; anonymous visitors see a locked input._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| M2-1 | Configure Supabase Auth: email confirmation, Turnstile, redirects, SMTP/OAuth | type:security, area:infra, manual-setup | M0-5, M0-6 |
| M2-2 | Frontend auth UI: sign up, sign in, sign out, confirm-email state | type:feature, area:frontend | M2-1, M1-5 |
| M2-3 | Backend JWT verification and current-user dependency | type:security, area:backend | M0-2, M2-1 |
| M2-4 | DB migration: submissions table with one-idea-per-round constraint | type:feature, area:db | M1-1 |
| M2-5 | Moderation module: rule checks + OpenAI omni-moderation adapter | type:feature, area:ai, area:backend | M0-2, M0-8 |
| M2-6 | Submission endpoint: POST /api/rounds/{id}/submissions | type:feature, area:backend | M2-3, M2-4, M2-5 |
| M2-7 | Rate limiting and Turnstile verification on submit | type:security, area:backend | M2-6 |
| M2-8 | Idea submission form (locked for anonymous visitors) | type:feature, area:frontend | M2-2, M2-6 |

## M3 AI Pipeline

_A manual pipeline run turns ideas into a published page. Exit: reviewed → clustered → scripted → illustrated → published._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| M3-1 | AI provider abstraction, task router and pricing table | type:feature, area:ai, area:backend | M0-2 |
| M3-2 | Text, embedding and moderation adapters (Anthropic + OpenAI) | type:feature, area:ai | M3-1, M2-5 |
| M3-3 | Image generation adapter for the model chosen in spike S1 | type:feature, area:ai | M3-1, S1 |
| M3-4 | Round state machine core: tick endpoint, leasing, step dispatch, retries | type:feature, area:pipeline, area:backend | M1-1, M2-4 |
| M3-5 | Pipeline step: reviewing (contextual review of borderline ideas with Haiku) | type:feature, area:pipeline, area:ai | M3-4, M3-2 |
| M3-6 | Pipeline step: clustering and deterministic winner selection | type:feature, area:pipeline, area:ai | M3-5 |
| M3-7 | Pipeline step: scripting (context builder, narrative LLM, validation) | type:feature, area:pipeline, area:ai | M3-6, S3 |
| M3-8 | Pipeline step: illustrating (panel prompts, references, attempts, upload) | type:feature, area:pipeline, area:ai | M3-7, M3-3, M1-3 |
| M3-9 | Pipeline step: publishing (transactional page insert + next round) | type:feature, area:pipeline, area:db | M3-8 |
| M3-10 | Manual pipeline runner + end-to-end test with fake providers | type:feature, area:pipeline | M3-9 |

## M4 Automation & Budget

_Fully automatic daily cycle with cost guards. Exit: a 24 h round closes and publishes unattended; budget exhaustion degrades gracefully._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| M4-1 | Cost ledger and atomic budget reservations (ai_usage) | type:feature, area:db | M1-1 |
| M4-2 | Budget guard on every paid call + kill switch + waiting_budget state | type:feature, area:backend, area:ai | M4-1, M3-1 |
| M4-3 | Schedule the tick with pg_cron + pg_net (secret in Supabase Vault) | type:feature, area:infra, area:pipeline | M3-4, S4 |
| M4-4 | Round lifecycle edge cases: no ideas, failures, comic completion | type:feature, area:pipeline | M3-9 |
| M4-5 | Frontend: round status messaging and 'what the crowd chose' | type:feature, area:frontend | M1-8, M3-6 |

## M5 Admin & Hardening

_Operable and safe in public. Exit: admin panel, rate limits, security review, free-tier risks validated._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| M5-1 | Admin API endpoints | type:feature, area:backend | M2-3, M4-2 |
| M5-2 | Minimal admin UI | type:feature, area:frontend | M5-1 |
| M5-3 | Cost and operations dashboard | type:feature, area:frontend, area:backend | M5-1 |
| M5-4 | Security review and hardening pass | type:security, area:backend, area:frontend | M2-7, M5-1 |
| M5-5 | Observability: structured logs, error tracking, failure alerts | type:chore, area:backend, area:infra | M3-4 |
| M5-6 | Validate free-tier operational risks and write a runbook | type:chore, area:infra | M4-3 |

## M6 Launch & Portfolio

_Measurable, explainable project. Exit: eval results, cost report, README/ADRs, first public comic._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| M6-1 | Evaluation harness: moderation, clustering and narrative A/B | type:feature, area:ai | M3-7, M2-5 |
| M6-2 | Portfolio documentation: README, architecture diagram, cost report, demo | type:docs | M6-1, M5-3 |
| M6-3 | Launch the first public comic | type:chore, manual-setup | M5-4, M5-6, M4-3 |

## Future (post-MVP)

| Key | Title | Labels | Depends on |
|---|---|---|---|
| F1 | Multiple simultaneous comics (UI + scheduling) |  |  |
| F2 | Upvote existing ideas / ranked-choice voting |  |  |
| F3 | Social share cards (Open Graph images per page) |  |  |
| F4 | Server-side composited page PNG export |  |  |
| F5 | Programmatic SVG stick-figure renderer as budget-exhausted fallback |  |  |
| F6 | Cost optimization: Batch APIs and model cascades |  |  |
| F7 | User profiles and contribution history |  |  |
| F8 | User reports, moderator queue and appeals |  |  |
| F9 | Edge protection and storage migration (Cloudflare proxy, R2) |  |  |
| F10 | Multiple art styles and user-created comics |  |  |
| F11 | Internationalization |  |  |
| F12 | Scale-out path (AWS) |  |  |
