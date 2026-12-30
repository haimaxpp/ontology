"""Transaction boundary for previewing, confirming and undoing a single link edit."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal
from uuid import UUID, uuid4

from psycopg import Connection, Rollback
from psycopg.pq import TransactionStatus
from psycopg.rows import TupleRow

from app.model.draft_changes import ApplyResult, Dependencies, GovernancePrincipal, GovernanceProblem, PreviewResult
from app.model.link_changes import (
    LinkCardinalityEdit, LinkCardinalityPreview, preview_link_cardinality_change,
)
from app.persistence import candidate_review
from app.persistence import draft_change_records as records
from app.persistence import draft_model_changes as model_records
from app.persistence.draft_change_scope import (
    DraftScope, find_draft, link_dependencies, lock_draft_scope,
)
from app.persistence.draft_links import load_draft_link_head
from app.persistence.draft_model import find_working_draft

ConnectionFactory = Callable[[], Connection[TupleRow]]


@contextmanager
def _transaction(connect: ConnectionFactory) -> Iterator[Connection[TupleRow]]:
    with connect() as conn:
        if conn.info.transaction_status != TransactionStatus.IDLE:
            raise GovernanceProblem("dependency_unavailable", "草稿存储连接不可用")
        with conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
            conn.execute("SET LOCAL search_path = pg_catalog, public")
            yield conn


def _plan(
    conn: Connection[TupleRow], scope: DraftScope, edit: LinkCardinalityEdit,
    *, missing_code: str,
) -> LinkCardinalityPreview | None:
    head = load_draft_link_head(conn, scope.target.id, edit.element_id)
    if head is None:
        raise GovernanceProblem(missing_code, "选定草稿内没有可编辑的目标关系")
    return preview_link_cardinality_change(head, edit)


@dataclass(frozen=True, slots=True)
class DraftChanges:
    connect: ConnectionFactory
    principal: GovernancePrincipal

    def preview(self, package_key: str, draft_id: UUID, edit: LinkCardinalityEdit) -> PreviewResult:
        self.principal.require_package(package_key)
        with _transaction(self.connect) as conn:
            if find_draft(conn, draft_id).package_key != package_key:
                raise GovernanceProblem("not_found", "该包内没有指定草稿")
            scope = lock_draft_scope(conn, draft_id)
            delta = _plan(conn, scope, edit, missing_code="not_found")
            change_id = None
            if delta is not None:
                deps = link_dependencies(conn, scope, delta.element_id, delta.base_revision_id)
                change_id = records.stage_change(conn, delta, deps, self.principal.actor_id, str(uuid4()))
            return PreviewResult(change_id, draft_id, scope.target.etag, delta)

    def preview_model(self, package_key: str, draft_id: UUID, operation: dict, source: str = "manual") -> dict:
        return self.preview_model_batch(package_key, draft_id, [operation], source=source)

    def preview_model_batch(
        self, package_key: str, draft_id: UUID, operations: list[dict], source: str = "manual",
        *, selection: candidate_review.CandidateSelection | None = None, expected_etag: int | None = None,
    ) -> dict:
        self.principal.require_package(package_key)
        if (source == "ai") != (selection is not None):
            raise GovernanceProblem("validation_error", "候选预览需要有效批次")
        if not operations:
            raise GovernanceProblem("validation_error", "必须提供变更操作")
        with _transaction(self.connect) as conn:
            if find_draft(conn, draft_id).package_key != package_key:
                raise GovernanceProblem("not_found", "该包内没有指定草稿")
            scope = lock_draft_scope(conn, draft_id)
            if scope.target.status not in {"editing", "publishable"}:
                raise GovernanceProblem("draft_conflict", "草稿当前不可编辑")
            working = find_working_draft(conn, package_key)
            if working.id != draft_id:
                raise GovernanceProblem("draft_conflict", "只能编辑该包当前工作草稿")
            if (selection is not None or expected_etag is not None) and expected_etag != scope.target.etag:
                raise GovernanceProblem("draft_conflict", "预览请求已过期，请刷新草稿", etag=scope.target.etag)
            if selection is not None:
                candidate_review.check_selection(
                    conn, selection, draft_id=draft_id, package_key=package_key,
                    etag=scope.target.etag, actor_id=self.principal.actor_id,
                )
            planned_ops = _plan_batch(conn, scope, operations, source)
            change_id = model_records.stage_model_batch(
                conn, draft_id, scope.target.etag, planned_ops, self.principal.actor_id, str(uuid4()),
                source=source, candidate_ref=selection.reference() if selection else None,
                dependencies=_import_dependencies(scope) if source == "import" else None,
            )
            return {
                "changeSetId": change_id, "draftId": draft_id, "etag": scope.target.etag, "source": source,
                "diff": [{
                    "elementId": item.get("elementId"), "field": item["kind"],
                    "before": None, "after": item,
                } for item in planned_ops],
                "conflicts": [],
                "impact": {"requiresRevalidation": True, "tightensCardinality": False},
            }

    def apply(self, change_id: UUID, etag: int, action: Literal["confirm", "undo"]) -> ApplyResult | dict:
        self.principal.require_engineer()
        with _transaction(self.connect) as conn:
            draft = find_draft(conn, records.find_change_draft(conn, change_id))
            self.principal.require_package(draft.package_key)
            scope = lock_draft_scope(conn, draft.id)
            stored = records.load_change(conn, change_id)
            if action == "confirm" and stored.actor_id != self.principal.actor_id:
                raise GovernanceProblem("not_authorized", "只能确认自己的变更预览")
            if stored.kind in model_records.MODEL_KINDS:
                working = find_working_draft(conn, draft.package_key)
                if working.id != draft.id:
                    raise GovernanceProblem("draft_conflict", "只能编辑该包当前工作草稿")
                return _apply_model_change(conn, scope, change_id, stored, etag, action, self.principal.actor_id)
            edit = _edit_to_apply(conn, scope, change_id, stored, etag, action)
            delta = _plan(conn, scope, edit, missing_code="draft_conflict")
            if delta is None:
                raise GovernanceProblem("draft_conflict", "变更已无差异，请重新预览")
            deps = link_dependencies(conn, scope, delta.element_id, delta.base_revision_id)
            if deps != stored.dependencies:
                raise GovernanceProblem("draft_conflict", "草稿导入或关系端点已变化", etag=scope.target.etag)
            trace_id = str(uuid4())
            undo_of = change_id if action == "undo" else None
            result_id = (
                records.stage_change(conn, delta, deps, self.principal.actor_id, trace_id, undo_of)
                if undo_of is not None else change_id
            )
            revision = records.append_link_revision(conn, delta)
            applied = records.advance_head(conn, delta, revision)
            records.record_applied_change(conn, delta, result_id, revision, applied)
            records.record_change_audit(conn, delta, result_id, self.principal.actor_id, trace_id, undo_of)
            from app.release.invalidate import invalidate_for_draft
            invalidate_for_draft(conn, draft.id)
            return ApplyResult(result_id, draft.id, applied, delta.element_id, revision, delta.after, undo_of)


def _import_dependencies(scope: DraftScope) -> Dependencies:
    return {
        "imports": [[str(owner), str(imported)] for owner, imported in scope.imports],
        "importedDrafts": {str(draft.id): draft.etag for draft in scope.imported},
        "endpoints": {},
    }


def _plan_batch(
    conn: Connection[TupleRow], scope: DraftScope, operations: list[dict], source: str,
) -> list[dict]:
    if source not in {"import", "ai"}:
        return [model_records.plan_model_change(conn, scope, item) for item in operations]
    # Later definitions can reference earlier ones. Use the confirmation planner,
    # then roll back tentative writes before persisting the preview.
    resolve = _resolve_import_operation if source == "import" else _resolve_deferred_operation
    planned = []
    with conn.transaction() as savepoint:
        for item in operations:
            operation = model_records.plan_model_change(conn, scope, resolve(conn, scope, item))
            model_records.apply_planned_change(conn, scope, operation)
            planned.append(operation)
        raise Rollback(savepoint)
    return planned


def _apply_model_change(
    conn, scope: DraftScope, change_id: UUID, stored: records.StoredChange,
    etag: int, action: Literal["confirm", "undo"], actor_id: str,
) -> dict:
    if scope.target.etag != etag:
        raise GovernanceProblem("draft_conflict", "草稿已被更新，请刷新", etag=scope.target.etag)
    if stored.source not in {"manual", "import", "ai", "undo"} or stored.operation_count < 1:
        raise GovernanceProblem("draft_conflict", "该变更集不支持确认或撤销")
    trace_id = str(uuid4())
    selection = candidate_review.CandidateSelection.from_reference(stored.candidate_ref) if stored.source == "ai" else None
    if action == "undo":
        if selection and (stored.actor_id != actor_id or etag != stored.base_etag + 1):
            raise GovernanceProblem("draft_conflict", "只能撤销自己的最近一次候选变更")
        if stored.status != "confirmed" or records.has_undo(conn, change_id):
            raise GovernanceProblem("draft_conflict", "仅可撤销一次已确认的手工变更")
        if stored.kind == "inherit_query_route":
            _require_route_target(conn, scope, stored.operation["objectTypeId"])
        undo_operation = {"kind": stored.kind, "undoOf": str(change_id), **stored.operation}
        result_id = model_records.stage_model_change(
            conn, scope.target.id, etag, undo_operation, actor_id, trace_id, change_id,
        )
        revisions = model_records.undo_planned_change(conn, scope, change_id)
        applied = model_records.bump_draft(conn, scope.target.id, etag)
        if selection:
            candidate_review.finish_selection(conn, selection, applied, undo=True)
        model_records.record_model_apply(
            conn, scope.target.id, result_id, revisions, applied, actor_id, trace_id, change_id,
            before_items=[(None,) for _ in revisions],
        )
        from app.release.invalidate import invalidate_for_draft
        invalidate_for_draft(conn, scope.target.id)
        return {
            "changeSetId": result_id, "draftId": scope.target.id, "etag": applied,
            "revisions": revisions, "canvasDiff": {"removed": [item["elementId"] for item in revisions]},
            "undoOf": change_id,
        }
    if stored.status != "preview" or stored.base_etag != etag:
        raise GovernanceProblem("draft_conflict", "预览已过期或已处理", etag=scope.target.etag)
    if stored.source == "import" and stored.dependencies != _import_dependencies(scope):
        raise GovernanceProblem("draft_conflict", "依赖草稿已变化，请重新预览导入", etag=scope.target.etag)
    if selection:
        candidate_review.check_selection(
            conn, selection, draft_id=scope.target.id, package_key=scope.target.package_key,
            etag=etag, actor_id=actor_id,
        )
    operations = model_records.load_change_operations(conn, change_id)
    revisions = []
    before_items = []
    for operation in operations:
        resolved = _resolve_deferred_operation(conn, scope, operation)
        resolved.pop("deferPlan", None)
        planned = model_records.plan_model_change(conn, scope, resolved)
        if planned["kind"] == "create_query_route" and not planned["reuseElement"]:
            planned = {**planned, "elementId": operation["elementId"]}
        applied_revisions = model_records.apply_planned_change(conn, scope, planned)
        removed = {
            item["elementId"]: (UUID(str(item["baseRevisionId"])),)
            for item in planned.get("removed") or []
        }
        revisions.extend(applied_revisions)
        resurrected_route = planned["kind"] == "create_query_route" and planned.get("baseRevisionId")
        if str(planned["kind"]).startswith("create_") and not resurrected_route:
            before_items.extend([None] * len(applied_revisions))
        elif removed:
            before_items.extend([removed[item["elementId"]] for item in applied_revisions])
        else:
            before = (UUID(str(planned["baseRevisionId"])),)
            before_items.extend([before] * len(applied_revisions))
    applied = model_records.bump_draft(conn, scope.target.id, etag)
    if selection:
        candidate_review.finish_selection(conn, selection, applied)
    model_records.record_model_apply(
        conn, scope.target.id, change_id, revisions, applied, actor_id, trace_id, None,
        before_items=before_items,
    )
    from app.release.invalidate import invalidate_for_draft
    invalidate_for_draft(conn, scope.target.id)
    return {
        "changeSetId": change_id, "draftId": scope.target.id, "etag": applied,
        "revisions": revisions,
        "canvasDiff": {"updated": [item["elementId"] for item in revisions]},
    }


def _require_route_target(conn: Connection[TupleRow], scope: DraftScope, type_id: str) -> None:
    row = conn.execute("""
        SELECT 1 FROM draft_element h JOIN element_revision r ON r.id = h.revision_id
        WHERE h.draft_id = %s AND h.element_id = %s AND r.deleted_at IS NULL
    """, (scope.target.id, UUID(type_id))).fetchone()
    if row is None:
        raise GovernanceProblem("impact_blocked", "对象已不在当前草稿，不能恢复路由覆盖")


def _edit_to_apply(
    conn: Connection[TupleRow], scope: DraftScope, change_id: UUID,
    stored: records.StoredChange, etag: int, action: Literal["confirm", "undo"],
) -> LinkCardinalityEdit:
    draft = scope.target
    if draft.etag != etag:
        raise GovernanceProblem("draft_conflict", "草稿已被更新，请刷新", etag=draft.etag)
    if (stored.source != "manual" or stored.operation_count != 1 or
            stored.kind != "update_link_cardinality" or stored.dependencies is None):
        raise GovernanceProblem("draft_conflict", "该变更集不支持单条关系确认或撤销")
    if action == "undo":
        if stored.status != "confirmed" or records.has_undo(conn, change_id):
            raise GovernanceProblem("draft_conflict", "仅可撤销一次已确认的手工变更")
        item = records.load_applied_item(conn, change_id)
        return LinkCardinalityEdit(item.element_id, item.after_revision_id, item.before_cardinality)
    if stored.status != "preview" or stored.base_etag != etag:
        raise GovernanceProblem("draft_conflict", "预览已过期或已处理", etag=draft.etag)
    if stored.element_id is None or stored.base_revision_id is None or stored.cardinality is None:
        raise GovernanceProblem("draft_conflict", "变更预览不完整，请重新预览")
    return LinkCardinalityEdit(stored.element_id, stored.base_revision_id, stored.cardinality)


def _named_element(conn, draft_id, kind: str, local_name: str, owner_id=None):
    row = conn.execute("""
        SELECT e.id FROM draft_element h
        JOIN element e ON e.id = h.element_id
        JOIN element_revision r ON r.id = h.revision_id
        WHERE h.draft_id = %s AND e.kind = %s AND e.local_name = %s
          AND r.deleted_at IS NULL AND (%s::uuid IS NULL OR e.owner_type_id = %s)
    """, (draft_id, kind, local_name, owner_id, owner_id)).fetchone()
    return None if row is None else row[0]


def _import_ref(
    conn: Connection[TupleRow], scope: DraftScope, kind: str, reference: str,
) -> str:
    package, separator, name = reference.partition(":")
    if not separator:
        package, name = scope.target.package_key, package
    draft_id = next((draft.id for draft in (scope.target, *scope.imported) if draft.package_key == package), None)
    if draft_id and kind == "property":
        owner, separator, local_name = name.partition(".")
        owner_id = _named_element(conn, draft_id, "object_type", owner) if separator else None
        element_id = _named_element(conn, draft_id, kind, local_name, owner_id) if owner_id else None
    else:
        element_id = _named_element(conn, draft_id, kind, name) if draft_id else None
    if element_id is None:
        raise GovernanceProblem("impact_blocked", f"结构定义引用不在目标草稿或其导入中：{reference}")
    return str(element_id)


def _resolve_import_operation(conn: Connection[TupleRow], scope: DraftScope, operation: dict) -> dict:
    kind = operation["kind"]
    if kind == "create_object_type":
        return {**operation, "interfaces": [
            _import_ref(conn, scope, "interface", ref) for ref in operation["interfaces"]
        ]}
    if kind == "create_link_type":
        if operation.get("inverseRef"):
            raise GovernanceProblem("impact_blocked", "本期不能通过结构导入改写成对逆关系")
        return _resolve_link_refs(conn, scope, operation)
    if kind == "create_constraint":
        return {
            **{key: value for key, value in operation.items() if key != "targetRef"},
            "targetId": _import_ref(conn, scope, operation["targetKind"], operation["targetRef"]),
        }
    if kind in {"create_function", "create_action"}:
        return _resolve_capability_import(conn, scope, operation)
    if kind == "create_interface" and operation.get("builtin"):
        raise GovernanceProblem("impact_blocked", "内置接口不能通过结构导入重建")
    return _resolve_deferred_operation(conn, scope, operation)


def _resolve_capability_import(conn: Connection[TupleRow], scope: DraftScope, operation: dict) -> dict:
    return {
        **{key: value for key, value in operation.items() if key not in {"bindTypeRefs", "ruleRefs"}},
        "bindTypeIds": [_import_ref(conn, scope, "object_type", ref) for ref in operation["bindTypeRefs"]],
        **({"ruleIds": [_import_ref(conn, scope, "business_rule", ref) for ref in operation["ruleRefs"]]}
           if "ruleRefs" in operation else {}),
    }


def _resolve_link_refs(conn: Connection[TupleRow], scope: DraftScope, operation: dict) -> dict:
    return {
        **{key: value for key, value in operation.items() if key not in {"sourceRef", "targetRef"}},
        "sourceTypeId": _import_ref(conn, scope, "object_type", operation["sourceRef"]),
        "targetTypeId": _import_ref(conn, scope, "object_type", operation["targetRef"]),
    }


def _resolve_deferred_operation(conn: Connection[TupleRow], scope: DraftScope, operation: dict) -> dict:
    if operation["kind"] == "create_link_type" and "sourceRef" in operation and "targetRef" in operation:
        return _resolve_link_refs(conn, scope, operation)
    resolved = dict(operation)
    owner_name = resolved.get("ownerLocalName")
    if owner_name and not resolved.get("ownerTypeId"):
        owner_id = _named_element(conn, scope.target.id, "object_type", str(owner_name))
        if owner_id is None:
            raise GovernanceProblem("impact_blocked", "候选依赖的对象尚未写入草稿")
        resolved["ownerTypeId"] = str(owner_id)
    if resolved.get("kind") in {"create_data_binding", "put_data_binding"}:
        if resolved.get("targetKind") == "property" and not resolved.get("targetId"):
            owner_id = resolved.get("ownerTypeId")
            property_name = resolved.get("propertyLocalName") or resolved.get("localName")
            if not owner_id or not property_name:
                raise GovernanceProblem("validation_error", "属性绑定缺少稳定目标")
            target_id = _named_element(
                conn, scope.target.id, "property", str(property_name), UUID(str(owner_id)),
            )
            if target_id is None:
                raise GovernanceProblem("impact_blocked", "候选依赖的属性尚未写入草稿")
            resolved["targetId"] = str(target_id)
        if not resolved.get("path") and resolved.get("columnName"):
            resolved["path"] = resolved["columnName"]
    return resolved
