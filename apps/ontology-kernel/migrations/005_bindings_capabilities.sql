-- OntoCore P1-06: resolvers, bindings, capabilities, scenarios and sample verification.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = public;
SELECT pg_advisory_xact_lock(hashtextextended('ontocore.schema_migration', 0));

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ontocore_schema_migration WHERE version = 4) THEN
    RAISE EXCEPTION 'Migration 004_interfaces_constraints is required';
  END IF;
END;
$$;
SELECT NOT EXISTS (
  SELECT 1 FROM ontocore_schema_migration WHERE version = 5
) AS apply_bindings_capabilities \gset
\if :apply_bindings_capabilities

CREATE TABLE object_resolver (
  revision_id UUID PRIMARY KEY REFERENCES object_type(revision_id),
  exact_function_id UUID REFERENCES element(id),
  list_function_id UUID REFERENCES element(id),
  key_map JSONB NOT NULL DEFAULT '{}',
  filter_map JSONB NOT NULL DEFAULT '{}',
  page_map JSONB NOT NULL DEFAULT '{}',
  result_map JSONB NOT NULL DEFAULT '{}',
  CHECK (exact_function_id IS NOT NULL OR list_function_id IS NOT NULL)
);
CREATE TRIGGER object_resolver_append_only BEFORE UPDATE OR DELETE ON object_resolver
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE function_def (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  side_effect BOOLEAN NOT NULL DEFAULT false CHECK (NOT side_effect),
  timeout_ms INT NOT NULL DEFAULT 5000 CHECK (timeout_ms > 0),
  param_schema JSONB NOT NULL,
  result_schema JSONB NOT NULL,
  adapter TEXT NOT NULL,
  roles TEXT[] NOT NULL DEFAULT '{}',
  scope_policy JSONB NOT NULL DEFAULT '{}',
  bind_type_ids UUID[] NOT NULL DEFAULT '{}',
  rule_ids UUID[] NOT NULL DEFAULT '{}'
);
CREATE TRIGGER function_def_append_only BEFORE UPDATE OR DELETE ON function_def
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE action_def (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  risk TEXT NOT NULL CHECK (risk IN ('L1','L2','L3')),
  roles TEXT[] NOT NULL DEFAULT '{}',
  scope_policy JSONB NOT NULL DEFAULT '{}',
  param_schema JSONB NOT NULL,
  result_schema JSONB NOT NULL,
  preconditions JSONB NOT NULL DEFAULT '[]',
  rule_ids UUID[] NOT NULL DEFAULT '{}',
  adapter TEXT NOT NULL,
  idempotent BOOLEAN NOT NULL DEFAULT true,
  confirm_required BOOLEAN NOT NULL DEFAULT true CHECK (confirm_required),
  bind_type_ids UUID[] NOT NULL DEFAULT '{}'
);
CREATE TRIGGER action_def_append_only BEFORE UPDATE OR DELETE ON action_def
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE business_rule (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  evaluator TEXT NOT NULL,
  input_map JSONB NOT NULL,
  reason_code TEXT NOT NULL,
  evidence_fields TEXT[] NOT NULL DEFAULT '{}'
);
CREATE TRIGGER business_rule_append_only BEFORE UPDATE OR DELETE ON business_rule
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE projection_spec (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  object_type_id UUID NOT NULL REFERENCES element(id),
  source_system TEXT NOT NULL,
  source_adapter TEXT NOT NULL,
  filter_json JSONB NOT NULL,
  field_map JSONB NOT NULL,
  key_fields TEXT[] NOT NULL,
  text_fields TEXT[] NOT NULL DEFAULT '{}',
  payload_fields TEXT[] NOT NULL DEFAULT '{}',
  sync_cron TEXT NOT NULL DEFAULT '*/10 * * * *',
  on_delete TEXT NOT NULL DEFAULT 'withdrawn' CHECK (on_delete = 'withdrawn')
);
CREATE TRIGGER projection_spec_append_only BEFORE UPDATE OR DELETE ON projection_spec
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE relation_binding (
  revision_id UUID PRIMARY KEY REFERENCES link_type(revision_id),
  direction TEXT NOT NULL CHECK (direction IN ('forward','reverse')),
  resolver_kind TEXT NOT NULL CHECK (resolver_kind IN ('key','function','projection')),
  source_key_id UUID NOT NULL REFERENCES element(id),
  target_key_id UUID NOT NULL REFERENCES element(id),
  function_id UUID REFERENCES element(id),
  param_map JSONB,
  result_key TEXT,
  projection_spec_id UUID REFERENCES element(id),
  projection_source_key TEXT,
  projection_target_key TEXT,
  max_age_seconds INT CHECK (max_age_seconds > 0),
  CHECK ((resolver_kind = 'function') = (function_id IS NOT NULL)),
  CHECK ((resolver_kind = 'projection') = (projection_spec_id IS NOT NULL)),
  CHECK (resolver_kind <> 'function' OR (param_map IS NOT NULL AND result_key IS NOT NULL)),
  CHECK (resolver_kind <> 'projection' OR (projection_source_key IS NOT NULL
    AND projection_target_key IS NOT NULL AND max_age_seconds IS NOT NULL))
);
CREATE TRIGGER relation_binding_append_only BEFORE UPDATE OR DELETE ON relation_binding
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE data_binding (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  target_kind TEXT NOT NULL CHECK (target_kind IN ('property','object_type')),
  target_id UUID NOT NULL REFERENCES element(id),
  mode TEXT NOT NULL CHECK (mode IN ('virtual','projection','hybrid')),
  system TEXT NOT NULL,
  path TEXT NOT NULL,
  freshness JSONB NOT NULL,
  deferred BOOLEAN NOT NULL DEFAULT false,
  deferred_reason TEXT,
  transform TEXT,
  projection_spec_id UUID REFERENCES element(id),
  CHECK (NOT deferred OR nullif(btrim(deferred_reason),'') IS NOT NULL)
);
CREATE TRIGGER data_binding_append_only BEFORE UPDATE OR DELETE ON data_binding
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE scenario (
  revision_id UUID PRIMARY KEY REFERENCES element_revision(id),
  roles TEXT[] NOT NULL DEFAULT '{}',
  include_type_ids UUID[] NOT NULL DEFAULT '{}',
  include_property_ids UUID[] NOT NULL DEFAULT '{}',
  include_link_ids UUID[] NOT NULL DEFAULT '{}',
  include_function_ids UUID[] NOT NULL DEFAULT '{}',
  include_action_ids UUID[] NOT NULL DEFAULT '{}',
  include_rule_ids UUID[] NOT NULL DEFAULT '{}',
  include_knowledge_ref_ids UUID[] NOT NULL DEFAULT '{}',
  relation_paths JSONB NOT NULL DEFAULT '[]',
  evidence_requirements JSONB NOT NULL DEFAULT '{}'
);
CREATE TRIGGER scenario_append_only BEFORE UPDATE OR DELETE ON scenario
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE binding_verification (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  draft_id UUID NOT NULL REFERENCES draft(id),
  element_id UUID NOT NULL REFERENCES element(id),
  revision_id UUID NOT NULL REFERENCES element_revision(id),
  dependency_ids UUID[] NOT NULL DEFAULT '{}',
  readiness TEXT NOT NULL CHECK (readiness IN ('defined','bound','verified')),
  environment TEXT NOT NULL CHECK (environment IN ('sample','live')),
  evidence_id TEXT NOT NULL,
  trace_id TEXT NOT NULL,
  collected_at TIMESTAMPTZ NOT NULL,
  UNIQUE (draft_id, element_id, environment)
);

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
    WHEN 'function' THEN EXISTS (SELECT 1 FROM public.function_def WHERE revision_id = NEW.id)
    WHEN 'action' THEN EXISTS (SELECT 1 FROM public.action_def WHERE revision_id = NEW.id)
    WHEN 'business_rule' THEN EXISTS (SELECT 1 FROM public.business_rule WHERE revision_id = NEW.id)
    WHEN 'scenario' THEN EXISTS (SELECT 1 FROM public.scenario WHERE revision_id = NEW.id)
    WHEN 'data_binding' THEN EXISTS (SELECT 1 FROM public.data_binding WHERE revision_id = NEW.id)
    WHEN 'projection_spec' THEN EXISTS (SELECT 1 FROM public.projection_spec WHERE revision_id = NEW.id)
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

INSERT INTO ontocore_schema_migration (version) VALUES (5);
\endif
COMMIT;
