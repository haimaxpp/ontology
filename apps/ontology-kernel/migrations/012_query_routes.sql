-- OntoCore P1-21: draft query routes frozen into published registries.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = public;
SELECT pg_advisory_xact_lock(hashtextextended('ontocore.schema_migration', 0));

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ontocore_schema_migration WHERE version = 11) THEN
    RAISE EXCEPTION 'Migration 011_schema_catalog is required';
  END IF;
END;
$$;
SELECT NOT EXISTS (
  SELECT 1 FROM ontocore_schema_migration WHERE version = 12
) AS apply_query_routes \gset
\if :apply_query_routes

ALTER TABLE element DROP CONSTRAINT IF EXISTS element_kind_check;
ALTER TABLE element ADD CONSTRAINT element_kind_check CHECK (kind IN (
  'object_type','property','link_type','interface',
  'constraint','data_binding','function','action','business_rule','scenario',
  'projection_spec','knowledge_ref','query_route'
));

CREATE TABLE query_route_def (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  scope TEXT NOT NULL CHECK (scope IN ('domain', 'object')),
  object_type_id UUID REFERENCES element(id),
  channel TEXT NOT NULL CHECK (channel IN ('api', 'sql')),
  CHECK (
    (scope = 'domain' AND object_type_id IS NULL)
    OR (scope = 'object' AND object_type_id IS NOT NULL)
  )
);
CREATE TRIGGER query_route_def_append_only BEFORE UPDATE OR DELETE ON query_route_def
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

INSERT INTO ontocore_schema_migration (version) VALUES (12);
\endif
COMMIT;
