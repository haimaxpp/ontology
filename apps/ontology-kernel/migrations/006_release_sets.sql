-- OntoCore P1-07: joint validation, immutable releases and runtime pointer.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = public;
SELECT pg_advisory_xact_lock(hashtextextended('ontocore.schema_migration', 0));

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ontocore_schema_migration WHERE version = 5) THEN
    RAISE EXCEPTION 'Migration 005_bindings_capabilities is required';
  END IF;
END;
$$;
SELECT NOT EXISTS (
  SELECT 1 FROM ontocore_schema_migration WHERE version = 6
) AS apply_release_sets \gset
\if :apply_release_sets

CREATE TABLE validation_run (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  release_tag TEXT NOT NULL,
  policy_version TEXT NOT NULL,
  block_publish BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ,
  invalidated_at TIMESTAMPTZ,
  UNIQUE (id, release_tag)
);

CREATE TABLE validation_member (
  validation_id UUID NOT NULL REFERENCES validation_run(id),
  package_id UUID NOT NULL,
  draft_id UUID NOT NULL,
  etag BIGINT NOT NULL,
  snapshot_json JSONB NOT NULL,
  PRIMARY KEY (validation_id, package_id),
  UNIQUE (validation_id, package_id, draft_id, etag),
  FOREIGN KEY (package_id, draft_id) REFERENCES draft(package_id, id)
);
CREATE INDEX validation_draft_idx ON validation_member(draft_id, etag);

CREATE TABLE validation_item (
  validation_id UUID NOT NULL REFERENCES validation_run(id),
  check_key TEXT NOT NULL,
  required BOOLEAN NOT NULL,
  applicable BOOLEAN NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pass','warn','fail','skipped','na')),
  message TEXT NOT NULL DEFAULT '',
  findings JSONB NOT NULL DEFAULT '[]',
  PRIMARY KEY (validation_id, check_key),
  CHECK (status <> 'na' OR (NOT applicable AND btrim(message) <> ''))
);

CREATE TABLE publish_job (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  validation_id UUID NOT NULL REFERENCES validation_run(id),
  release_set_id UUID NOT NULL UNIQUE,
  plan_json JSONB NOT NULL,
  progress_json JSONB NOT NULL DEFAULT '{}',
  status TEXT NOT NULL CHECK (status IN ('publishing','failed','published')),
  last_error TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (validation_id, release_set_id)
);
CREATE UNIQUE INDEX publish_job_active_idx ON publish_job(validation_id)
  WHERE status = 'publishing';

CREATE TABLE release (
  id UUID PRIMARY KEY,
  package_id UUID NOT NULL,
  version TEXT NOT NULL,
  draft_id UUID NOT NULL UNIQUE,
  etag BIGINT NOT NULL,
  validation_id UUID NOT NULL,
  artifact_uri TEXT NOT NULL UNIQUE,
  report_json JSONB NOT NULL,
  registry_json JSONB NOT NULL,
  manifest_json JSONB NOT NULL,
  manifest_sha256 TEXT NOT NULL CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (package_id, version),
  UNIQUE (package_id, id),
  UNIQUE (validation_id, package_id, id),
  FOREIGN KEY (validation_id, version) REFERENCES validation_run(id, release_tag),
  FOREIGN KEY (validation_id, package_id, draft_id, etag)
    REFERENCES validation_member(validation_id, package_id, draft_id, etag)
);
ALTER TABLE draft ADD CONSTRAINT draft_base_fk
  FOREIGN KEY (package_id, based_on_release_id) REFERENCES release(package_id, id);

CREATE TABLE release_set (
  id UUID PRIMARY KEY,
  release_tag TEXT NOT NULL,
  validation_id UUID NOT NULL UNIQUE,
  manifest_uri TEXT NOT NULL UNIQUE,
  manifest_sha256 TEXT NOT NULL CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
  manifest_json JSONB NOT NULL,
  comment TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (validation_id, id),
  FOREIGN KEY (validation_id, id) REFERENCES publish_job(validation_id, release_set_id),
  FOREIGN KEY (validation_id, release_tag) REFERENCES validation_run(id, release_tag)
);

CREATE TABLE release_set_member (
  release_set_id UUID NOT NULL,
  validation_id UUID NOT NULL,
  package_id UUID NOT NULL,
  release_id UUID NOT NULL,
  PRIMARY KEY (release_set_id, package_id),
  FOREIGN KEY (validation_id, release_set_id) REFERENCES release_set(validation_id, id),
  FOREIGN KEY (validation_id, package_id, release_id)
    REFERENCES release(validation_id, package_id, id)
);

CREATE TABLE runtime_pointer (
  label TEXT PRIMARY KEY CHECK (label = 'current'),
  release_set_id UUID NOT NULL REFERENCES release_set(id),
  pointer_version BIGINT NOT NULL DEFAULT 1 CHECK (pointer_version > 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TRIGGER pointer_updated BEFORE UPDATE ON runtime_pointer
  FOR EACH ROW EXECUTE FUNCTION ontocore_set_updated_at();

CREATE TRIGGER release_append_only BEFORE UPDATE OR DELETE ON release
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();
CREATE TRIGGER release_set_append_only BEFORE UPDATE OR DELETE ON release_set
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();
CREATE TRIGGER release_set_member_append_only BEFORE UPDATE OR DELETE ON release_set_member
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

INSERT INTO ontocore_schema_migration (version) VALUES (6);
\endif
COMMIT;
