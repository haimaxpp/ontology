from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from psycopg import Connection
from psycopg.rows import TupleRow

from app.main import app

from .pg_test_support import KERNEL_ROOT, Database

CORE_DRAFT = UUID("00000000-0000-4000-8000-000000000011")
DRAFT = UUID("00000000-0000-4000-8000-000000000012")
LINK = UUID("00000000-0000-4000-8000-000000000028")
ORIGINAL = UUID("00000000-0000-4000-8000-000000000038")
PREVIEW = f"/api/v1/packages/itsm/drafts/{DRAFT}/changes/preview"
MIGRATION = KERNEL_ROOT / "migrations" / "002_draft_changes.sql"


@pytest.fixture
def governance_db(seeded_database: Database) -> Database:
    seeded_database.psql(MIGRATION.read_text(encoding="utf-8"))
    return seeded_database


@pytest.fixture
def client(governance_db: Database) -> Iterator[TestClient]:
    from app.api.governance import get_governance_connection, get_governance_principal
    from app.model.draft_changes import GovernancePrincipal

    opening = Lock()

    def connect() -> Connection[TupleRow]:
        # The fixture's libpq environment patch is process-wide. Serialize only
        # opening connections, not the two independent database transactions.
        with opening:
            return governance_db.connect()

    with pytest.MonkeyPatch.context() as overrides:
        overrides.setitem(
            app.dependency_overrides,
            get_governance_principal,
            lambda: GovernancePrincipal("engineer-a", frozenset({"ont_engineer"}), frozenset({"itsm"})),
        )
        overrides.setitem(app.dependency_overrides, get_governance_connection, lambda: connect)
        with TestClient(app) as http:
            yield http


def _preview(client: TestClient, cardinality: str = "N:M", base: UUID = ORIGINAL) -> Response:
    return client.post(PREVIEW, json={"source": "manual", "operations": [{
        "kind": "update_link_cardinality",
        "elementId": str(LINK),
        "baseRevisionId": str(base),
        "cardinality": cardinality,
    }]})


def _apply(client: TestClient, change_id: str, action: str, etag: str = '"1"') -> Response:
    return client.post(f"/api/v1/changes/{change_id}/{action}", headers={"If-Match": etag})


def _head(database: Database) -> tuple:
    with database.connect() as connection:
        return connection.execute(
            """
            SELECT d.etag, d.status, h.revision_id, l.cardinality, r.parent_revision_id
            FROM draft d JOIN draft_element h ON h.draft_id = d.id
            JOIN element_revision r ON r.id = h.revision_id
            JOIN link_type l ON l.revision_id = h.revision_id
            WHERE d.id = %s AND h.element_id = %s
            """, (DRAFT, LINK),
        ).fetchone()


def _counts(database: Database) -> tuple:
    with database.connect() as connection:
        return connection.execute("""
            SELECT (SELECT count(*) FROM change_set), (SELECT count(*) FROM change_item),
                   (SELECT count(*) FROM governance_audit),
                   (SELECT count(*) FROM element_revision WHERE element_id = %s)
        """, (LINK,)).fetchone()


def test_preview_confirm_undo_appends_revisions_and_audit(client: TestClient, governance_db: Database) -> None:
    with governance_db.connect() as conn:
        conn.execute("UPDATE draft SET status = 'publishable' WHERE id = %s", (DRAFT,))
    preview = _preview(client)
    assert preview.status_code == 200, preview.json()
    payload = preview.json()
    assert preview.headers["etag"] == '"1"'
    assert payload["diff"] == [{"elementId": str(LINK), "field": "cardinality", "before": "N:1", "after": "N:M"}]
    assert payload["impact"]["requiresRevalidation"] is True
    assert _head(governance_db) == (1, "publishable", ORIGINAL, "N:1", None)
    assert _counts(governance_db) == (1, 0, 0, 1)

    confirmed = _apply(client, payload["changeSetId"], "confirm")
    assert confirmed.status_code == 200, confirmed.json()
    assert confirmed.headers["etag"] == '"2"'
    new_head = UUID(confirmed.json()["revisions"][0]["revisionId"])
    assert new_head != ORIGINAL
    assert confirmed.json()["canvasDiff"] == {"updatedEdges": [{"id": str(LINK), "cardinality": "N:M"}]}
    assert _head(governance_db) == (2, "editing", new_head, "N:M", ORIGINAL)

    undone = _apply(client, payload["changeSetId"], "undo", "2")
    assert undone.status_code == 200, undone.json()
    assert undone.headers["etag"] == '"3"'
    assert undone.json()["undoOf"] == payload["changeSetId"]
    restored = UUID(undone.json()["revisions"][0]["revisionId"])
    assert restored not in (ORIGINAL, new_head)
    assert _head(governance_db) == (3, "editing", restored, "N:1", new_head)
    assert _apply(client, payload["changeSetId"], "undo", "3").status_code == 409
    assert _apply(client, undone.json()["changeSetId"], "undo", "3").status_code == 409
    assert _counts(governance_db) == (2, 2, 2, 3)
    with governance_db.connect() as conn:
        assert conn.execute("SELECT count(DISTINCT (to_jsonb(l) - 'revision_id' - 'cardinality')) FROM link_type l WHERE revision_id = ANY(%s)", ([ORIGINAL, new_head, restored],)).fetchone() == (1,)
        assert conn.execute("SELECT actor_id, outcome FROM governance_audit ORDER BY id").fetchall() == [("engineer-a", "success"), ("engineer-a", "success")]


