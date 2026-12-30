-- OntoCore P1-03: draft change history and governance audit (PostgreSQL 16, psql).
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = public;
SELECT pg_advisory_xact_lock(hashtextextended('ontocore.schema_migration', 0));

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ontocore_schema_migration WHERE version = 1) THEN
    RAISE EXCEPTION 'Migration 001_draft_model is required';
  END IF;
END;
$$;
SELECT NOT EXISTS (
  SELECT 1 FROM ontocore_schema_migration WHERE version = 2
) AS apply_draft_changes \gset
\if :apply_draft_changes

CREATE TABLE change_set (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  draft_id UUID NOT NULL REFERENCES draft(id),
  source TEXT NOT NULL CHECK (source IN ('manual','import','ai','undo')),
  source_ref JSONB,
  base_etag BIGINT NOT NULL CHECK (base_etag > 0),
  applied_etag BIGINT,
  status TEXT NOT NULL CHECK (status IN ('preview','confirmed','cancelled')),
  operations JSONB NOT NULL CHECK (jsonb_typeof(operations) = 'array'),
  diff JSONB NOT NULL CHECK (jsonb_typeof(diff) = 'array'),
  conflicts JSONB NOT NULL DEFAULT '[]',
  impact JSONB NOT NULL DEFAULT '{}',
  before_draft JSONB,
  after_draft JSONB,
  undo_of UUID,
  actor_id TEXT NOT NULL,
  trace_id TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  confirmed_at TIMESTAMPTZ,
  UNIQUE (draft_id, id),
  UNIQUE (draft_id, applied_etag),
  FOREIGN KEY (draft_id, undo_of) REFERENCES change_set(draft_id, id),
  CHECK ((source = 'undo') = (undo_of IS NOT NULL)),
  CHECK (undo_of IS DISTINCT FROM id),
  CHECK ((status = 'confirmed') = (applied_etag IS NOT NULL)),
  CHECK ((status = 'confirmed') = (confirmed_at IS NOT NULL)),
  CHECK (applied_etag = base_etag + 1)
);
CREATE UNIQUE INDEX change_undo_idx ON change_set(undo_of)
  WHERE status = 'confirmed' AND undo_of IS NOT NULL;

CREATE TABLE change_item (
  change_set_id UUID NOT NULL,
  draft_id UUID NOT NULL,
  seq INT NOT NULL CHECK (seq > 0),
  element_id UUID NOT NULL REFERENCES element(id),
  before_revision_id UUID,
  after_revision_id UUID NOT NULL,
  before_json JSONB,
  after_json JSONB NOT NULL,
  PRIMARY KEY (change_set_id, seq),
  FOREIGN KEY (draft_id, change_set_id) REFERENCES change_set(draft_id, id),
  FOREIGN KEY (draft_id, element_id, before_revision_id)
    REFERENCES element_revision(draft_id, element_id, id),
  FOREIGN KEY (draft_id, element_id, after_revision_id)
    REFERENCES element_revision(draft_id, element_id, id)
);

CREATE TABLE governance_audit (
  id BIGSERIAL PRIMARY KEY,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  actor_id TEXT NOT NULL,
  trace_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  draft_id UUID REFERENCES draft(id),
  change_set_id UUID REFERENCES change_set(id),
  outcome TEXT NOT NULL,
  detail JSONB NOT NULL DEFAULT '{}',
  FOREIGN KEY (draft_id, change_set_id) REFERENCES change_set(draft_id, id),
  CHECK (change_set_id IS NULL OR draft_id IS NOT NULL)
);
CREATE INDEX governance_audit_draft_idx ON governance_audit(draft_id, id);

CREATE FUNCTION ontocore_reject_history_rewrite() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Governance history is append-only' USING ERRCODE = 'feature_not_supported';
END;
$$;
CREATE TRIGGER change_set_history_append_only BEFORE UPDATE OR DELETE ON change_set
  FOR EACH ROW WHEN (OLD.status = 'confirmed')
  EXECUTE FUNCTION ontocore_reject_history_rewrite();
CREATE TRIGGER change_item_append_only BEFORE UPDATE OR DELETE ON change_item
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_history_rewrite();
CREATE TRIGGER governance_audit_append_only BEFORE UPDATE OR DELETE ON governance_audit
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_history_rewrite();

INSERT INTO ontocore_schema_migration (version) VALUES (2);
\endif
COMMIT;
