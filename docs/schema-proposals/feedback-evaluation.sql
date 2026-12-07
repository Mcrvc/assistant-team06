-- PROPOSAL FOR DB ADMIN TO REVIEW. Not executed on shared Supabase by the agent.
-- Extends public.feedback with Pilot & Evaluation metrics (Week 07: SUS, time saved,
-- usefulness, convenience, task completion, friction points, and client metadata).
-- Existing rows and legacy columns remain untouched and backwards-compatible.
BEGIN;

ALTER TABLE public.feedback
  ADD COLUMN IF NOT EXISTS evaluation_data jsonb NOT NULL DEFAULT '{}'::jsonb,
  ADD COLUMN IF NOT EXISTS sus_score numeric(5,2),
  ADD COLUMN IF NOT EXISTS time_saved_minutes integer;

COMMIT;
