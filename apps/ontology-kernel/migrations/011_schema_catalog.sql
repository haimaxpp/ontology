-- OntoCore P1-20: immutable catalog snapshots and binding column references.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = public;
SELECT pg_advisory_xact_lock(hashtextextended('ontocore.schema_migration', 0));

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ontocore_schema_migration WHERE version = 10) THEN
    RAISE EXCEPTION 'Migration 010_verification_audit is required';
  END IF;
END;
$$;
SELECT NOT EXISTS (
  SELECT 1 FROM ontocore_schema_migration WHERE version = 11
) AS apply_schema_catalog \gset
\if :apply_schema_catalog

CREATE TABLE catalog_snapshot (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  package_key TEXT NOT NULL,
  source_key TEXT NOT NULL DEFAULT 'sample-middle',
  collection_status TEXT NOT NULL CHECK (collection_status IN ('complete', 'incomplete', 'failed')),
  profile TEXT NOT NULL,
  observed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  previous_complete_id UUID REFERENCES catalog_snapshot(id),
  note TEXT
);
CREATE TRIGGER catalog_snapshot_append_only BEFORE UPDATE OR DELETE ON catalog_snapshot
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_history_rewrite();

CREATE TABLE catalog_table (
  snapshot_id UUID NOT NULL REFERENCES catalog_snapshot(id),
  table_id TEXT NOT NULL,
  name TEXT NOT NULL,
  comment TEXT,
  PRIMARY KEY (snapshot_id, table_id)
);
CREATE TRIGGER catalog_table_append_only BEFORE UPDATE OR DELETE ON catalog_table
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_history_rewrite();

CREATE TABLE catalog_column (
  snapshot_id UUID NOT NULL,
  table_id TEXT NOT NULL,
  column_id TEXT NOT NULL,
  name TEXT NOT NULL,
  data_type TEXT NOT NULL,
  nullable BOOLEAN NOT NULL,
  comment TEXT,
  ordinal INTEGER NOT NULL,
  PRIMARY KEY (snapshot_id, column_id),
  FOREIGN KEY (snapshot_id, table_id) REFERENCES catalog_table(snapshot_id, table_id)
);
CREATE TRIGGER catalog_column_append_only BEFORE UPDATE OR DELETE ON catalog_column
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_history_rewrite();

CREATE TABLE catalog_cursor (
  package_key TEXT PRIMARY KEY,
  complete_snapshot_id UUID REFERENCES catalog_snapshot(id),
  last_observation_id UUID REFERENCES catalog_snapshot(id)
);

ALTER TABLE data_binding
  ADD COLUMN table_id TEXT,
  ADD COLUMN snapshot_id UUID,
  ADD COLUMN column_id TEXT,
  ADD COLUMN column_name TEXT;

INSERT INTO ontocore_schema_migration (version) VALUES (11);
\endif
COMMIT;
