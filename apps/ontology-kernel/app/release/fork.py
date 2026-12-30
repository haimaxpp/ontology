"""Fork released drafts into new working copies while keeping stable element IDs."""

from __future__ import annotations

from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg.types.json import Jsonb

from app.persistence.binding_changes import copy_binding_payload


def fork_released_draft(
    conn: Connection[TupleRow], *, package_id: UUID, source_draft_id: UUID, release_id: UUID,
) -> UUID:
    source = conn.execute(
        "SELECT layout_json, settings_json FROM draft WHERE id = %s", (source_draft_id,),
    ).fetchone()
    new_id = uuid4()
    conn.execute("""
        INSERT INTO draft (id, package_id, based_on_release_id, status, etag, layout_json, settings_json)
        VALUES (%s, %s, %s, 'editing', 1, %s, %s)
    """, (new_id, package_id, release_id, Jsonb(source[0]), Jsonb(source[1])))
    heads = conn.execute("""
        SELECT h.element_id, h.revision_id, e.kind, r.label, r.definition, r.synonyms,
               r.semantic_owner, r.tech_owner, r.source_ref, r.deleted_at
        FROM draft_element h
        JOIN element e ON e.id = h.element_id
        JOIN element_revision r ON r.id = h.revision_id
        WHERE h.draft_id = %s
        ORDER BY e.kind, e.local_name
    """, (source_draft_id,)).fetchall()
    for (
        element_id, revision_id, kind, label, definition, synonyms,
        semantic_owner, tech_owner, source_ref, deleted_at,
    ) in heads:
        new_revision = uuid4()
        conn.execute("""
            INSERT INTO element_revision (
              id, package_id, draft_id, element_id, parent_revision_id, label, definition,
              synonyms, semantic_owner, tech_owner, source_ref, deleted_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            new_revision, package_id, new_id, element_id, revision_id, label, definition,
            synonyms, semantic_owner, tech_owner, source_ref, deleted_at,
        ))
        if deleted_at is None:
            _copy_payload(conn, kind, new_revision, revision_id)
        conn.execute(
            "INSERT INTO draft_element (draft_id, element_id, revision_id) VALUES (%s, %s, %s)",
            (new_id, element_id, new_revision),
        )
    return new_id


def reconnect_import(
    conn: Connection[TupleRow], *, draft_id: UUID, imported_package_id: UUID, imported_draft_id: UUID,
) -> None:
    conn.execute("""
        INSERT INTO draft_import (draft_id, imported_package_id, imported_draft_id)
        VALUES (%s, %s, %s)
    """, (draft_id, imported_package_id, imported_draft_id))


def _copy_payload(conn: Connection[TupleRow], kind: str, revision: UUID, source: UUID) -> None:
    if kind == "object_type":
        conn.execute("""
            INSERT INTO object_type (
              revision_id, primary_key_prop_id, super_type_id, color_token, interfaces, access_mode, deferred_reason
            ) SELECT %s, primary_key_prop_id, super_type_id, color_token, interfaces, access_mode, deferred_reason
              FROM object_type WHERE revision_id = %s
        """, (revision, source))
        copy_binding_payload(conn, "object_type", revision, source)
    elif kind == "property":
        conn.execute("""
            INSERT INTO property (
              revision_id, data_type, required, enum_values, semantic_role, unit, sensitivity, deferred, deferred_reason
            ) SELECT %s, data_type, required, enum_values, semantic_role, unit, sensitivity, deferred, deferred_reason
              FROM property WHERE revision_id = %s
        """, (revision, source))
    elif kind == "link_type":
        conn.execute("""
            INSERT INTO link_type (
              revision_id, source_type_id, target_type_id, cardinality, directed, inverse_link_id,
              temporal_flag, deferred_reason
            ) SELECT %s, source_type_id, target_type_id, cardinality, directed, inverse_link_id,
                     temporal_flag, deferred_reason
              FROM link_type WHERE revision_id = %s
        """, (revision, source))
        copy_binding_payload(conn, "link_type", revision, source)
    elif kind == "interface":
        conn.execute("""
            INSERT INTO interface_def (revision_id, required_props, required_links, builtin)
            SELECT %s, required_props, required_links, builtin FROM interface_def WHERE revision_id = %s
        """, (revision, source))
    elif kind == "constraint":
        conn.execute("""
            INSERT INTO constraint_def (revision_id, target_kind, target_id, kind, payload)
            SELECT %s, target_kind, target_id, kind, payload FROM constraint_def WHERE revision_id = %s
        """, (revision, source))
    else:
        copy_binding_payload(conn, kind, revision, source)
