-- OntoCore P1-16: local accounts, package grants and login sessions (PostgreSQL 16, psql).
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
  SELECT 1 FROM ontocore_schema_migration WHERE version = 3
) AS apply_local_identity \gset
\if :apply_local_identity

CREATE TABLE local_user (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  display_name TEXT NOT NULL,
  roles TEXT[] NOT NULL DEFAULT '{}',
  employee_code TEXT,
  external_subject TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (NOT ('authenticated_employee' = ANY(roles)))
);

CREATE TABLE local_user_package (
  user_id UUID NOT NULL REFERENCES local_user(id),
  package_key TEXT NOT NULL CHECK (package_key ~ '^[a-z][a-z0-9_]{0,31}$'),
  PRIMARY KEY (user_id, package_key)
);

CREATE TABLE local_session (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES local_user(id),
  token_hash TEXT NOT NULL UNIQUE,
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (expires_at > created_at)
);
CREATE INDEX local_session_user_idx ON local_session(user_id, expires_at);

INSERT INTO ontocore_schema_migration (version) VALUES (3);
\endif
COMMIT;
