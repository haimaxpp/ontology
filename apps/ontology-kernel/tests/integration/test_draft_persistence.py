from uuid import UUID

import psycopg
import pytest

from .pg_test_support import MIGRATION, Database


OTHER_ITSM_DRAFT = UUID("00000000-0000-4000-8000-000000000013")
ASSIGNED_TO = UUID("00000000-0000-4000-8000-000000000028")
ASSIGNED_TO_REVISION = UUID("00000000-0000-4000-8000-000000000038")


def test_migration_rerun_preserves_data_and_version(seeded_database: Database) -> None:
    seeded_database.psql(MIGRATION.read_text(encoding="utf-8"))

    with seeded_database.connect() as connection:
        assert connection.execute("SELECT version FROM ontocore_schema_migration").fetchall() == [(1,)]
        assert connection.execute("SELECT package_key FROM package ORDER BY package_key").fetchall() == [
            ("core",), ("itsm",),
        ]
        assert connection.execute("SELECT count(*) FROM draft_import").fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM object_type").fetchone() == (3,)


def test_failed_migration_rolls_back_preceding_ddl(database: Database) -> None:
    database.psql("CREATE TABLE link_type (collision integer);")

    result = database.psql(MIGRATION.read_text(encoding="utf-8"), check=False)

    assert result.returncode == 3
    assert "42P07" in result.stderr  # duplicate_table on the deliberately pre-existing table
    with database.connect() as connection:
        assert connection.execute(
            "SELECT to_regclass('public.package'), to_regclass('public.ontocore_schema_migration')"
        ).fetchone() == (None, None)
        assert connection.execute("SELECT collision FROM link_type").fetchall() == []


def test_package_key_cannot_be_reused(seeded_database: Database) -> None:
    with seeded_database.connect() as connection, pytest.raises(psycopg.errors.UniqueViolation):
        connection.execute(
            "INSERT INTO package (space, package_key, namespace, label, maintainer_key) "
            "VALUES ('domain', 'itsm', 'https://omp.local/ontology/itsm#', 'duplicate', 'test')"
        )


def test_package_identity_cannot_be_renamed(seeded_database: Database) -> None:
    with pytest.raises(psycopg.errors.FeatureNotSupported), seeded_database.connect() as connection:
        connection.execute(
            "UPDATE package SET package_key = 'retitled', namespace = 'https://omp.local/ontology/retitled#' "
            "WHERE package_key = 'itsm'"
        )


def test_retired_package_still_reserves_its_key(seeded_database: Database) -> None:
    with seeded_database.connect() as connection:
        connection.execute(
            "INSERT INTO package (space, package_key, namespace, label, maintainer_key, deleted_at) "
            "VALUES ('domain', 'retired', 'https://omp.local/ontology/retired#', 'retired', 'test', now())"
        )
    with pytest.raises(psycopg.errors.FeatureNotSupported), seeded_database.connect() as connection:
        connection.execute("DELETE FROM package WHERE package_key = 'retired'")
    with pytest.raises(psycopg.errors.UniqueViolation), seeded_database.connect() as connection:
        connection.execute(
            "INSERT INTO package (space, package_key, namespace, label, maintainer_key) "
            "VALUES ('domain', 'retired', 'https://omp.local/ontology/retired#', 'new domain', 'test')"
        )


def test_live_link_revision_requires_its_payload_at_commit(seeded_database: Database) -> None:
    with pytest.raises(psycopg.errors.CheckViolation), seeded_database.connect() as connection:
        connection.execute(
            "INSERT INTO element_revision (package_id, draft_id, element_id, parent_revision_id, label) "
            "SELECT package_id, draft_id, element_id, id, label FROM element_revision WHERE id = %s",
            (ASSIGNED_TO_REVISION,),
        )


def test_link_head_rejects_revision_from_another_draft(seeded_database: Database) -> None:
    with seeded_database.connect() as connection, pytest.raises(psycopg.errors.ForeignKeyViolation):
        connection.execute(
            "INSERT INTO draft_element (draft_id, element_id, revision_id) VALUES (%s, %s, %s)",
            (OTHER_ITSM_DRAFT, ASSIGNED_TO, ASSIGNED_TO_REVISION),
        )


def test_link_revision_is_append_only(seeded_database: Database) -> None:
    with seeded_database.connect() as connection, pytest.raises(psycopg.errors.FeatureNotSupported):
        connection.execute(
            "UPDATE link_type SET cardinality = 'N:M' WHERE revision_id = %s",
            (ASSIGNED_TO_REVISION,),
        )
    with seeded_database.connect() as connection, pytest.raises(psycopg.errors.FeatureNotSupported):
        connection.execute("DELETE FROM element_revision WHERE id = %s", (ASSIGNED_TO_REVISION,))


def test_schema_and_draft_survive_test_server_restart(seeded_database: Database) -> None:
    with seeded_database.connect() as connection:
        start_before = connection.execute("SELECT pg_postmaster_start_time()").fetchone()

    seeded_database.cluster.compose("stop", "postgres")
    seeded_database.cluster.start()

    with seeded_database.connect() as connection:
        assert connection.execute("SELECT pg_postmaster_start_time()").fetchone() != start_before
        assert connection.execute("SELECT status FROM draft ORDER BY id").fetchall() == [
            ("editing",), ("editing",), ("editing",),
        ]
        assert connection.execute("SELECT version FROM ontocore_schema_migration").fetchall() == [(1,)]
