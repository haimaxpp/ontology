"""Read published member snapshots without borrowing the current draft."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow

from app.model.draft_changes import GovernanceProblem
from app.persistence import binding_views


def published_snapshot(
    conn: Connection[TupleRow], package_key: str, release_set_id: UUID | None = None,
) -> dict[str, Any]:
    if conn.execute("SELECT to_regclass('public.release')").fetchone()[0] is None:
        raise GovernanceProblem("not_found", "发布快照尚未提供")
    if release_set_id is not None:
        return snapshot_for_release_set(conn, release_set_id, package_key)
    pointer = None
    if conn.execute("SELECT to_regclass('public.runtime_pointer')").fetchone()[0]:
        pointer = conn.execute(
            "SELECT release_set_id FROM runtime_pointer WHERE label = 'current'",
        ).fetchone()
    row = None
    if pointer:
        row = conn.execute("""
            SELECT vm.snapshot_json, r.id, s.id
            FROM release_set_member m
            JOIN release r ON r.id = m.release_id
            JOIN package p ON p.id = m.package_id
            JOIN release_set s ON s.id = m.release_set_id
            JOIN validation_member vm ON vm.validation_id = s.validation_id AND vm.package_id = p.id
            WHERE m.release_set_id = %s AND p.package_key = %s
        """, (pointer[0], package_key)).fetchone()
    if row is None:
        row = conn.execute("""
            SELECT vm.snapshot_json, r.id, s.id
            FROM release r
            JOIN package p ON p.id = r.package_id
            JOIN release_set_member m ON m.release_id = r.id
            JOIN release_set s ON s.id = m.release_set_id
            JOIN validation_member vm ON vm.validation_id = s.validation_id AND vm.package_id = p.id
            WHERE p.package_key = %s
            ORDER BY r.created_at DESC, r.id DESC
            LIMIT 1
        """, (package_key,)).fetchone()
    if row is None:
        raise GovernanceProblem("not_found", "发布快照尚未提供")
    return _with_release_identity(row)


def _with_release_identity(row: tuple) -> dict[str, Any]:
    return {**row[0], "releaseId": str(row[1]), "releaseSetId": str(row[2]), "mode": "release"}


def snapshot_for_release_set(conn: Connection[TupleRow], release_set_id: UUID, package_key: str) -> dict[str, Any]:
    row = conn.execute("""
        SELECT vm.snapshot_json, m.release_id, s.id
        FROM release_set s
        JOIN release_set_member m ON m.release_set_id = s.id
        JOIN package p ON p.id = m.package_id
        JOIN validation_member vm ON vm.validation_id = s.validation_id AND vm.package_id = p.id
        WHERE s.id = %s AND p.package_key = %s
    """, (release_set_id, package_key)).fetchone()
    if row is None:
        raise GovernanceProblem("not_found", "发布集合中没有该成员快照")
    return _with_release_identity(row)


def working_copy_from_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    return {
        "packageKey": snapshot.get("packageKey"),
        "mode": "release",
        "draftId": snapshot.get("draftId"),
        "etag": snapshot.get("etag"),
        "status": "released",
        "imports": snapshot.get("imports") or [],
        "objectTypes": snapshot.get("objectTypes") or [],
        "properties": snapshot.get("properties") or [],
        "linkTypes": snapshot.get("linkTypes") or [],
        "interfaces": snapshot.get("interfaces") or [],
        "constraints": snapshot.get("constraints") or snapshot.get("businessRules") or [],
        "layout": snapshot.get("layout") or {},
        "releaseId": snapshot.get("releaseId"),
        "releaseSetId": snapshot.get("releaseSetId"),
    }


def frozen_interfaces(conn: Connection[TupleRow], snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    if "interfaces" in snapshot:
        return snapshot["interfaces"]
    # Old snapshots have the exact interface revision IDs, but not their payloads.
    frozen = {UUID(item["revisionId"]): item for item in snapshot["revisions"] if item["kind"] == "interface"}
    if not frozen:
        return []
    return [{
        **{key: value for key, value in frozen[revision].items() if key != "kind"},
        "packageKey": snapshot["packageKey"], "label": label,
        "requiredProps": props, "requiredLinks": links, "builtin": builtin,
    } for revision, label, props, links, builtin in conn.execute("""
        SELECT r.id, r.label, i.required_props, i.required_links, i.builtin
        FROM interface_def i JOIN element_revision r ON r.id = i.revision_id
        WHERE r.id = ANY(%s) ORDER BY r.id
    """, (list(frozen),))]


def _revision_id(snapshot: dict[str, Any], element_id: UUID) -> UUID | None:
    revision = next((item["revisionId"] for item in snapshot["revisions"] if item["elementId"] == str(element_id)), None)
    return UUID(revision) if revision else None


def resolver_from_snapshot(
    conn: Connection[TupleRow], snapshot: dict[str, Any], element_id: UUID,
) -> dict[str, Any]:
    revision = _revision_id(snapshot, element_id)
    resolver = binding_views.object_resolver(conn, element_id, revision) if revision else None
    return {
        "objectTypeId": str(element_id),
        "revisionId": str(revision) if revision else None,
        "draftId": snapshot.get("draftId"),
        "mode": "release",
        "resolver": resolver,
        "readiness": "bound" if resolver else "defined",
        "environment": None,
        "releaseId": snapshot.get("releaseId"),
        "releaseSetId": snapshot.get("releaseSetId"),
    }


def binding_from_snapshot(
    conn: Connection[TupleRow], snapshot: dict[str, Any], element_id: UUID,
) -> dict[str, Any]:
    revision = _revision_id(snapshot, element_id)
    binding = binding_views.relationship_binding(conn, element_id, revision) if revision else None
    return {
        "linkTypeId": str(element_id),
        "mode": "release",
        "binding": binding,
        "readiness": "bound" if binding else "defined",
        "releaseId": snapshot.get("releaseId"),
        "releaseSetId": snapshot.get("releaseSetId"),
    }
