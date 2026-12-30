-- OntoCore P1-11: confirmed sample actions, tokens, idempotency and audit.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = public;
SELECT pg_advisory_xact_lock(hashtextextended('ontocore.schema_migration', 0));

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ontocore_schema_migration WHERE version = 6) THEN
    RAISE EXCEPTION 'Migration 006_release_sets is required';
  END IF;
END;
$$;
SELECT NOT EXISTS (
  SELECT 1 FROM ontocore_schema_migration WHERE version = 7
) AS apply_confirmed_actions \gset
\if :apply_confirmed_actions

CREATE TABLE action_audit (
  id BIGSERIAL PRIMARY KEY,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  trace_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  employee_code TEXT,
  roles TEXT[] NOT NULL,
  package_key TEXT NOT NULL,
  action_name TEXT NOT NULL,
  scenario_key TEXT,
  release_set_id UUID NOT NULL REFERENCES release_set(id),
  params_digest TEXT,
  target_key TEXT,
  phase TEXT NOT NULL,
  outcome TEXT NOT NULL,
  adapter_ok BOOLEAN,
  client_key UUID,
  detail JSONB NOT NULL DEFAULT '{}'
);
CREATE INDEX action_audit_time_idx ON action_audit(created_at);
CREATE TRIGGER action_audit_append_only BEFORE UPDATE OR DELETE ON action_audit
  FOR EACH ROW EXECUTE FUNCTION ontocore_reject_model_rewrite();

CREATE TABLE confirm_token (
  token_digest TEXT PRIMARY KEY,
  release_set_id UUID NOT NULL REFERENCES release_set(id),
  pointer_version BIGINT NOT NULL,
  package_key TEXT NOT NULL,
  action_name TEXT NOT NULL,
  scenario_key TEXT,
  user_id TEXT NOT NULL,
  employee_code TEXT,
  target_key TEXT NOT NULL,
  client_key UUID NOT NULL,
  payload_digest TEXT NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL,
  used_at TIMESTAMPTZ
);

CREATE TABLE action_idempotency (
  user_id TEXT NOT NULL,
  package_key TEXT NOT NULL,
  action_name TEXT NOT NULL,
  client_key UUID NOT NULL,
  release_set_id UUID NOT NULL REFERENCES release_set(id),
  payload_digest TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('in_flight','succeeded','failed','unknown')),
  result JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, package_key, action_name, client_key)
);

CREATE TABLE urge_lease (
  operator_id TEXT NOT NULL,
  ticket_no TEXT NOT NULL,
  client_key UUID NOT NULL,
  until_at TIMESTAMPTZ NOT NULL,
  PRIMARY KEY (operator_id, ticket_no)
);

INSERT INTO ontocore_schema_migration (version) VALUES (7);
\endif
COMMIT;