def test_noop_and_stale_request_do_not_add_preview(client: TestClient, governance_db: Database) -> None:
    noop = _preview(client, "N:1")
    assert noop.status_code == 200
    assert noop.json()["changeSetId"] is None
    assert noop.json()["diff"] == []
    assert noop.json()["impact"]["requiresRevalidation"] is False
    stale = _preview(client, "N:1", base=LINK)
    assert stale.status_code == 409
    assert stale.json()["code"] == "draft_conflict"
    assert _counts(governance_db) == (0, 0, 0, 1)


def test_imported_draft_change_blocks_confirm_with_same_local_etag(client: TestClient, governance_db: Database) -> None:
    preview = _preview(client)
    assert preview.status_code == 200
    with governance_db.connect() as conn:
        conn.execute("UPDATE draft SET etag = etag + 1 WHERE id = %s", (CORE_DRAFT,))
    confirm = _apply(client, preview.json()["changeSetId"], "confirm")
    assert confirm.status_code == 409
    assert confirm.json()["code"] == "draft_conflict"
    assert _head(governance_db)[2:4] == (ORIGINAL, "N:1")
    assert _counts(governance_db) == (1, 0, 0, 1)


def test_undo_preserves_later_unrelated_draft_updates(client: TestClient, governance_db: Database) -> None:
    change_id = _preview(client).json()["changeSetId"]
    assert _apply(client, change_id, "confirm").status_code == 200
    with governance_db.connect() as conn:
        conn.execute("UPDATE draft SET etag = 3, layout_json = '{\"zoom\":2}' WHERE id = %s", (DRAFT,))
    undone = _apply(client, change_id, "undo", "3")
    assert undone.status_code == 200, undone.json()
    assert undone.json()["etag"] == 4
    with governance_db.connect() as conn:
        assert conn.execute("SELECT layout_json FROM draft WHERE id = %s", (DRAFT,)).fetchone() == ({"zoom": 2},)


def test_only_one_concurrent_confirmation_applies(client: TestClient, governance_db: Database) -> None:
    change_id = _preview(client).json()["changeSetId"]
    rendezvous = Barrier(2, timeout=20)

    def confirm() -> int:
        rendezvous.wait()
        return _apply(client, change_id, "confirm").status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(confirm) for _ in range(2)]
        assert sorted(result.result(timeout=30) for result in results) == [200, 409]
    assert _counts(governance_db) == (1, 1, 1, 2)


def test_failed_audit_rolls_back_confirmation(client: TestClient, governance_db: Database) -> None:
    change_id = _preview(client).json()["changeSetId"]
    governance_db.psql("ALTER TABLE governance_audit ADD CHECK (outcome <> 'success');")
    with TestClient(app, raise_server_exceptions=False) as http:
        failed = _apply(http, change_id, "confirm")
    assert failed.status_code == 503
    assert failed.json()["code"] == "dependency_unavailable"
    assert _head(governance_db)[2:4] == (ORIGINAL, "N:1")
    assert _counts(governance_db) == (1, 0, 0, 1)
    with governance_db.connect() as conn:
        assert conn.execute("SELECT status, applied_etag FROM change_set").fetchone() == ("preview", None)


@pytest.mark.parametrize("etag", ["*", 'W/"1"', '"1", "2"', "-1", "0", "9223372036854775808"])
def test_if_match_must_be_a_single_positive_bigint(client: TestClient, etag: str) -> None:
    change_id = _preview(client).json()["changeSetId"]
    invalid = _apply(client, change_id, "confirm", etag)
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "validation_error"


def test_missing_and_multiple_if_match_headers_are_rejected(client: TestClient) -> None:
    change_id = _preview(client).json()["changeSetId"]
    url = f"/api/v1/changes/{change_id}/confirm"
    assert client.post(url).status_code == 400
    assert client.post(url, headers=[("If-Match", "1"), ("If-Match", "1")]).status_code == 400


