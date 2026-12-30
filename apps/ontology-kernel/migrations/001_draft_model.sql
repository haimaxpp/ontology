-- OntoCore P1-02: metamodel draft storage (PostgreSQL 16, psql).
-- See docs/07-engineering/元模型DDL-ontocore.md §§2.1–2.2.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = public;
SELECT pg_advisory_xact_lock(hashtextextended('ontocore.schema_migration', 0));

CREATE TABLE IF NOT EXISTS ontocore_schema_migration (
  version INTEGER PRIMARY KEY CHECK (version > 0),
  applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

SELECT NOT EXISTS (
  SELECT 1 FROM ontocore_schema_migration WHERE version = 1
) AS apply_draft_model \gset
\if :apply_draft_model

CREATE FUNCTION ontocore_set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END;
$$;

CREATE FUNCTION ontocore_reject_model_rewrite() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Stored package identities, element identities and revisions are immutable'
    USING ERRCODE = 'feature_not_supported';
END;
$$;

CREATE TABLE package (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  space TEXT NOT NULL CHECK (space IN ('core','domain')),
  package_key TEXT NOT NULL UNIQUE CHECK (
    package_key ~ '^[a-z][a-z0-9_]{0,31}$' AND package_key NOT IN ('owl','rdfs','sh')
  ),
  namespace TEXT NOT NULL UNIQUE CHECK (
    namespace = 'https://omp.local/ontology/' || package_key || '#'
  ),
  label TEXT NOT NULL,
  maintainer_key TEXT NOT NULL,
  scope TEXT CHECK (scope IS NULL OR char_length(btrim(scope)) BETWEEN 1 AND 120),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  deleted_at TIMESTAMPTZ
);

CREATE TABLE draft (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  package_id UUID NOT NULL REFERENCES package(id),
  -- The Release migration adds the FK when the referenced table exists.
  based_on_release_id UUID,
  status TEXT NOT NULL CHECK (status IN ('editing','validating','publishable','publishing','released')),
  etag BIGINT NOT NULL DEFAULT 1 CHECK (etag > 0),
  layout_json JSONB NOT NULL DEFAULT '{}',
  settings_json JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (package_id, id)
);
CREATE INDEX draft_status_idx ON draft(package_id, status);
CREATE TRIGGER draft_updated BEFORE UPDATE ON draft
  FOR EACH ROW EXECUTE FUNCTION ontocore_set_updated_at();
CREATE TRIGGER package_updated BEFORE UPDATE ON package
  FOR EACH ROW EXECUTE FUNCTION ontocore_set_updated_at();
CREATE TRIGGER package_identity_immutable BEFORE UPDATE OF package_key, namespace ON package
  FOR EACH ROW WHEN (OLD.package_key IS DISTINCT FROM NEW.package_key
                     OR OLD.namespace IS DISTINCT FROM NEW.namespace)
  EXECUTE FUNCTION ontocore_reject_model_rewrite();
CREATE TRIGGER package_preserve_reservation BEFORE DELETE ON package
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE draft_import (
  draft_id UUID NOT NULL REFERENCES draft(id),
  imported_package_id UUID NOT NULL REFERENCES package(id),
  imported_draft_id UUID NOT NULL,
  PRIMARY KEY (draft_id, imported_package_id),
  FOREIGN KEY (imported_package_id, imported_draft_id) REFERENCES draft(package_id, id),
  CHECK (draft_id <> imported_draft_id)
);

CREATE TABLE element (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  package_id UUID NOT NULL REFERENCES package(id),
  kind TEXT NOT NULL CHECK (kind IN ('object_type','property','link_type','interface',
    'constraint','data_binding','function','action','business_rule','scenario',
    'projection_spec','knowledge_ref')),
  local_name TEXT NOT NULL CHECK (local_name ~ '^[A-Za-z][A-Za-z0-9_-]*$'),
  owner_type_id UUID,
  UNIQUE (package_id, id),
  FOREIGN KEY (package_id, owner_type_id) REFERENCES element(package_id, id),
  CHECK ((kind = 'property') = (owner_type_id IS NOT NULL))
);
CREATE UNIQUE INDEX element_name_idx ON element(package_id, local_name) WHERE owner_type_id IS NULL;
CREATE UNIQUE INDEX property_name_idx ON element(owner_type_id, local_name) WHERE owner_type_id IS NOT NULL;
CREATE TRIGGER element_append_only BEFORE UPDATE OR DELETE ON element
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE element_revision (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  package_id UUID NOT NULL,
  draft_id UUID NOT NULL,
  element_id UUID NOT NULL,
  parent_revision_id UUID,
  label TEXT NOT NULL,
  definition TEXT,
  synonyms TEXT[] NOT NULL DEFAULT '{}',
  semantic_owner TEXT,
  tech_owner TEXT,
  source_ref JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  deleted_at TIMESTAMPTZ,
  UNIQUE (element_id, id),
  UNIQUE (draft_id, element_id, id),
  FOREIGN KEY (package_id, draft_id) REFERENCES draft(package_id, id),
  FOREIGN KEY (package_id, element_id) REFERENCES element(package_id, id),
  FOREIGN KEY (element_id, parent_revision_id) REFERENCES element_revision(element_id, id)
);
CREATE TRIGGER element_revision_append_only BEFORE UPDATE OR DELETE ON element_revision
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE draft_element (
  draft_id UUID NOT NULL,
  element_id UUID NOT NULL,
  revision_id UUID NOT NULL,
  PRIMARY KEY (draft_id, element_id),
  FOREIGN KEY (draft_id, element_id, revision_id)
    REFERENCES element_revision(draft_id, element_id, id)
);

CREATE TABLE object_type (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  primary_key_prop_id UUID NOT NULL REFERENCES element(id),
  super_type_id UUID REFERENCES element(id),
  color_token TEXT,
  interfaces UUID[] NOT NULL DEFAULT '{}',
  access_mode TEXT NOT NULL CHECK (access_mode IN ('virtual','projection','hybrid')),
  deferred_reason TEXT
);
CREATE TRIGGER object_type_append_only BEFORE UPDATE OR DELETE ON object_type
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE property (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  data_type TEXT NOT NULL CHECK (data_type IN ('string','integer','decimal','boolean','date','dateTime','enum')),
  required BOOLEAN NOT NULL DEFAULT false,
  enum_values JSONB,
  semantic_role TEXT,
  unit TEXT,
  sensitivity TEXT,
  deferred BOOLEAN NOT NULL DEFAULT false,
  deferred_reason TEXT,
  CHECK (NOT deferred OR nullif(btrim(deferred_reason),'') IS NOT NULL)
);
CREATE TRIGGER property_append_only BEFORE UPDATE OR DELETE ON property
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE link_type (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  source_type_id UUID NOT NULL REFERENCES element(id),
  target_type_id UUID NOT NULL REFERENCES element(id),
  cardinality TEXT NOT NULL CHECK (cardinality IN ('1:1','1:N','N:1','N:M')),
  directed BOOLEAN NOT NULL DEFAULT true,
  inverse_link_id UUID REFERENCES element(id),
  temporal_flag BOOLEAN NOT NULL DEFAULT false,
  deferred_reason TEXT
);
CREATE TRIGGER link_type_append_only BEFORE UPDATE OR DELETE ON link_type
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

-- A live typed revision and its payload must be saved in the same transaction.
-- Tombstones may omit payload. Other element kinds gain checks with their tables.
CREATE FUNCTION ontocore_require_revision_payload() RETURNS trigger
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
CREATE CONSTRAINT TRIGGER revision_payload_required AFTER INSERT ON element_revision
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
  EXECUTE FUNCTION ontocore_require_revision_payload();

INSERT INTO ontocore_schema_migration (version) VALUES (1);
\endif
COMMIT;
