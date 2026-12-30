"""Preview, confirm and undo restoring Core + ITSM drafts from a published set."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg.types.json import Jsonb

from app.model.draft_changes import GovernancePrincipal, GovernanceProblem
from app.persistence.draft_model import WorkingDraft, find_working_draft
from app.persistence.draft_references import referenced_removals
from app.release.fork import _copy_payload
from app.release.history import snapshot_for_release_set
from app.release.invalidate import invalidate_for_draft
from app.release.semantic_diff import compare_definitions
from app.release.service import _audit, _require_members
from app.release.snapshot import load_member_snapshot


def _heads(conn: Connection[TupleRow], draft_id: UUID) -> dict[str, str]:
    rows = conn.execute(
        "SELECT element_id, revision_id FROM draft_element WHERE draft_id = %s",
        (draft_id,),
    ).fetchall()
    return {str(element_id): str(revision_id) for element_id, revision_id in rows}


def _restorable_draft(conn: Connection[TupleRow], member: dict[str, Any]) -> WorkingDraft:
    draft = find_working_draft(conn, member["packageKey"])
    if draft.id != member["draftId"] or draft.etag != member["etag"] or draft.status not in {"editing", "publishable"}:
        raise GovernanceProblem("draft_conflict", "草稿已变化或正在发布，请刷新后重试", etag=draft.etag)
    return draft


def _removed(diff: list[dict[str, Any]]) -> set[str]:
    return {item["elementId"] for item in diff if item["change"] == "remove"}


def _isolated_conflicts(
    conn: Connection[TupleRow], drafts: list[UUID], removed: set[str],
) -> list[dict[str, str]]:
    referenced = referenced_removals(conn, drafts, [UUID(item) for item in removed])
    return [{
        "code": "isolated_reference", "elementId": str(element_id),
        "message": "隔离域草稿仍引用此定义，不能恢复到缺少该定义的版本",
    } for element_id in sorted(referenced)]


def _lock_members(conn: Connection[TupleRow], draft_ids: list[UUID]) -> None:
    # Model changes lock imported drafts in this same order before changing a relationship.
    conn.execute("""
        SELECT d.id FROM draft d JOIN package p ON p.id = d.package_id
        WHERE d.id = ANY(%s)
        ORDER BY p.package_key COLLATE "C", d.id FOR UPDATE OF d FOR SHARE OF p
    """, (draft_ids,)).fetchall()


def preview_restore(
    conn: Connection[TupleRow], principal: GovernancePrincipal, release_set_id: UUID, members: list[dict[str, Any]],
) -> dict[str, Any]:
    if conn.execute("SELECT to_regclass('public.restore_preview')").fetchone()[0] is None:
        raise GovernanceProblem("dependency_unavailable", "恢复预览尚未迁移")
    expected = _require_members(members)
    draft_ids = [item["draftId"] for item in expected]
    _lock_members(conn, draft_ids)
    diffs = []
    before = {}
    stored_members = []
    for item in expected:
        if item["packageKey"] not in principal.writable_packages:
            raise GovernanceProblem("not_authorized", "当前主体不能恢复该包")
        draft = _restorable_draft(conn, item)
        published = snapshot_for_release_set(conn, release_set_id, item["packageKey"])
        current = load_member_snapshot(conn, draft.id)
        package_diff = compare_definitions(conn, current, published)
        diffs.extend({"packageKey": item["packageKey"], **entry} for entry in package_diff)
        before[item["packageKey"]] = {
            "draftId": str(draft.id),
            "etag": draft.etag,
            "heads": _heads(conn, draft.id),
        }
        stored_members.append({
            "packageKey": item["packageKey"], "draftId": str(draft.id), "etag": draft.etag,
        })
    conflicts = _isolated_conflicts(conn, draft_ids, _removed(diffs))
    if not diffs or conflicts:
        return {
            "changeSetId": None,
            "sourceReleaseSetId": str(release_set_id),
            "members": stored_members,
            "diff": diffs,
            "conflicts": conflicts,
            "impact": {"blocked": bool(conflicts)},
        }
    preview_id = uuid4()
    conn.execute("""
        INSERT INTO restore_preview (id, release_set_id, actor_id, members, before_heads, diff, status)
        VALUES (%s, %s, %s, %s, %s, %s, 'preview')
    """, (preview_id, release_set_id, principal.actor_id, Jsonb(stored_members), Jsonb(before), Jsonb(diffs)))
    return {
        "changeSetId": str(preview_id),
        "sourceReleaseSetId": str(release_set_id),
        "members": stored_members,
        "diff": diffs,
        "conflicts": [],
        "impact": {"blocked": False},
    }


def _copy_revision(
    conn: Connection[TupleRow], *, package_id: UUID, draft_id: UUID, element_id: UUID,
    source_revision: UUID, deleted: bool = False,
) -> UUID:
    source = conn.execute("""
        SELECT label, definition, synonyms, semantic_owner, tech_owner, source_ref, deleted_at
        FROM element_revision WHERE id = %s
    """, (source_revision,)).fetchone()
    kind = conn.execute("SELECT kind FROM element WHERE id = %s", (element_id,)).fetchone()[0]
    new_revision = uuid4()
    conn.execute("""
        INSERT INTO element_revision (
          id, package_id, draft_id, element_id, parent_revision_id, label, definition,
          synonyms, semantic_owner, tech_owner, source_ref, deleted_at
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, CASE WHEN %s THEN now() ELSE %s END)
    """, (
        new_revision, package_id, draft_id, element_id, source_revision, source[0], source[1],
        source[2], source[3], source[4], source[5], deleted, source[6],
    ))
    if not deleted and source[6] is None:
        _copy_payload(conn, kind, new_revision, source_revision)
    conn.execute("""
        INSERT INTO draft_element (draft_id, element_id, revision_id) VALUES (%s, %s, %s)
        ON CONFLICT (draft_id, element_id) DO UPDATE SET revision_id = EXCLUDED.revision_id
    """, (draft_id, element_id, new_revision))
    return new_revision


def _restore_heads(
    conn: Connection[TupleRow], draft: WorkingDraft, published: dict[str, Any], diff: list[dict[str, Any]],
) -> None:
    target = {entry["elementId"]: entry["revisionId"] for entry in published["revisions"]}
    heads = _heads(conn, draft.id)
    for entry in diff:
        element_id = entry["elementId"]
        is_removed = entry["change"] == "remove"
        _copy_revision(
            conn, package_id=draft.package_id, draft_id=draft.id, element_id=UUID(element_id),
            source_revision=UUID(heads[element_id] if is_removed else target[element_id]), deleted=is_removed,
        )


def _advance_draft(conn: Connection[TupleRow], draft: WorkingDraft) -> dict[str, Any]:
    bumped = conn.execute("""
        UPDATE draft SET etag = etag + 1, status = 'editing'
        WHERE id = %s AND etag = %s AND status IN ('editing', 'publishable') RETURNING etag
    """, (draft.id, draft.etag)).fetchone()
    if bumped is None:
        raise GovernanceProblem("draft_conflict", "草稿已变化或正在发布，请刷新后重试")
    invalidate_for_draft(conn, draft.id)
    return {"packageKey": draft.package_key, "draftId": str(draft.id), "etag": bumped[0]}


def confirm_restore(
    conn: Connection[TupleRow], principal: GovernancePrincipal, release_set_id: UUID,
    change_set_id: UUID, members: list[dict[str, Any]],
) -> dict[str, Any]:
    row = conn.execute("""
        SELECT actor_id, members, status, release_set_id FROM restore_preview WHERE id = %s FOR UPDATE
    """, (change_set_id,)).fetchone()
    if row is None or row[3] != release_set_id:
        raise GovernanceProblem("not_found", "恢复预览不存在")
    if row[0] != principal.actor_id:
        raise GovernanceProblem("not_authorized", "不能确认其他主体的恢复预览")
    if row[2] != "preview":
        raise GovernanceProblem("draft_conflict", "恢复预览已处理")
    expected = _require_members(members)
    stored = {item["packageKey"]: item for item in row[1]}
    for item in expected:
        principal.require_package(item["packageKey"])
        previous = stored[item["packageKey"]]
        if str(item["draftId"]) != previous["draftId"] or item["etag"] != previous["etag"]:
            raise GovernanceProblem("draft_conflict", "恢复确认不匹配原草稿预览")
    draft_ids = [item["draftId"] for item in expected]
    _lock_members(conn, draft_ids)
    plan = []
    for item in expected:
        draft = _restorable_draft(conn, item)
        published = snapshot_for_release_set(conn, release_set_id, item["packageKey"])
        diff = compare_definitions(conn, load_member_snapshot(conn, draft.id), published)
        plan.append((draft, published, diff))
    removed = set().union(*(_removed(diff) for _, _, diff in plan))
    if _isolated_conflicts(conn, draft_ids, removed):
        raise GovernanceProblem("impact_blocked", "隔离域关系仍引用此定义，不能恢复")
    if not any(diff for _, _, diff in plan):
        raise GovernanceProblem("draft_conflict", "已无需要恢复的定义差异，请重新预览")
    applied = []
    for draft, published, diff in plan:
        _restore_heads(conn, draft, published, diff)
        applied.append(_advance_draft(conn, draft))
    conn.execute("UPDATE restore_preview SET status = 'confirmed' WHERE id = %s", (change_set_id,))
    _audit(conn, principal.actor_id, "release.restore", "ok", {
        "releaseSetId": str(release_set_id), "changeSetId": str(change_set_id),
    })
    return {"changeSetId": str(change_set_id), "members": applied, "releaseSetId": str(release_set_id)}


def undo_restore(
    conn: Connection[TupleRow], principal: GovernancePrincipal, release_set_id: UUID,
    change_set_id: UUID, members: list[dict[str, Any]],
) -> dict[str, Any]:
    row = conn.execute("""
        SELECT actor_id, before_heads, status, release_set_id FROM restore_preview WHERE id = %s FOR UPDATE
    """, (change_set_id,)).fetchone()
    if row is None or row[3] != release_set_id:
        raise GovernanceProblem("not_found", "恢复预览不存在")
    if row[0] != principal.actor_id:
        raise GovernanceProblem("not_authorized", "不能撤销其他主体的恢复")
    if row[2] != "confirmed":
        raise GovernanceProblem("draft_conflict", "只能撤销已确认的恢复")
    expected = _require_members(members)
    for item in expected:
        principal.require_package(item["packageKey"])
        prior = row[1][item["packageKey"]]
        if str(item["draftId"]) != prior["draftId"] or item["etag"] != prior["etag"] + 1:
            raise GovernanceProblem("draft_conflict", "草稿在恢复后已变化，只能撤销最近一次恢复")
    draft_ids = [item["draftId"] for item in expected]
    _lock_members(conn, draft_ids)
    drafts = [_restorable_draft(conn, item) for item in expected]
    current_live = set().union(*(
        {entry["elementId"] for entry in load_member_snapshot(conn, draft.id)["revisions"]} for draft in drafts
    ))
    previous_revisions = [UUID(revision) for item in row[1].values() for revision in item["heads"].values()]
    previous_live = {
        str(element_id) for (element_id,) in conn.execute("""
            SELECT element_id FROM element_revision WHERE id = ANY(%s) AND deleted_at IS NULL
        """, (previous_revisions,)).fetchall()
    }
    if _isolated_conflicts(conn, draft_ids, current_live - previous_live):
        raise GovernanceProblem("impact_blocked", "隔离域关系仍引用恢复后的定义，不能撤销")
    applied = []
    for draft in drafts:
        before = row[1][draft.package_key]["heads"]
        current = _heads(conn, draft.id)
        for element_id, revision_id in before.items():
            if current.get(element_id) == revision_id:
                continue
            conn.execute("""
                INSERT INTO draft_element (draft_id, element_id, revision_id) VALUES (%s, %s, %s)
                ON CONFLICT (draft_id, element_id) DO UPDATE SET revision_id = EXCLUDED.revision_id
            """, (draft.id, UUID(element_id), UUID(revision_id)))
        for element_id in current.keys() - before.keys():
            _copy_revision(
                conn, package_id=draft.package_id, draft_id=draft.id, element_id=UUID(element_id),
                source_revision=UUID(current[element_id]), deleted=True,
            )
        applied.append(_advance_draft(conn, draft))
    conn.execute("UPDATE restore_preview SET status = 'undone' WHERE id = %s", (change_set_id,))
    _audit(conn, principal.actor_id, "release.restore_undo", "ok", {
        "releaseSetId": str(release_set_id), "changeSetId": str(change_set_id),
    })
    return {"changeSetId": str(change_set_id), "members": applied, "releaseSetId": str(release_set_id)}