def test_unsupported_cardinality_and_tightening_are_reported(
    client: TestClient, governance_db: Database,
) -> None:
    invalid = _preview(client, "N:X")
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "validation_error"
    assert _counts(governance_db) == (0, 0, 0, 1)
    tightened = _preview(client, "1:1")
    assert tightened.status_code == 200, tightened.json()
    assert tightened.json()["impact"] == {"requiresRevalidation": True, "tightensCardinality": True}
    relaxed = _preview(client, "N:M")
    assert relaxed.json()["impact"] == {"requiresRevalidation": True, "tightensCardinality": False}


def test_preview_rejects_inverse_relation_without_writing_a_changeset(
    client: TestClient, governance_db: Database,
) -> None:
    with governance_db.connect() as conn:
        inverse = conn.execute("""
            INSERT INTO element(package_id, kind, local_name)
            SELECT package_id, 'link_type', 'reverseAssignedTo' FROM draft WHERE id = %s
            RETURNING id, package_id
        """, (DRAFT,)).fetchone()
        revision = conn.execute("""
            INSERT INTO element_revision(package_id, draft_id, element_id, label)
            VALUES (%s, %s, %s, 'Reverse assignment') RETURNING id
        """, (inverse[1], DRAFT, inverse[0])).fetchone()[0]
        conn.execute("""
            INSERT INTO link_type(revision_id, source_type_id, target_type_id, cardinality, inverse_link_id)
            SELECT %s, target_type_id, source_type_id, 'N:M', %s FROM link_type WHERE revision_id = %s
        """, (revision, LINK, ORIGINAL))
        conn.execute("INSERT INTO draft_element VALUES (%s, %s, %s)", (DRAFT, inverse[0], revision))
    preview = _preview(client)
    assert preview.status_code == 409
    assert preview.json()["code"] == "impact_blocked"
    assert _counts(governance_db) == (0, 0, 0, 1)


@pytest.mark.parametrize("update", [
    {"source": "ai"}, {"operations": []}, {"actorId": "engineer-b"},
    {"operations": [{"kind": "delete_link"}]},
])
def test_invalid_preview_body_cannot_create_a_record(
    client: TestClient, governance_db: Database, update: dict[str, object],
) -> None:
    valid = {"source": "manual", "operations": [{
        "kind": "update_link_cardinality", "elementId": str(LINK),
        "baseRevisionId": str(ORIGINAL), "cardinality": "N:M",
    }]}
    response = client.post(PREVIEW, json={**valid, **update})
    assert response.status_code == 400
    assert response.json()["code"] == "validation_error"
    assert _counts(governance_db) == (0, 0, 0, 1)


def test_confirmation_checks_preview_owner_and_current_package_scope(
    client: TestClient, governance_db: Database,
) -> None:
    from app.api.governance import get_governance_principal
    from app.model.draft_changes import GovernancePrincipal

    change_id = _preview(client).json()["changeSetId"]
    with pytest.MonkeyPatch.context() as overrides:
        for principal in (
            GovernancePrincipal("engineer-b", frozenset({"ont_engineer"}), frozenset({"itsm"})),
            GovernancePrincipal("engineer-a", frozenset({"ont_engineer"}), frozenset({"core"})),
            GovernancePrincipal("engineer-a", frozenset({"runtime_user"}), frozenset({"itsm"})),
        ):
            overrides.setitem(app.dependency_overrides, get_governance_principal, lambda: principal)
            response = _apply(client, change_id, "confirm")
            assert response.status_code == 403
            assert response.json()["code"] == "not_authorized"
    assert _counts(governance_db) == (1, 0, 0, 1)
    assert _apply(client, change_id, "confirm").status_code == 200


def test_current_package_writer_can_undo_and_is_attributed_separately(
    client: TestClient, governance_db: Database,
) -> None:
    from app.api.governance import get_governance_principal
    from app.model.draft_changes import GovernancePrincipal

    change_id = _preview(client).json()["changeSetId"]
    assert _apply(client, change_id, "confirm").status_code == 200
    with pytest.MonkeyPatch.context() as overrides:
        overrides.setitem(app.dependency_overrides, get_governance_principal, lambda: GovernancePrincipal(
            "engineer-b", frozenset({"ont_engineer"}), frozenset({"core"}),
        ))
        assert _apply(client, change_id, "undo", "2").status_code == 403
        overrides.setitem(app.dependency_overrides, get_governance_principal, lambda: GovernancePrincipal(
            "engineer-b", frozenset({"ont_engineer"}), frozenset({"itsm"}),
        ))
        assert _apply(client, change_id, "undo", "2").status_code == 200
    with governance_db.connect() as conn:
        assert conn.execute("SELECT event_type, actor_id FROM governance_audit ORDER BY id").fetchall() == [
            ("change_confirmed", "engineer-a"), ("change_undone", "engineer-b"),
        ]


