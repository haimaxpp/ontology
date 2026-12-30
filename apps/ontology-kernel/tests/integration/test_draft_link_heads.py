from uuid import UUID

from app.model.link_changes import Cardinality, LinkCardinalityEdit, preview_link_cardinality_change
from app.persistence.draft_links import load_draft_link_head

from .pg_test_support import Database


ITSM_DRAFT = UUID("00000000-0000-4000-8000-000000000012")
OTHER_ITSM_DRAFT = UUID("00000000-0000-4000-8000-000000000013")
WORKS_IN = UUID("00000000-0000-4000-8000-000000000027")
ASSIGNED_TO = UUID("00000000-0000-4000-8000-000000000028")
BASE_REVISION = UUID("00000000-0000-4000-8000-000000000038")
NEW_REVISION = UUID("00000000-0000-4000-8000-000000000048")


def test_preview_uses_postgres_head_without_saving(seeded_database: Database) -> None:
    with seeded_database.connect() as connection:
        head = load_draft_link_head(connection, ITSM_DRAFT, ASSIGNED_TO)
        assert head is not None

        preview = preview_link_cardinality_change(
            head, LinkCardinalityEdit(ASSIGNED_TO, BASE_REVISION, "N:M")
        )

        assert preview is not None
        assert (preview.before, preview.after) == (Cardinality.MANY_TO_ONE, Cardinality.MANY_TO_MANY)
        assert preview.base_etag == 1

    with seeded_database.connect() as connection:
        assert load_draft_link_head(connection, ITSM_DRAFT, ASSIGNED_TO) == head


def test_loader_does_not_fall_back_to_another_draft_or_import(seeded_database: Database) -> None:
    with seeded_database.connect() as connection:
        assert load_draft_link_head(connection, OTHER_ITSM_DRAFT, ASSIGNED_TO) is None
        assert load_draft_link_head(connection, ITSM_DRAFT, WORKS_IN) is None


def test_loader_ignores_revisions_outside_the_head_and_excludes_tombstones(
    seeded_database: Database,
) -> None:
    with seeded_database.connect() as connection:
        connection.execute(
            "INSERT INTO element_revision (id, package_id, draft_id, element_id, parent_revision_id, label, deleted_at) "
            "SELECT %s, package_id, draft_id, element_id, id, label, now() "
            "FROM element_revision WHERE id = %s",
            (NEW_REVISION, BASE_REVISION),
        )
        connection.execute(
            "INSERT INTO link_type (revision_id, source_type_id, target_type_id, cardinality) "
            "SELECT %s, source_type_id, target_type_id, cardinality FROM link_type WHERE revision_id = %s",
            (NEW_REVISION, BASE_REVISION),
        )
        head = load_draft_link_head(connection, ITSM_DRAFT, ASSIGNED_TO)
        assert head is not None
        assert head.revision_id == BASE_REVISION

        connection.execute(
            "UPDATE draft_element SET revision_id = %s WHERE draft_id = %s AND element_id = %s",
            (NEW_REVISION, ITSM_DRAFT, ASSIGNED_TO),
        )
        assert load_draft_link_head(connection, ITSM_DRAFT, ASSIGNED_TO) is None
