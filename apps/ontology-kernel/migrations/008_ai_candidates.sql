-- OntoCore P1-12: AI candidate batches. Package registration uses existing tables.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = public;
SELECT pg_advisory_xact_lock(hashtextextended('ontocore.schema_migration', 0));

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ontocore_schema_migration WHERE version = 7) THEN
    RAISE EXCEPTION 'Migration 007_confirmed_actions is required';
  END IF;
END;
$$;
SELECT NOT EXISTS (
  SELECT 1 FROM ontocore_schema_migration WHERE version = 8
) AS apply_ai_candidates \gset
\if :apply_ai_candidates

CREATE TABLE ai_candidate_batch (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  draft_id UUID NOT NULL REFERENCES draft(id),
  base_etag BIGINT NOT NULL,
  import_snapshot JSONB NOT NULL,
  actor_id TEXT NOT NULL,
  source_ref JSONB NOT NULL,
  goal TEXT CHECK (goal IS NULL OR char_length(btrim(goal)) BETWEEN 1 AND 160),
  status TEXT NOT NULL CHECK (status IN ('ready','failed')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE ai_candidate (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  batch_id UUID NOT NULL REFERENCES ai_candidate_batch(id),
  kind TEXT NOT NULL CHECK (kind IN ('object_type','property','link_type','alias')),
  target_element_id UUID REFERENCES element(id),
  qualified_name TEXT,
  payload JSONB NOT NULL,
  confidence DOUBLE PRECISION CHECK (confidence BETWEEN 0 AND 1),
  source_span JSONB NOT NULL,
  depends_on_candidate_ids UUID[] NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','accepted','rejected','undone')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (target_element_id IS NOT NULL OR qualified_name IS NOT NULL)
);

INSERT INTO ontocore_schema_migration (version) VALUES (8);
\endif
COMMIT;
