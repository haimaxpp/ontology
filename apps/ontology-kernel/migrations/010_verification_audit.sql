-- OntoCore P1-13: durable verification evidence for audit lookup.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = public;
SELECT pg_advisory_xact_lock(hashtextextended('ontocore.schema_migration', 0));

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ontocore_schema_migration WHERE version = 9) THEN
    RAISE EXCEPTION 'Migration 009_projections is required';
  END IF;
END;
$$;
SELECT NOT EXISTS (
  SELECT 1 FROM ontocore_schema_migration WHERE version = 10
) AS apply_verification_audit \gset
\if :apply_verification_audit

CREATE TABLE verification_run (
  id BIGSERIAL PRIMARY KEY,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  trace_id TEXT NOT NULL,
  evidence_id TEXT NOT NULL,
  actor_id TEXT NOT NULL,
  release_set_id UUID NOT NULL,
  scenario_key TEXT,
  package_key TEXT,
  capability TEXT NOT NULL,
  environment TEXT NOT NULL CHECK (environment IN ('sample','live')),
  outcome TEXT NOT NULL,
  detail JSONB NOT NULL DEFAULT '{}'
);
CREATE INDEX verification_run_trace_idx ON verification_run(trace_id, id);
CREATE TRIGGER verification_run_append_only BEFORE UPDATE OR DELETE ON verification_run
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_history_rewrite();

INSERT INTO ontocore_schema_migration (version) VALUES (10);
\endif
COMMIT;
