-- OntoCore P1-09: isolated projection batches and vector documents.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = public;
SELECT pg_advisory_xact_lock(hashtextextended('ontocore.schema_migration', 0));

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ontocore_schema_migration WHERE version = 8) THEN
    RAISE EXCEPTION 'Migration 008_ai_candidates is required';
  END IF;
END;
$$;
SELECT NOT EXISTS (
  SELECT 1 FROM ontocore_schema_migration WHERE version = 9
) AS apply_projections \gset
\if :apply_projections

CREATE TABLE projection_batch (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  spec_key TEXT NOT NULL,
  release_set_id UUID NOT NULL,
  environment TEXT NOT NULL CHECK (environment IN ('sample','live')),
  model_name TEXT NOT NULL,
  dimensions INT NOT NULL CHECK (dimensions > 0),
  status TEXT NOT NULL CHECK (status IN ('running','success','failed')),
  checkpoint JSONB NOT NULL DEFAULT '{}',
  error_reason TEXT,
  trace_id TEXT,
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX projection_batch_single_flight
  ON projection_batch (spec_key, environment)
  WHERE status = 'running';

CREATE TABLE vector_doc (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  batch_id UUID NOT NULL REFERENCES projection_batch(id),
  spec_key TEXT NOT NULL,
  object_type TEXT NOT NULL,
  business_key TEXT NOT NULL,
  text TEXT NOT NULL,
  payload JSONB NOT NULL,
  embedding DOUBLE PRECISION[] NOT NULL,
  withdrawn BOOLEAN NOT NULL DEFAULT false,
  source_updated_at TIMESTAMPTZ,
  indexed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (batch_id, business_key)
);

CREATE TABLE projection_job (
  spec_key TEXT NOT NULL,
  environment TEXT NOT NULL CHECK (environment IN ('sample','live')),
  last_success_batch_id UUID REFERENCES projection_batch(id),
  last_status TEXT,
  last_error TEXT,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (spec_key, environment)
);

INSERT INTO ontocore_schema_migration (version) VALUES (9);
\endif
COMMIT;
