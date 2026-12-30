-- OntoCore P1-03.c: interface/constraint payloads and builtin Core interfaces.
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
  SELECT 1 FROM ontocore_schema_migration WHERE version = 4
) AS apply_interfaces_constraints \gset
\if :apply_interfaces_constraints

CREATE TABLE interface_def (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  required_props JSONB NOT NULL DEFAULT '[]',
  required_links JSONB NOT NULL DEFAULT '[]',
  builtin BOOLEAN NOT NULL DEFAULT false
);
CREATE TRIGGER interface_def_append_only BEFORE UPDATE OR DELETE ON interface_def
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE constraint_def (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  target_kind TEXT NOT NULL CHECK (target_kind IN ('object_type','property','link_type')),
  target_id UUID NOT NULL REFERENCES element(id),
  kind TEXT NOT NULL CHECK (kind IN ('shacl_shape','axiom','note')),
  payload JSONB NOT NULL DEFAULT '{}'
);
CREATE TRIGGER constraint_def_append_only BEFORE UPDATE OR DELETE ON constraint_def
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE OR REPLACE FUNCTION ontocore_require_revision_payload() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  payload_present BOOLEAN;
BEGIN
  IF NEW.deleted_at IS NOT NULL THEN
    RETURN NULL;
  END IF;

  SELECT CASE kind
    WHEN 'object_type' THEN EXISTS (SELECT 1 FROM public.object_type WHERE revision_id = NEW.id)
    WHEN 'property' THEN EXISTS (SELECT 1 FROM public.property WHERE revision_id = NEW.id)
    WHEN 'link_type' THEN EXISTS (SELECT 1 FROM public.link_type WHERE revision_id = NEW.id)
    WHEN 'interface' THEN EXISTS (SELECT 1 FROM public.interface_def WHERE revision_id = NEW.id)
    WHEN 'constraint' THEN EXISTS (SELECT 1 FROM public.constraint_def WHERE revision_id = NEW.id)
    ELSE true
  END INTO payload_present
  FROM public.element WHERE id = NEW.element_id;

  IF payload_present IS NOT TRUE THEN
    RAISE EXCEPTION 'Live model revision is missing its type payload'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NULL;
END;
$$;

-- Seed P1 builtin interfaces onto the Core working draft when that draft exists.
DO $$
DECLARE
  core_package UUID;
  core_draft UUID;
  item RECORD;
BEGIN
  SELECT p.id, d.id INTO core_package, core_draft
  FROM package p
  JOIN draft d ON d.package_id = p.id
  WHERE p.package_key = 'core' AND p.deleted_at IS NULL AND d.status <> 'released'
  ORDER BY d.created_at, d.id
  LIMIT 1;
  IF core_draft IS NULL THEN
    RETURN;
  END IF;

  FOR item IN
    SELECT * FROM (VALUES
      ('00000000-0000-4000-8000-000000000041'::uuid, '00000000-0000-4000-8000-000000000051'::uuid, 'Identifiable', '可标识'),
      ('00000000-0000-4000-8000-000000000042'::uuid, '00000000-0000-4000-8000-000000000052'::uuid, 'HasLifecycle', '有生命周期'),
      ('00000000-0000-4000-8000-000000000043'::uuid, '00000000-0000-4000-8000-000000000053'::uuid, 'HasOwner', '有负责人')
    ) AS builtin(element_id, revision_id, local_name, label)
  LOOP
    IF EXISTS (SELECT 1 FROM element WHERE package_id = core_package AND local_name = item.local_name) THEN
      CONTINUE;
    END IF;
    INSERT INTO element (id, package_id, kind, local_name)
    VALUES (item.element_id, core_package, 'interface', item.local_name);
    INSERT INTO element_revision (id, package_id, draft_id, element_id, label)
    VALUES (item.revision_id, core_package, core_draft, item.element_id, item.label);
    INSERT INTO draft_element (draft_id, element_id, revision_id)
    VALUES (core_draft, item.element_id, item.revision_id);
    INSERT INTO interface_def (revision_id, builtin) VALUES (item.revision_id, true);
  END LOOP;
END;
$$;

INSERT INTO ontocore_schema_migration (version) VALUES (4);
\endif
COMMIT;