def test_undo_rejects_head_replaced_even_if_cardinality_matches_again(
    client: TestClient, governance_db: Database,
) -> None:
    original_change = _preview(client).json()["changeSetId"]
    assert _apply(client, original_change, "confirm").status_code == 200
    for desired, etag in (("1:1", "2"), ("N:M", "3")):
        previous = _head(governance_db)[2]
        later = _preview(client, desired, previous)
        assert later.status_code == 200
        change = _apply(client, later.json()["changeSetId"], "confirm", etag)
        assert change.status_code == 200
    current = _head(governance_db)
    assert _apply(client, original_change, "undo", "4").status_code == 409
    assert _head(governance_db) == current
    assert _counts(governance_db) == (3, 3, 3, 4)


@pytest.mark.parametrize("action", ["confirm", "undo"])
def test_endpoint_revision_is_revalidated_at_same_draft_etags(
    client: TestClient, governance_db: Database, action: str,
) -> None:
    change_id = _preview(client).json()["changeSetId"]
    if action == "undo":
        assert _apply(client, change_id, "confirm").status_code == 200
    with governance_db.connect() as conn:
        # Independently exercise endpoint revision comparison, not an etag mismatch.
        employee_revision = UUID("00000000-0000-4000-8000-000000000031")
        new_revision, employee = conn.execute("""
            INSERT INTO element_revision (package_id, draft_id, element_id, parent_revision_id, label)
            SELECT package_id, draft_id, element_id, id, 'Updated sample Employee'
            FROM element_revision WHERE id = %s RETURNING id, element_id
        """, (employee_revision,)).fetchone()
        conn.execute("""
            INSERT INTO object_type (revision_id, primary_key_prop_id, access_mode)
            SELECT %s, primary_key_prop_id, access_mode FROM object_type WHERE revision_id = %s
        """, (new_revision, employee_revision))
        conn.execute("UPDATE draft_element SET revision_id = %s WHERE draft_id = %s AND element_id = %s", (
            new_revision, CORE_DRAFT, employee,
        ))
    head, counts = _head(governance_db), _counts(governance_db)
    response = _apply(client, change_id, action, str(head[0]))
    assert response.status_code == 409
    assert response.json()["code"] == "draft_conflict"
    assert _head(governance_db) == head
    assert _counts(governance_db) == counts


def test_undo_rejects_new_inbound_inverse_reference(client: TestClient, governance_db: Database) -> None:
    change_id = _preview(client).json()["changeSetId"]
    assert _apply(client, change_id, "confirm").status_code == 200
    with governance_db.connect() as conn:
        inverse = conn.execute("""
            INSERT INTO element(package_id, kind, local_name)
            SELECT package_id, 'link_type', 'reverseAssignedTo' FROM draft WHERE id = %s
            RETURNING id, package_id
        """, (DRAFT,)).fetchone()
        revision = conn.execute("""
            INSERT INTO element_revision(package_id, draft_id, element_id, label)
            VALUES (%s, %s, %s, 'Reverse assignment') RETURNING id
        """, (inverse[1], DRAFT, inverse[0])).fetchone()[0]
        conn.execute("""
            INSERT INTO link_type(revision_id, source_type_id, target_type_id, cardinality, inverse_link_id)
            SELECT %s, target_type_id, source_type_id, 'N:M', %s FROM link_type WHERE revision_id = %s
        """, (revision, LINK, ORIGINAL))
        conn.execute("INSERT INTO draft_element VALUES (%s, %s, %s)", (DRAFT, inverse[0], revision))
        conn.execute("UPDATE draft SET etag = 3 WHERE id = %s", (DRAFT,))
    response = _apply(client, change_id, "undo", "3")
    assert response.status_code == 409
    assert response.json()["code"] == "impact_blocked"
    assert _counts(governance_db) == (1, 1, 1, 2)


def test_migration_replay_preserves_confirmed_history(client: TestClient, governance_db: Database) -> None:
    change_id = _preview(client).json()["changeSetId"]
    assert _apply(client, change_id, "confirm").status_code == 200
    governance_db.psql(MIGRATION.read_text(encoding="utf-8"))
    assert _counts(governance_db) == (1, 1, 1, 2)
    with governance_db.connect() as conn:
        assert conn.execute("SELECT version FROM ontocore_schema_migration ORDER BY version").fetchall() == [(1,), (2,)]
