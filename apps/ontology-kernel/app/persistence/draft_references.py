"""Find stable model references that would survive a draft head change."""

from collections.abc import Mapping, Sequence
from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow


def referenced_removals(
    conn: Connection[TupleRow], draft_ids: Sequence[UUID], removals: Sequence[UUID],
    *, undo_heads: Mapping[UUID, UUID | None] | None = None,
) -> set[UUID]:
    """Check live importers; use the proposed heads for a single-draft undo.

    Called with the affected draft locks held inside a serializable transaction.
    When restoring published members, their replacement heads are already
    validated together, so only the other live importing drafts are scanned.
    """
    if not removals:
        return set()
    replacements = undo_heads or {}
    rows = conn.execute("""
        WITH RECURSIVE importers(id) AS (
          SELECT unnest(%s::uuid[])
          UNION
          SELECT i.draft_id FROM draft_import i JOIN importers v ON v.id = i.imported_draft_id
          JOIN draft d ON d.id = i.draft_id AND d.status <> 'released'
          JOIN package p ON p.id = d.package_id AND p.deleted_at IS NULL
        ), replacement(element_id, revision_id) AS (
          SELECT * FROM unnest(%s::uuid[], %s::uuid[])
        ), future_heads AS (
          SELECT h.element_id, CASE WHEN u.element_id IS NULL THEN h.revision_id ELSE u.revision_id END AS revision_id
          FROM importers v JOIN draft_element h ON h.draft_id = v.id
          LEFT JOIN replacement u ON h.draft_id = ANY(%s) AND u.element_id = h.element_id
          WHERE NOT (v.id = ANY(%s))
        )
        SELECT DISTINCT removed.id FROM future_heads h
        JOIN element_revision r ON r.id = h.revision_id AND r.deleted_at IS NULL
        JOIN element e ON e.id = h.element_id
        LEFT JOIN object_type o ON o.revision_id = r.id
        LEFT JOIN link_type l ON l.revision_id = r.id
        LEFT JOIN constraint_def c ON c.revision_id = r.id
        LEFT JOIN function_def f ON f.revision_id = r.id
        LEFT JOIN action_def a ON a.revision_id = r.id
        LEFT JOIN projection_spec p ON p.revision_id = r.id
        LEFT JOIN scenario s ON s.revision_id = r.id
        LEFT JOIN object_resolver resolver ON resolver.revision_id = r.id
        LEFT JOIN relation_binding relation ON relation.revision_id = r.id
        LEFT JOIN data_binding binding ON binding.revision_id = r.id
        LEFT JOIN query_route_def route ON route.revision_id = r.id
        JOIN unnest(%s::uuid[]) AS removed(id) ON removed.id = ANY(
          ARRAY[e.owner_type_id, o.primary_key_prop_id, o.super_type_id, l.source_type_id, l.target_type_id,
                l.inverse_link_id, c.target_id, p.object_type_id, resolver.exact_function_id, resolver.list_function_id,
                relation.source_key_id, relation.target_key_id, relation.function_id, relation.projection_spec_id,
                binding.target_id, binding.projection_spec_id, route.object_type_id]
          || o.interfaces || f.bind_type_ids || f.rule_ids || a.bind_type_ids || a.rule_ids
          || s.include_type_ids || s.include_property_ids || s.include_link_ids || s.include_function_ids
          || s.include_action_ids || s.include_rule_ids || s.include_knowledge_ref_ids
        ) OR jsonb_path_exists(
          s.relation_paths, 'strict $[*][*].linkTypeId ? (@ == $id)', jsonb_build_object('id', removed.id::text), true
        )
    """, (
        list(draft_ids), list(replacements), list(replacements.values()), list(draft_ids),
        list(draft_ids) if undo_heads is None else [], list(removals),
    )).fetchall()
    return {element_id for (element_id,) in rows}
