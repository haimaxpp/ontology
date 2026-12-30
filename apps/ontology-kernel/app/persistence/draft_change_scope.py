"""Resolve exactly the draft/import graph and model heads used by a link edit."""

from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow

from app.model.draft_changes import Dependencies, GovernanceProblem


@dataclass(frozen=True, slots=True)
class DraftState:
    id: UUID
    package_key: str
    etag: int
    status: str
    active: bool


@dataclass(frozen=True, slots=True)
class DraftScope:
    target: DraftState
    imports: tuple[tuple[UUID, UUID], ...]
    imported: tuple[DraftState, ...]

    @property
    def ids(self) -> list[UUID]:
        return [self.target.id, *(draft.id for draft in self.imported)]


def find_draft(conn: Connection[TupleRow], draft_id: UUID) -> DraftState:
    row = conn.execute("""
        SELECT d.id, p.package_key, d.etag, d.status, p.deleted_at IS NULL
        FROM draft d JOIN package p ON p.id = d.package_id WHERE d.id = %s
    """, (draft_id,)).fetchone()
    if row is None or not row[4]:
        raise GovernanceProblem("not_found", "草稿不存在")
    return DraftState(*row)


def lock_draft_scope(conn: Connection[TupleRow], draft_id: UUID) -> DraftScope:
    # Caller runs in a serializable transaction. All future model, validation
    # and publish writers must lock relevant drafts in this same stable order.
    rows = conn.execute("""
        WITH RECURSIVE visible(id) AS (
          SELECT %s::uuid
          UNION
          SELECT i.imported_draft_id FROM draft_import i JOIN visible v ON v.id = i.draft_id
        )
        SELECT d.id, p.package_key, d.etag, d.status, p.deleted_at IS NULL
        FROM visible v JOIN draft d ON d.id = v.id JOIN package p ON p.id = d.package_id
        ORDER BY p.package_key COLLATE "C", d.id FOR UPDATE OF d FOR SHARE OF p
    """, (draft_id,)).fetchall()
    states = tuple(DraftState(*row) for row in rows)
    target = next((draft for draft in states if draft.id == draft_id), None)
    if target is None or not target.active:
        raise GovernanceProblem("not_found", "草稿不存在")
    if not all(draft.active for draft in states) or len({d.package_key for d in states}) != len(states):
        raise GovernanceProblem("impact_blocked", "草稿依赖包含已归档包或同包多版本")

    edges = conn.execute("""
        SELECT draft_id, imported_draft_id FROM draft_import WHERE draft_id = ANY(%s)
        ORDER BY draft_id, imported_draft_id
    """, ([draft.id for draft in states],)).fetchall()
    graph: TopologicalSorter[UUID] = TopologicalSorter()
    for owner, imported in edges:
        graph.add(owner, imported)
    try:
        graph.prepare()
    except CycleError as error:
        raise GovernanceProblem("impact_blocked", "草稿依赖存在循环") from error
    return DraftScope(target, tuple(edges), tuple(d for d in states if d.id != draft_id))


def link_dependencies(
    conn: Connection[TupleRow], scope: DraftScope, element_id: UUID, revision_id: UUID,
) -> Dependencies:
    link = conn.execute("""
        SELECT source_type_id, target_type_id, inverse_link_id FROM link_type WHERE revision_id = %s
    """, (revision_id,)).fetchone()
    if link is None:
        raise GovernanceProblem("draft_conflict", "关系修订不存在")
    source, target, inverse = link
    if inverse is not None or _has_inverse_reference(conn, scope, element_id):
        raise GovernanceProblem("impact_blocked", "逆关系需要成对校验，不能单独修改基数")
    endpoints = conn.execute("""
        SELECT e.id, r.id FROM draft_element h
        JOIN draft d ON d.id = h.draft_id
        JOIN element e ON e.id = h.element_id AND e.package_id = d.package_id
        JOIN element_revision r ON r.id = h.revision_id
        JOIN object_type o ON o.revision_id = r.id
        WHERE h.draft_id = ANY(%s) AND e.id = ANY(%s)
          AND e.kind = 'object_type' AND r.deleted_at IS NULL
    """, (scope.ids, [source, target])).fetchall()
    if {element for element, _ in endpoints} != {source, target}:
        raise GovernanceProblem("impact_blocked", "关系端点在该草稿及其导入中不可用")
    return {
        "imports": [[str(a), str(b)] for a, b in scope.imports],
        "importedDrafts": {str(d.id): d.etag for d in scope.imported},
        "endpoints": {str(element): str(revision) for element, revision in endpoints},
    }


def _has_inverse_reference(conn: Connection[TupleRow], scope: DraftScope, element_id: UUID) -> bool:
    row = conn.execute("""
        WITH RECURSIVE importers(id) AS (
          SELECT %s::uuid
          UNION
          SELECT i.draft_id FROM draft_import i JOIN importers u ON u.id = i.imported_draft_id
          JOIN draft d ON d.id = i.draft_id AND d.status <> 'released'
          JOIN package p ON p.id = d.package_id AND p.deleted_at IS NULL
        )
        SELECT EXISTS (
          SELECT 1 FROM draft_element h JOIN draft d ON d.id = h.draft_id
          JOIN element e ON e.id = h.element_id AND e.package_id = d.package_id
          JOIN element_revision r ON r.id = h.revision_id
          JOIN link_type l ON l.revision_id = h.revision_id
          WHERE l.inverse_link_id = %s AND e.kind = 'link_type' AND r.deleted_at IS NULL
            AND (d.id = ANY(%s) OR d.id IN (SELECT id FROM importers))
        )
    """, (scope.target.id, element_id, scope.ids)).fetchone()
    return bool(row and row[0])
