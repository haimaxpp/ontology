-- OntoCore P1-25: AI task signature for dual-source batches.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = public;
SELECT pg_advisory_xact_lock(hashtextextended('ontocore.schema_migration', 0));

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ontocore_schema_migration WHERE version = 13) THEN
    RAISE EXCEPTION 'Migration 013_restore_preview is required';
  END IF;
END;
$$;
SELECT NOT EXISTS (
  SELECT 1 FROM ontocore_schema_migration WHERE version = 14
) AS apply_ai_task_signature \gset
\if :apply_ai_task_signature

ALTER TABLE ai_candidate_batch
  ADD COLUMN IF NOT EXISTS signature JSONB;

INSERT INTO ontocore_schema_migration (version) VALUES (14);
\endif
COMMIT;
