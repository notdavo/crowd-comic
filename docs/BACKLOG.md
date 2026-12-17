# CrowdComic Backlog

> Generated from `scripts/github/backlog.mjs`, so edit that file, not this one. Each item becomes a GitHub issue (see `scripts/github/create-issues.mjs`).

**31 MVP items · 12 future items**

## V0 Walking Skeleton

_Thinnest end-to-end path: React → FastAPI → Supabase, deployed with CI, accounts ready._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| M0-5 | Create Supabase project and link the CLI | type:chore, area:db, area:infra, manual-setup |  |
| M0-8 | Create Anthropic + OpenAI accounts, API keys and prepaid spend caps | type:chore, area:ai, manual-setup |  |
| M0-9 | Record initial Architecture Decision Records (ADRs) | type:docs |  |
| V0 | Slice: walking skeleton — React app → FastAPI → Supabase, deployed with CI | vertical-slice, type:feature, area:infra, area:db, area:backend, area:frontend | M0-5 |

## S Spikes

_De-risk image generation, visual style, narrative prompt and scheduler. Exit: decisions backed by data._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| S1 | Spike: validate gpt-image-2 for consistent stick-figure panels | type:spike, area:ai | M0-8, S2 |
| S2 | Spike: define the stick-figure style guide and first comic's characters | type:spike, area:ai |  |
| S3 | Spike: narrative script prompt + JSON schema prototype (Sonnet 5.5 vs Opus 5.5) | type:spike, area:ai | M0-8 |
| S4 | Spike: validate pg_cron + pg_net → Render tick, and free-tier sleep behaviour | type:spike, area:infra, area:pipeline | M0-5, V0 |
| D | Product & technical decisions log (D1–D17) | type:decision |  |

## V1 Read the Comic

_Visitors read a seeded comic, browse history and see the countdown._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| V1 | Slice: read a seeded comic page with speech bubbles | vertical-slice, type:feature, area:db, area:backend, area:frontend | V0, S2 |
| V2 | Slice: browse page history with deep links | vertical-slice, type:feature, area:db, area:frontend | V1 |
| V3 | Slice: participation round with live countdown | vertical-slice, type:feature, area:db, area:backend, area:frontend | V1 |

## V2 Participate

_Users sign up and submit one moderated idea per round; AI spend guarded from the first paid call._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| V4 | Slice: sign up, sign in and verified identity in the API | vertical-slice, type:feature, area:infra, area:db, area:backend, area:frontend | V0 |
| V4G | Slice: Continue with Google | vertical-slice, type:feature, area:infra, area:db, area:backend, area:frontend | V4 |
| V5 | Slice: submit one idea per round (locked for visitors) | vertical-slice, type:feature, area:db, area:backend, area:frontend | V3, V4 |
| V6 | Slice: AI cost guard — provider router, cost ledger, budget reservations, kill switch | vertical-slice, type:feature, area:db, area:ai, area:backend, area:frontend | V0, M0-8 |
| V7 | Slice: moderated submissions with clear feedback | vertical-slice, type:feature, area:ai, area:backend, area:db, area:frontend | V5, V6 |
| V8 | Slice: abuse protection — Turnstile and rate limits | vertical-slice, type:feature, area:infra, area:backend, area:frontend | V7 |

## V3 AI Pipeline

_A closed round becomes the crowd's choice and then a published page — end to end._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| V9 | Slice: round closes and the crowd's choice is shown | vertical-slice, type:feature, area:db, area:pipeline, area:ai, area:frontend | V7 |
| V10 | Slice: the winning idea becomes a published page | vertical-slice, type:feature, area:ai, area:pipeline, area:db, area:frontend, area:backend | V9, S1, S3 |

## V4 Automation & Operations

_Unattended daily cycle; admins can operate, monitor costs and start new comics._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| V11 | Slice: fully automatic daily cycle | vertical-slice, type:feature, area:db, area:pipeline, area:frontend | V10, S4 |
| V12 | Slice: admin can operate the comic | vertical-slice, type:feature, area:db, area:backend, area:frontend | V11 |
| V13 | Slice: admin cost & operations dashboard | vertical-slice, type:feature, area:db, area:backend, area:frontend | V12 |
| V14 | Slice: admin creates a new comic and approves character references | vertical-slice, type:feature, area:backend, area:db, area:frontend | V12 |

## V5 Hardening & Launch

_Security, observability, free-tier risks, evals, docs and the first public comic._

| Key | Title | Labels | Depends on |
|---|---|---|---|
| V15 | Slice: visual design of the site (owner review first) | vertical-slice, type:feature, area:design, area:frontend | V10 |
| M5-4 | Security review and hardening pass | type:security, area:backend, area:frontend | V8, V12 |
| M5-5 | Observability: structured logs, error tracking, failure alerts | type:chore, area:backend, area:infra | V9 |
| M5-6 | Validate free-tier operational risks and write a runbook | type:chore, area:infra | V11 |
| M6-1 | Evaluation harness: moderation, clustering and narrative A/B | type:feature, area:ai | V10 |
| M6-2 | Portfolio documentation: README, architecture diagram, cost report, demo | type:docs | M6-1, V13 |
| M6-3 | Launch the first public comic | type:chore, manual-setup | M5-4, M5-6, V11, V15 |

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
