-- OntoCore P1-22: joint restore previews over published snapshots.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = public;
SELECT pg_advisory_xact_lock(hashtextextended('ontocore.schema_migration', 0));

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ontocore_schema_migration WHERE version = 12) THEN
    RAISE EXCEPTION 'Migration 012_query_routes is required';
  END IF;
END;
$$;
SELECT NOT EXISTS (
  SELECT 1 FROM ontocore_schema_migration WHERE version = 13
) AS apply_restore_preview \gset
\if :apply_restore_preview

CREATE TABLE restore_preview (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  release_set_id UUID NOT NULL REFERENCES release_set(id),
  actor_id TEXT NOT NULL,
  members JSONB NOT NULL,
  before_heads JSONB NOT NULL,
  diff JSONB NOT NULL DEFAULT '[]',
  status TEXT NOT NULL CHECK (status IN ('preview', 'confirmed', 'undone')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO ontocore_schema_migration (version) VALUES (13);
\endif
COMMIT;
