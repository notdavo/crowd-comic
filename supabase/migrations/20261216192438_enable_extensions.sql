-- Extensions the app relies on (docs/ARCHITECTURE.md §5).
-- Declared here so local stacks and the cloud project match; idempotent if
-- they were already enabled from the dashboard.

-- Embedding storage for submissions (text-embedding-3-small, 1536 dims).
create extension if not exists vector with schema extensions;

-- Scheduler for POST /internal/tick every 10 min.
create extension if not exists pg_cron with schema pg_catalog;

-- HTTP client used by the cron job to call the backend.
create extension if not exists pg_net with schema extensions;
