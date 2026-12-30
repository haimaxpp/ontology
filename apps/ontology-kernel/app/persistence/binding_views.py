"""Read authoring binding DTOs by exact definition revision, not current heads."""

from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow


def object_resolver(
    conn: Connection[TupleRow], element_id: UUID, revision_id: UUID,
) -> dict[str, Any] | None:
    if conn.execute("SELECT to_regclass('public.object_resolver')").fetchone()[0] is None:
        return None
    row = conn.execute("""
        SELECT exact_function_id, list_function_id, key_map, filter_map, page_map, result_map
        FROM object_resolver WHERE revision_id = %s
    """, (revision_id,)).fetchone()
    if row is None:
        return None
    exact, listed, key_map, filter_map, page_map, result_map = row
    return {
        "objectTypeId": str(element_id),
        "exactFunctionId": str(exact) if exact else None, "listFunctionId": str(listed) if listed else None,
        "keyMap": key_map, "filterMap": filter_map, "pageMap": page_map, "resultMap": result_map,
    }


def relationship_binding(
    conn: Connection[TupleRow], element_id: UUID, revision_id: UUID,
) -> dict[str, Any] | None:
    if conn.execute("SELECT to_regclass('public.relation_binding')").fetchone()[0] is None:
        return None
    row = conn.execute("""
        SELECT direction, resolver_kind, source_key_id, target_key_id, function_id, param_map,
               result_key, projection_spec_id, projection_source_key, projection_target_key, max_age_seconds
        FROM relation_binding WHERE revision_id = %s
    """, (revision_id,)).fetchone()
    if row is None:
        return None
    direction, kind, source, target, function, params, result, projection, from_key, to_key, max_age = row
    resolver: dict[str, Any] = {"kind": kind}
    if kind == "function":
        resolver.update(functionId=str(function), paramMap=params, resultKey=result)
    elif kind == "projection":
        resolver.update(projectionSpecId=str(projection), projectionSourceKey=from_key,
                        projectionTargetKey=to_key, maxAgeSeconds=max_age)
    return {
        "linkTypeId": str(element_id), "direction": direction,
        "sourceKeyId": str(source), "targetKeyId": str(target), "resolver": resolver,
    }
