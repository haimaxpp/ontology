"""Apply confirmed model edits as new revisions on the selected draft."""

from __future__ import annotations

import re
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg.types.json import Jsonb

from app.model.draft_changes import Dependencies, GovernanceProblem
from app.persistence import binding_changes
from app.persistence.draft_change_scope import DraftScope
from app.persistence.draft_references import referenced_removals
from app.persistence.draft_model import (
    LOCAL_NAME, RESERVED_DOMAIN_TYPES, find_working_draft, name_taken, resolve_interfaces,
)

_NAME = re.compile(LOCAL_NAME)
CREATE_KINDS = {
    "create_object_type", "create_property", "create_link_type",
    "create_interface", "create_constraint",
}
DELETE_KINDS = {
    "delete_object_type", "delete_property", "delete_link_type",
    "delete_function", "delete_action", "delete_business_rule", "delete_data_binding",
}
MODEL_KINDS = (
    CREATE_KINDS | {"update_object_type", "update_property"} | DELETE_KINDS | binding_changes.BINDING_KINDS
)


def require_local_name(value: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise GovernanceProblem("validation_error", "localName 格式不正确")
    return value


def live_object(conn: Connection[TupleRow], scope: DraftScope, element_id: UUID) -> tuple:
    row = conn.execute("""
        SELECT e.id, e.package_id, p.package_key, r.id, h.draft_id
        FROM draft_element h
        JOIN draft d ON d.id = h.draft_id
        JOIN package p ON p.id = d.package_id
        JOIN element e ON e.id = h.element_id AND e.package_id = d.package_id
        JOIN element_revision r ON r.id = h.revision_id
        WHERE h.draft_id = ANY(%s) AND e.id = %s AND e.kind = 'object_type' AND r.deleted_at IS NULL
    """, (scope.ids, element_id)).fetchone()
    if row is None:
        raise GovernanceProblem("impact_blocked", "关系或属性引用的对象不在 imports 闭包内")
    return row


def live_head(conn: Connection[TupleRow], draft_id: UUID, element_id: UUID) -> tuple:
    row = conn.execute("""
        SELECT e.id, e.kind, e.local_name, e.owner_type_id, r.id, r.label, r.definition
        FROM draft_element h
        JOIN element e ON e.id = h.element_id
        JOIN element_revision r ON r.id = h.revision_id
        WHERE h.draft_id = %s AND h.element_id = %s AND r.deleted_at IS NULL
    """, (draft_id, element_id)).fetchone()
    if row is None:
        raise GovernanceProblem("not_found", "选定草稿内没有可编辑的目标元素")
    return row


def plan_model_change(conn: Connection[TupleRow], scope: DraftScope, operation: dict) -> dict:
    kind = operation.get("kind")
    if kind not in MODEL_KINDS:
        raise GovernanceProblem("validation_error", "不支持的变更种类")
    if kind in binding_changes.BINDING_KINDS:
        return binding_changes.plan_binding_change(conn, scope, operation)
    draft = find_working_draft(conn, scope.target.package_key)
    if draft.id != scope.target.id:
        raise GovernanceProblem("draft_conflict", "只能编辑该包当前工作草稿")
    draft_id, package_id, space = draft.id, draft.package_id, draft.space
    planned = {
        key: str(value) if isinstance(value, UUID) else value
        for key, value in operation.items()
    }
    planned["draftId"] = str(draft_id)
    if kind == "create_object_type":
        local_name = require_local_name(operation["localName"])
        primary_key = require_local_name(operation["primaryKey"])
        if space == "domain" and local_name in RESERVED_DOMAIN_TYPES:
            raise GovernanceProblem("validation_error", "Domain 不得平行定义 Employee 或 Organization")
        if name_taken(conn, package_id, local_name, None):
            raise GovernanceProblem("validation_error", "包内已有同名元素")
        planned.setdefault("elementId", str(uuid4()))
        planned.setdefault("primaryKeyPropertyId", str(uuid4()))
        planned["localName"] = local_name
        planned["primaryKey"] = primary_key
        planned["label"] = operation.get("label") or local_name
        planned["interfaces"] = resolve_interfaces(conn, scope.ids, operation.get("interfaces"))
        return planned
    if kind == "create_property":
        owner = UUID(str(operation["ownerTypeId"]))
        owned = live_object(conn, scope, owner)
        if owned[4] != draft_id:
            raise GovernanceProblem("not_authorized", "不能给导入对象新增属性")
        local_name = require_local_name(operation["localName"])
        if name_taken(conn, package_id, local_name, owner):
            raise GovernanceProblem("validation_error", "该对象下已有同名属性")
        if operation.get("dataType") not in {"string", "integer", "decimal", "boolean", "date", "dateTime", "enum"}:
            raise GovernanceProblem("validation_error", "不支持的属性类型")
        planned.setdefault("elementId", str(uuid4()))
        planned["localName"] = local_name
        planned["label"] = operation.get("label") or local_name
        planned["required"] = bool(operation.get("required", False))
        return planned
    if kind == "create_link_type":
        local_name = require_local_name(operation["localName"])
        if name_taken(conn, package_id, local_name, None):
            raise GovernanceProblem("validation_error", "包内已有同名元素")
        if operation.get("cardinality") not in {"1:1", "1:N", "N:1", "N:M"}:
            raise GovernanceProblem("validation_error", "基数只允许 1:1、1:N、N:1、N:M")
        live_object(conn, scope, UUID(str(operation["sourceTypeId"])))
        live_object(conn, scope, UUID(str(operation["targetTypeId"])))
        planned.setdefault("elementId", str(uuid4()))
        planned["localName"] = local_name
        planned["label"] = operation.get("label") or local_name
        return planned
    if kind == "create_interface":
        local_name = require_local_name(operation["localName"])
        if local_name in {"Identifiable", "HasLifecycle", "HasOwner"} and space != "core":
            raise GovernanceProblem("validation_error", "内置接口只能由主数据维护")
        if name_taken(conn, package_id, local_name, None):
            raise GovernanceProblem("validation_error", "包内已有同名元素")
        planned.setdefault("elementId", str(uuid4()))
        planned["localName"] = local_name
        planned["label"] = operation.get("label") or local_name
        planned["requiredProps"] = list(operation.get("requiredProps") or [])
        planned["requiredLinks"] = list(operation.get("requiredLinks") or [])
        return planned
    if kind == "create_constraint":
        local_name = require_local_name(operation["localName"])
        if name_taken(conn, package_id, local_name, None):
            raise GovernanceProblem("validation_error", "包内已有同名元素")
        if operation.get("targetKind") not in {"object_type", "property", "link_type"}:
            raise GovernanceProblem("validation_error", "约束目标种类不正确")
        if operation.get("constraintKind") not in {"shacl_shape", "axiom", "note"}:
            raise GovernanceProblem("validation_error", "约束种类不正确")
        target_id = UUID(str(operation["targetId"]))
        target = conn.execute("""
            SELECT e.kind FROM draft_element h
            JOIN element e ON e.id = h.element_id
            JOIN element_revision r ON r.id = h.revision_id
            WHERE h.draft_id = ANY(%s) AND e.id = %s AND r.deleted_at IS NULL
        """, (scope.ids, target_id)).fetchone()
        if target is None or target[0] != operation["targetKind"]:
            raise GovernanceProblem("impact_blocked", "约束目标在该草稿及其导入中不可用")
        planned.setdefault("elementId", str(uuid4()))
        planned["localName"] = local_name
        planned["label"] = operation.get("label") or local_name
        planned["payload"] = operation.get("payload") or {}
        return planned
    if kind == "update_property":
        head = live_head(conn, draft_id, UUID(str(operation["elementId"])))
        if head[1] != "property":
            raise GovernanceProblem("not_found", "只能更新属性")
        if str(head[4]) != str(operation["baseRevisionId"]):
            raise GovernanceProblem("draft_conflict", "属性修订已变化，请重新预览")
        if "localName" in operation and operation["localName"] != head[2]:
            raise GovernanceProblem("validation_error", "P1 不能修改 localName")
        owner = live_object(conn, scope, head[3])
        if owner[4] != draft_id:
            raise GovernanceProblem("not_authorized", "不能修改导入对象的属性")
        current = conn.execute("""
            SELECT data_type, required, enum_values FROM property WHERE revision_id = %s
        """, (head[4],)).fetchone()
        primary = conn.execute("""
            SELECT primary_key_prop_id FROM object_type WHERE revision_id = %s
        """, (owner[3],)).fetchone()
        data_type = operation.get("dataType", current[0])
        required = current[1] if operation.get("required") is None else bool(operation.get("required"))
        if data_type not in {"string", "integer", "decimal", "boolean", "date", "dateTime", "enum"}:
            raise GovernanceProblem("validation_error", "不支持的属性类型")
        if primary and str(primary[0]) == str(head[0]) and (data_type != current[0] or required is not True):
            raise GovernanceProblem("validation_error", "业务主键的类型和必填不能改")
        planned["label"] = operation.get("label", head[5])
        planned["dataType"] = data_type
        planned["required"] = required
        planned["enumValues"] = current[2] if operation.get("enumValues") is None else operation.get("enumValues")
        planned["baseRevisionId"] = str(head[4])
        return planned
    if kind in DELETE_KINDS:
        return _plan_delete(conn, scope, draft_id, planned, operation)
    head = live_head(conn, draft_id, UUID(str(operation["elementId"])))
    if head[1] != "object_type":
        raise GovernanceProblem("not_found", "只能更新对象类型")
    if str(head[4]) != str(operation["baseRevisionId"]):
        raise GovernanceProblem("draft_conflict", "对象修订已变化，请重新预览")
    if "localName" in operation and operation["localName"] != head[2]:
        raise GovernanceProblem("validation_error", "P1 不能修改 localName")
    planned["label"] = operation.get("label", head[5])
    planned["definition"] = head[6] if operation.get("definition") is None else operation.get("definition")
    current_synonyms = conn.execute(
        "SELECT synonyms FROM element_revision WHERE id = %s", (head[4],)
    ).fetchone()
    planned["synonyms"] = list(current_synonyms[0] or []) if operation.get("synonyms") is None else list(operation.get("synonyms") or [])
    planned["colorToken"] = operation.get("colorToken")
    if operation.get("interfaces") is not None:
        planned["interfaces"] = resolve_interfaces(conn, scope.ids, operation.get("interfaces"))
    return planned


def stage_model_change(
    conn: Connection[TupleRow], draft_id: UUID, etag: int, operation: dict,
    actor_id: str, trace_id: str, undo_of: UUID | None = None, source: str = "manual",
) -> UUID:
    return stage_model_batch(
        conn, draft_id, etag, [operation], actor_id, trace_id, undo_of=undo_of, source=source,
    )


def stage_model_batch(
    conn: Connection[TupleRow], draft_id: UUID, etag: int, operations: list[dict],
    actor_id: str, trace_id: str, undo_of: UUID | None = None, source: str = "manual",
    candidate_ref: dict | None = None, dependencies: Dependencies | None = None,
) -> UUID:
    change_id = uuid4()
    source_ref = {"dependencies": dependencies or {"imports": [], "importedDrafts": {}, "endpoints": {}}}
    if candidate_ref is not None:
        source_ref = {**source_ref, "candidateSelection": candidate_ref}
    diff = [{
        "elementId": operation.get("elementId"),
        "field": operation["kind"],
        "before": None,
        "after": {key: value for key, value in operation.items() if key != "draftId"},
    } for operation in operations]
    conn.execute("""
        INSERT INTO change_set (
          id, draft_id, source, source_ref, base_etag, status,
          operations, diff, impact, undo_of, actor_id, trace_id
        ) VALUES (%s, %s, %s, %s, %s, 'preview', %s, %s, %s, %s, %s, %s)
    """, (
        change_id, draft_id, "undo" if undo_of else source,
        Jsonb(source_ref),
        etag, Jsonb(operations), Jsonb(diff),
        Jsonb({"requiresRevalidation": True, "tightensCardinality": False}),
        undo_of, actor_id, trace_id,
    ))
    return change_id


def load_change_operations(conn: Connection[TupleRow], change_id: UUID) -> list[dict]:
    row = conn.execute("SELECT operations FROM change_set WHERE id = %s", (change_id,)).fetchone()
    if row is None:
        raise GovernanceProblem("not_found", "变更集不存在")
    return list(row[0] or [])


def _insert_revision(
    conn: Connection[TupleRow], package_id: UUID, draft_id: UUID, element_id: UUID,
    label: str, parent: UUID | None = None, deleted: bool = False, *,
    definition: str | None = None, synonyms: list[str] | None = None,
) -> UUID:
    revision_id = uuid4()
    inherited = None
    if parent is not None:
        inherited = conn.execute("""
            SELECT definition, synonyms, semantic_owner, tech_owner, source_ref
            FROM element_revision WHERE id = %s
        """, (parent,)).fetchone()
    conn.execute("""
        INSERT INTO element_revision (
          id, package_id, draft_id, element_id, parent_revision_id, label, deleted_at, definition,
          synonyms, semantic_owner, tech_owner, source_ref
        ) VALUES (
          %s, %s, %s, %s, %s, %s, CASE WHEN %s THEN now() ELSE NULL END, %s,
          %s, %s, %s, %s
        )
    """, (
        revision_id, package_id, draft_id, element_id, parent, label, deleted,
        definition if definition is not None else (inherited[0] if inherited else None),
        list(synonyms) if synonyms is not None else (list(inherited[1] or []) if inherited else []),
        inherited[2] if inherited else None,
        inherited[3] if inherited else None,
        inherited[4] if inherited else None,
    ))
    return revision_id


def _put_head(conn: Connection[TupleRow], draft_id: UUID, element_id: UUID, revision_id: UUID) -> None:
    conn.execute("""
        INSERT INTO draft_element (draft_id, element_id, revision_id) VALUES (%s, %s, %s)
        ON CONFLICT (draft_id, element_id) DO UPDATE SET revision_id = EXCLUDED.revision_id
    """, (draft_id, element_id, revision_id))


def apply_planned_change(
    conn: Connection[TupleRow], scope: DraftScope, operation: dict,
) -> list[dict]:
    package_id = conn.execute("SELECT package_id FROM draft WHERE id = %s", (scope.target.id,)).fetchone()[0]
    kind = operation["kind"]
    revisions: list[dict] = []
    if kind == "create_object_type":
        object_id = UUID(operation["elementId"])
        property_id = UUID(operation["primaryKeyPropertyId"])
        conn.execute(
            "INSERT INTO element (id, package_id, kind, local_name) VALUES (%s, %s, 'object_type', %s)",
            (object_id, package_id, operation["localName"]),
        )
        conn.execute(
            "INSERT INTO element (id, package_id, kind, local_name, owner_type_id) VALUES (%s, %s, 'property', %s, %s)",
            (property_id, package_id, operation["primaryKey"], object_id),
        )
        property_revision = _insert_revision(
            conn, package_id, scope.target.id, property_id, operation.get("primaryKeyLabel") or operation["primaryKey"],
        )
        conn.execute(
            "INSERT INTO property (revision_id, data_type, required) VALUES (%s, 'string', true)",
            (property_revision,),
        )
        object_revision = _insert_revision(
            conn, package_id, scope.target.id, object_id, operation["label"],
            definition=operation.get("definition"), synonyms=operation.get("synonyms"),
        )
        conn.execute("""
            INSERT INTO object_type (revision_id, primary_key_prop_id, color_token, interfaces, access_mode)
            VALUES (%s, %s, %s, %s, 'virtual')
        """, (object_revision, property_id, operation.get("colorToken"), operation.get("interfaces") or []))
        _put_head(conn, scope.target.id, property_id, property_revision)
        _put_head(conn, scope.target.id, object_id, object_revision)
        revisions = [
            {"elementId": str(property_id), "revisionId": str(property_revision), "kind": "property"},
            {"elementId": str(object_id), "revisionId": str(object_revision), "kind": "object_type"},
        ]
    elif kind == "create_property":
        element_id = UUID(operation["elementId"])
        owner = UUID(str(operation["ownerTypeId"]))
        conn.execute(
            "INSERT INTO element (id, package_id, kind, local_name, owner_type_id) VALUES (%s, %s, 'property', %s, %s)",
            (element_id, package_id, operation["localName"], owner),
        )
        revision = _insert_revision(conn, package_id, scope.target.id, element_id, operation["label"])
        conn.execute(
            "INSERT INTO property (revision_id, data_type, required, enum_values) VALUES (%s, %s, %s, %s)",
            (revision, operation["dataType"], operation.get("required", False), Jsonb(operation.get("enumValues"))),
        )
        _put_head(conn, scope.target.id, element_id, revision)
        revisions = [{"elementId": str(element_id), "revisionId": str(revision), "kind": "property"}]
    elif kind == "create_link_type":
        element_id = UUID(operation["elementId"])
        conn.execute(
            "INSERT INTO element (id, package_id, kind, local_name) VALUES (%s, %s, 'link_type', %s)",
            (element_id, package_id, operation["localName"]),
        )
        revision = _insert_revision(conn, package_id, scope.target.id, element_id, operation["label"])
        conn.execute("""
            INSERT INTO link_type (revision_id, source_type_id, target_type_id, cardinality, directed, temporal_flag)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            revision, operation["sourceTypeId"], operation["targetTypeId"], operation["cardinality"],
            operation.get("directed", True), operation.get("temporal", False),
        ))
        _put_head(conn, scope.target.id, element_id, revision)
        revisions = [{"elementId": str(element_id), "revisionId": str(revision), "kind": "link_type"}]
    elif kind == "create_interface":
        element_id = UUID(operation["elementId"])
        conn.execute(
            "INSERT INTO element (id, package_id, kind, local_name) VALUES (%s, %s, 'interface', %s)",
            (element_id, package_id, operation["localName"]),
        )
        revision = _insert_revision(conn, package_id, scope.target.id, element_id, operation["label"])
        conn.execute("""
            INSERT INTO interface_def (revision_id, required_props, required_links, builtin)
            VALUES (%s, %s, %s, false)
        """, (revision, Jsonb(operation.get("requiredProps") or []), Jsonb(operation.get("requiredLinks") or [])))
        _put_head(conn, scope.target.id, element_id, revision)
        revisions = [{"elementId": str(element_id), "revisionId": str(revision), "kind": "interface"}]
    elif kind == "create_constraint":
        element_id = UUID(operation["elementId"])
        conn.execute(
            "INSERT INTO element (id, package_id, kind, local_name) VALUES (%s, %s, 'constraint', %s)",
            (element_id, package_id, operation["localName"]),
        )
        revision = _insert_revision(conn, package_id, scope.target.id, element_id, operation["label"])
        conn.execute("""
            INSERT INTO constraint_def (revision_id, target_kind, target_id, kind, payload)
            VALUES (%s, %s, %s, %s, %s)
        """, (
            revision, operation["targetKind"], operation["targetId"],
            operation["constraintKind"], Jsonb(operation.get("payload") or {}),
        ))
        _put_head(conn, scope.target.id, element_id, revision)
        revisions = [{"elementId": str(element_id), "revisionId": str(revision), "kind": "constraint"}]
    elif kind == "update_object_type":
        element_id = UUID(str(operation["elementId"]))
        head = live_head(conn, scope.target.id, element_id)
        current = conn.execute("""
            SELECT primary_key_prop_id, color_token, interfaces, access_mode, super_type_id, deferred_reason
            FROM object_type WHERE revision_id = %s
        """, (head[4],)).fetchone()
        revision = _insert_revision(
            conn, package_id, scope.target.id, element_id, operation.get("label") or head[5], head[4],
            definition=operation.get("definition", head[6]),
            synonyms=operation.get("synonyms"),
        )
        interfaces = current[2] if operation.get("interfaces") is None else operation["interfaces"]
        color = current[1] if operation.get("colorToken") is None else operation["colorToken"]
        conn.execute("""
            INSERT INTO object_type (
              revision_id, primary_key_prop_id, super_type_id, color_token, interfaces, access_mode, deferred_reason
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (revision, current[0], current[4], color, interfaces, current[3], current[5]))
        updated = conn.execute("""
            UPDATE draft_element SET revision_id = %s
            WHERE draft_id = %s AND element_id = %s AND revision_id = %s
        """, (revision, scope.target.id, element_id, head[4]))
        if updated.rowcount != 1:
            raise GovernanceProblem("draft_conflict", "对象修订已变化，请重新预览")
        revisions = [{"elementId": str(element_id), "revisionId": str(revision), "kind": "object_type"}]
        binding_changes.copy_binding_payload(conn, "object_type", revision, head[4])
    elif kind == "update_property":
        element_id = UUID(str(operation["elementId"]))
        head = live_head(conn, scope.target.id, element_id)
        current = conn.execute("""
            SELECT enum_values, semantic_role, unit, sensitivity, deferred, deferred_reason
            FROM property WHERE revision_id = %s
        """, (head[4],)).fetchone()
        revision = _insert_revision(
            conn, package_id, scope.target.id, element_id, operation.get("label") or head[5], head[4],
            definition=head[6],
        )
        conn.execute("""
            INSERT INTO property (
              revision_id, data_type, required, enum_values, semantic_role, unit, sensitivity, deferred, deferred_reason
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            revision, operation["dataType"], operation.get("required", False),
            Jsonb(operation.get("enumValues") if operation.get("enumValues") is not None else current[0]),
            current[1], current[2], current[3], current[4], current[5],
        ))
        updated = conn.execute("""
            UPDATE draft_element SET revision_id = %s
            WHERE draft_id = %s AND element_id = %s AND revision_id = %s
        """, (revision, scope.target.id, element_id, head[4]))
        if updated.rowcount != 1:
            raise GovernanceProblem("draft_conflict", "属性修订已变化，请重新预览")
        revisions = [{"elementId": str(element_id), "revisionId": str(revision), "kind": "property"}]
    elif kind in DELETE_KINDS:
        revisions = []
        for item in operation.get("removed") or []:
            element_id = UUID(str(item["elementId"]))
            head = live_head(conn, scope.target.id, element_id)
            if str(head[4]) != str(item["baseRevisionId"]):
                raise GovernanceProblem("draft_conflict", "删除目标修订已变化，请重新预览")
            revision = _insert_revision(
                conn, package_id, scope.target.id, element_id, head[5], head[4],
                deleted=True, definition=head[6],
            )
            updated = conn.execute("""
                UPDATE draft_element SET revision_id = %s
                WHERE draft_id = %s AND element_id = %s AND revision_id = %s
            """, (revision, scope.target.id, element_id, head[4]))
            if updated.rowcount != 1:
                raise GovernanceProblem("draft_conflict", "删除目标修订已变化，请重新预览")
            revisions.append({"elementId": str(element_id), "revisionId": str(revision), "kind": head[1]})
        if not revisions:
            raise GovernanceProblem("validation_error", "删除预览没有可写入的目标")
    elif kind in binding_changes.BINDING_KINDS:
        revisions = binding_changes.apply_binding_change(
            conn, scope, operation, _insert_revision, _put_head,
        )
    else:
        raise GovernanceProblem("validation_error", "不支持的变更种类")
    return revisions


def undo_planned_change(
    conn: Connection[TupleRow], scope: DraftScope, change_id: UUID,
) -> list[dict]:
    items = conn.execute("""
        SELECT i.element_id, i.before_revision_id, i.after_revision_id, h.revision_id
        FROM change_item i
        LEFT JOIN draft_element h ON h.draft_id = %s AND h.element_id = i.element_id
        WHERE i.change_set_id = %s ORDER BY i.seq
    """, (scope.target.id, change_id)).fetchall()
    if not items:
        raise GovernanceProblem("draft_conflict", "变更没有可用的撤销记录")
    if any(current != after for _, _, after, current in items):
        raise GovernanceProblem("draft_conflict", "原变更头已被替换，不能撤销")
    undo_heads = {element_id: before for element_id, before, _, _ in items}
    removed = [element_id for element_id, before in undo_heads.items() if before is None]
    if referenced_removals(conn, [scope.target.id], removed, undo_heads=undo_heads):
        raise GovernanceProblem("impact_blocked", "仍有草稿定义引用本次拟移除的定义，不能撤销")
    package_id = conn.execute("SELECT package_id FROM draft WHERE id = %s", (scope.target.id,)).fetchone()[0]
    revisions: list[dict] = []
    for element_id, before_revision_id, after_revision_id, _current in items:
        kind, label = conn.execute("""
            SELECT e.kind, r.label FROM element e JOIN element_revision r ON r.element_id = e.id
            WHERE e.id = %s AND r.id = %s
        """, (element_id, after_revision_id)).fetchone()
        if before_revision_id is None:
            revision = _insert_revision(
                conn, package_id, scope.target.id, element_id, label, after_revision_id, deleted=True,
            )
        else:
            revision = _copy_revision(conn, package_id, scope.target.id, element_id, before_revision_id, after_revision_id, kind)
        updated = conn.execute("""
            UPDATE draft_element SET revision_id = %s
            WHERE draft_id = %s AND element_id = %s AND revision_id = %s
        """, (revision, scope.target.id, element_id, after_revision_id))
        if updated.rowcount != 1:
            raise GovernanceProblem("draft_conflict", "原变更头已被替换，不能撤销")
        revisions.append({"elementId": str(element_id), "revisionId": str(revision), "kind": kind})
    return revisions


def _copy_revision(
    conn: Connection[TupleRow], package_id: UUID, draft_id: UUID, element_id: UUID,
    source_revision: UUID, parent: UUID, kind: str,
) -> UUID:
    revision = uuid4()
    deleted_at, = conn.execute("""
        INSERT INTO element_revision (
          id, package_id, draft_id, element_id, parent_revision_id, label, definition,
          synonyms, semantic_owner, tech_owner, source_ref, deleted_at
        ) SELECT %s, package_id, %s, element_id, %s, label, definition,
                 synonyms, semantic_owner, tech_owner, source_ref, deleted_at
          FROM element_revision WHERE id = %s
        RETURNING deleted_at
    """, (revision, draft_id, parent, source_revision)).fetchone()
    if deleted_at is not None:
        return revision
    if kind == "object_type":
        conn.execute("""
            INSERT INTO object_type (
              revision_id, primary_key_prop_id, super_type_id, color_token, interfaces, access_mode, deferred_reason
            ) SELECT %s, primary_key_prop_id, super_type_id, color_token, interfaces, access_mode, deferred_reason
              FROM object_type WHERE revision_id = %s
        """, (revision, source_revision))
        binding_changes.copy_binding_payload(conn, "object_type", revision, source_revision)
    elif kind == "property":
        conn.execute("""
            INSERT INTO property (
              revision_id, data_type, required, enum_values, semantic_role, unit, sensitivity, deferred, deferred_reason
            ) SELECT %s, data_type, required, enum_values, semantic_role, unit, sensitivity, deferred, deferred_reason
              FROM property WHERE revision_id = %s
        """, (revision, source_revision))
    elif kind == "link_type":
        conn.execute("""
            INSERT INTO link_type (
              revision_id, source_type_id, target_type_id, cardinality, directed,
              inverse_link_id, temporal_flag, deferred_reason
            ) SELECT %s, source_type_id, target_type_id, cardinality, directed,
                     inverse_link_id, temporal_flag, deferred_reason
              FROM link_type WHERE revision_id = %s
        """, (revision, source_revision))
        binding_changes.copy_binding_payload(conn, "link_type", revision, source_revision)
    elif kind == "interface":
        conn.execute("""
            INSERT INTO interface_def (revision_id, required_props, required_links, builtin)
            SELECT %s, required_props, required_links, builtin FROM interface_def WHERE revision_id = %s
        """, (revision, source_revision))
    elif kind == "constraint":
        conn.execute("""
            INSERT INTO constraint_def (revision_id, target_kind, target_id, kind, payload)
            SELECT %s, target_kind, target_id, kind, payload FROM constraint_def WHERE revision_id = %s
        """, (revision, source_revision))
    else:
        binding_changes.copy_binding_payload(conn, kind, revision, source_revision)
    return revision


def _removed_item(head: tuple) -> dict:
    return {
        "elementId": str(head[0]), "baseRevisionId": str(head[4]),
        "kind": head[1], "label": head[5], "localName": head[2],
    }


def _live_or_imported(conn: Connection[TupleRow], scope: DraftScope, draft_id: UUID, element_id: UUID) -> tuple:
    try:
        return live_head(conn, draft_id, element_id)
    except GovernanceProblem as exc:
        if exc.code != "not_found":
            raise
        owned = live_object(conn, scope, element_id)
        if owned[4] != draft_id:
            raise GovernanceProblem("not_authorized", "不能删除导入对象") from exc
        raise


def _owned_properties(conn: Connection[TupleRow], draft_id: UUID, object_id: UUID) -> list[tuple]:
    rows = conn.execute("""
        SELECT e.id, e.kind, e.local_name, e.owner_type_id, r.id, r.label, r.definition
        FROM draft_element h
        JOIN element e ON e.id = h.element_id
        JOIN element_revision r ON r.id = h.revision_id
        WHERE h.draft_id = %s AND e.owner_type_id = %s AND e.kind = 'property' AND r.deleted_at IS NULL
        ORDER BY e.local_name
    """, (draft_id, object_id)).fetchall()
    return list(rows)


def _blocked_removals(conn: Connection[TupleRow], scope: DraftScope, removed: list[UUID]) -> set[UUID]:
    return referenced_removals(
        conn, [scope.target.id], removed,
        undo_heads={element_id: None for element_id in removed},
    )


def _plan_delete(
    conn: Connection[TupleRow], scope: DraftScope, draft_id: UUID, planned: dict, operation: dict,
) -> dict:
    kind = operation["kind"]
    expected = {
        "delete_object_type": "object_type",
        "delete_property": "property",
        "delete_link_type": "link_type",
        "delete_function": "function",
        "delete_action": "action",
        "delete_business_rule": "business_rule",
        "delete_data_binding": "data_binding",
    }[kind]
    element_id = UUID(str(operation["elementId"]))
    head = _live_or_imported(conn, scope, draft_id, element_id) if expected == "object_type" else live_head(
        conn, draft_id, element_id,
    )
    if head[1] != expected:
        raise GovernanceProblem("not_found", "删除目标种类不匹配")
    if str(head[4]) != str(operation["baseRevisionId"]):
        raise GovernanceProblem("draft_conflict", "删除目标修订已变化，请重新预览")
    if expected == "property":
        owner = live_object(conn, scope, head[3])
        if owner[4] != draft_id:
            raise GovernanceProblem("not_authorized", "不能删除导入对象的属性")
        primary = conn.execute(
            "SELECT primary_key_prop_id FROM object_type WHERE revision_id = %s", (owner[3],),
        ).fetchone()
        if primary and str(primary[0]) == str(head[0]):
            raise GovernanceProblem("validation_error", "不能删除对象的业务主键")
    removed_heads = [head]
    if kind == "delete_object_type":
        removed_heads.extend(_owned_properties(conn, draft_id, element_id))
    removed = [_removed_item(item) for item in removed_heads]
    blocked = _blocked_removals(conn, scope, [UUID(item["elementId"]) for item in removed])
    if blocked:
        raise GovernanceProblem("impact_blocked", "仍有草稿定义引用本次拟删除的定义，不能删除")
    planned["elementId"] = str(head[0])
    planned["baseRevisionId"] = str(head[4])
    planned["removed"] = removed
    return planned


def bump_draft(conn: Connection[TupleRow], draft_id: UUID, etag: int) -> int:
    draft = conn.execute("""
        UPDATE draft SET etag = etag + 1, status = 'editing'
        WHERE id = %s AND etag = %s AND status IN ('editing', 'publishable') RETURNING etag
    """, (draft_id, etag)).fetchone()
    if draft is None:
        raise GovernanceProblem("draft_conflict", "草稿已被更新或不可编辑")
    return draft[0]


def record_model_apply(
    conn: Connection[TupleRow], draft_id: UUID, change_id: UUID, revisions: list[dict],
    etag: int, actor_id: str, trace_id: str, undo_of: UUID | None, before_items: list[tuple] | None = None,
) -> None:
    row = conn.execute("""
        UPDATE change_set SET status = 'confirmed', applied_etag = %s, confirmed_at = now()
        WHERE id = %s AND status = 'preview'
    """, (etag, change_id))
    if row.rowcount != 1:
        raise GovernanceProblem("draft_conflict", "变更预览已处理")
    for index, item in enumerate(revisions, start=1):
        before = None if before_items is None else before_items[index - 1]
        conn.execute("""
            INSERT INTO change_item (
              change_set_id, draft_id, seq, element_id, before_revision_id,
              after_revision_id, before_json, after_json
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            change_id, draft_id, index, item["elementId"],
            None if before is None else before[0], item["revisionId"],
            None if before is None else Jsonb({"revisionId": str(before[0])}),
            Jsonb(item),
        ))
    conn.execute("""
        INSERT INTO governance_audit (
          event_type, draft_id, change_set_id, actor_id, trace_id, outcome, detail
        ) VALUES (%s, %s, %s, %s, %s, 'success', %s)
    """, (
        "change_undone" if undo_of else "change_confirmed", draft_id, change_id, actor_id, trace_id,
        Jsonb({"undoOf": str(undo_of) if undo_of else None}),
    ))
