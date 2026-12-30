"""Plan and apply resolver, binding, capability and scenario draft edits."""

from __future__ import annotations

from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg.types.json import Jsonb

from app.model.binding_contracts import (
    ContractRejected,
    validate_data_binding,
    validate_object_resolver,
    validate_relation_binding,
    validate_scenario,
)
from app.model.draft_changes import GovernanceProblem
from app.persistence.draft_change_scope import DraftScope
from app.persistence.draft_model import find_working_draft, name_taken
from app.persistence.query_routes import QUERY_ROUTE_KINDS, apply_query_route, plan_query_route


def live_head(*args, **kwargs):
    from app.persistence.draft_model_changes import live_head as _live_head
    return _live_head(*args, **kwargs)


def live_object(*args, **kwargs):
    from app.persistence.draft_model_changes import live_object as _live_object
    return _live_object(*args, **kwargs)


def require_local_name(*args, **kwargs):
    from app.persistence.draft_model_changes import require_local_name as _require_local_name
    return _require_local_name(*args, **kwargs)

BINDING_KINDS = {
    "create_function", "create_action", "create_business_rule", "update_business_rule", "create_scenario",
    "create_data_binding", "put_data_binding", "create_projection_spec",
    "put_object_resolver", "put_link_binding", *QUERY_ROUTE_KINDS,
}


def _catalog_fields(conn, package_key: str, operation: dict) -> dict:
    table_id = operation.get("tableId")
    snapshot_id = operation.get("snapshotId")
    column_id = operation.get("columnId")
    if not any((table_id, snapshot_id, column_id)):
        return {}
    if not all((table_id, snapshot_id, column_id)):
        raise GovernanceProblem("validation_error", "目录绑定必须同时提供 tableId、snapshotId 与 columnId")
    from app.persistence.schema_catalog import require_current_column
    resolved = require_current_column(conn, package_key, str(table_id), str(snapshot_id), str(column_id))
    return {
        "tableId": str(table_id),
        "snapshotId": str(snapshot_id),
        "columnId": str(column_id),
        "columnName": resolved["columnName"],
    }


def _reject(problem: ContractRejected) -> None:
    raise GovernanceProblem(problem.code if problem.code in {
        "validation_error", "not_authorized", "missing_key", "stale_evidence",
    } else "validation_error", problem.message) from problem


def _live_kind(conn: Connection[TupleRow], scope: DraftScope, element_id: UUID, kind: str) -> tuple:
    row = conn.execute("""
        SELECT e.id, e.kind, e.local_name, e.owner_type_id, r.id, r.label, h.draft_id, p.package_key
        FROM draft_element h
        JOIN draft d ON d.id = h.draft_id
        JOIN package p ON p.id = d.package_id
        JOIN element e ON e.id = h.element_id AND e.package_id = d.package_id
        JOIN element_revision r ON r.id = h.revision_id
        WHERE h.draft_id = ANY(%s) AND e.id = %s AND e.kind = %s AND r.deleted_at IS NULL
    """, (scope.ids, element_id, kind)).fetchone()
    if row is None:
        raise GovernanceProblem("impact_blocked", "引用目标不在当前草稿及其导入中")
    return row


def function_catalog(conn: Connection[TupleRow], scope: DraftScope) -> dict[str, dict]:
    rows = conn.execute("""
        SELECT e.id, f.side_effect
        FROM draft_element h
        JOIN element e ON e.id = h.element_id
        JOIN element_revision r ON r.id = h.revision_id
        JOIN function_def f ON f.revision_id = r.id
        WHERE h.draft_id = ANY(%s) AND e.kind = 'function' AND r.deleted_at IS NULL
    """, (scope.ids,)).fetchall()
    return {str(element_id): {"sideEffect": side_effect} for element_id, side_effect in rows}


def link_endpoints(conn: Connection[TupleRow], scope: DraftScope) -> dict[UUID, tuple[UUID, UUID]]:
    rows = conn.execute("""
        SELECT e.id, l.source_type_id, l.target_type_id
        FROM draft_element h
        JOIN element e ON e.id = h.element_id
        JOIN element_revision r ON r.id = h.revision_id
        JOIN link_type l ON l.revision_id = r.id
        WHERE h.draft_id = ANY(%s) AND e.kind = 'link_type' AND r.deleted_at IS NULL
    """, (scope.ids,)).fetchall()
    return {element_id: (source, target) for element_id, source, target in rows}


def plan_binding_change(conn: Connection[TupleRow], scope: DraftScope, operation: dict) -> dict:
    kind = operation.get("kind")
    if kind not in BINDING_KINDS:
        raise GovernanceProblem("validation_error", "不支持的变更种类")
    draft = find_working_draft(conn, scope.target.package_key)
    if draft.id != scope.target.id:
        raise GovernanceProblem("draft_conflict", "只能编辑该包当前工作草稿")
    planned = {
        key: str(value) if isinstance(value, UUID) else value
        for key, value in operation.items()
    }
    planned["draftId"] = str(draft.id)
    if kind == "create_function":
        local_name = require_local_name(operation.get("localName") or operation.get("name"))
        if operation.get("sideEffect") is not False:
            raise GovernanceProblem("validation_error", "Function 的 sideEffect 必须为 false")
        if name_taken(conn, draft.package_id, local_name, None):
            raise GovernanceProblem("validation_error", "包内已有同名元素")
        for type_id in operation.get("bindTypeIds") or []:
            live_object(conn, scope, UUID(str(type_id)))
        planned.setdefault("elementId", str(uuid4()))
        planned["localName"] = local_name
        planned["label"] = operation.get("label") or local_name
        planned["roles"] = list(operation.get("roles") or [])
        planned["adapter"] = operation.get("adapter") or f"{draft.package_key}.{local_name}"
        planned["paramSchema"] = operation.get("paramSchema") or {"type": "object"}
        planned["resultSchema"] = operation.get("resultSchema") or {"type": "object"}
        planned["bindTypeIds"] = [str(item) for item in operation.get("bindTypeIds") or []]
        planned["timeoutMs"] = int(operation.get("timeoutMs") or 5000)
        return planned
    if kind == "create_action":
        local_name = require_local_name(operation.get("localName") or operation.get("name"))
        if name_taken(conn, draft.package_id, local_name, None):
            raise GovernanceProblem("validation_error", "包内已有同名元素")
        if operation.get("risk") not in {"L1", "L2", "L3"}:
            raise GovernanceProblem("validation_error", "Action 风险等级不正确")
        planned.setdefault("elementId", str(uuid4()))
        planned["localName"] = local_name
        planned["label"] = operation.get("label") or local_name
        planned["roles"] = list(operation.get("roles") or [])
        planned["adapter"] = operation.get("adapter") or f"{draft.package_key}.{local_name}"
        planned["paramSchema"] = operation.get("paramSchema") or {"type": "object"}
        planned["resultSchema"] = operation.get("resultSchema") or {"type": "object"}
        planned["bindTypeIds"] = [str(item) for item in operation.get("bindTypeIds") or []]
        planned["ruleIds"] = [str(item) for item in operation.get("ruleIds") or []]
        return planned
    if kind == "create_business_rule":
        local_name = require_local_name(operation.get("localName") or operation.get("name"))
        if name_taken(conn, draft.package_id, local_name, None):
            raise GovernanceProblem("validation_error", "包内已有同名元素")
        evaluator = operation.get("evaluator")
        if not isinstance(evaluator, str) or not evaluator.strip() or any(
            token in evaluator for token in (" ", ";", "(", ")", "{", "}")
        ):
            raise GovernanceProblem("validation_error", "业务规则只能引用已登记命名求值器")
        planned.setdefault("elementId", str(uuid4()))
        planned["localName"] = local_name
        planned["label"] = operation.get("label") or local_name
        planned["evaluator"] = evaluator.strip()
        planned["inputMap"] = operation.get("inputMap") or {}
        planned["reasonCode"] = operation.get("reasonCode") or local_name
        planned["evidenceFields"] = list(operation.get("evidenceFields") or [])
        return planned
    if kind == "update_business_rule":
        head = live_head(conn, draft.id, UUID(str(operation["elementId"])))
        if head[1] != "business_rule":
            raise GovernanceProblem("not_found", "只能更新业务规则")
        if str(head[4]) != str(operation["baseRevisionId"]):
            raise GovernanceProblem("draft_conflict", "规则修订已变化，请重新预览")
        if "localName" in operation and operation["localName"] != head[2]:
            raise GovernanceProblem("validation_error", "P1 不能修改 localName")
        current = conn.execute("""
            SELECT evaluator, input_map, reason_code, evidence_fields
            FROM business_rule WHERE revision_id = %s
        """, (head[4],)).fetchone()
        evaluator = operation.get("evaluator", current[0])
        if not isinstance(evaluator, str) or not evaluator.strip() or any(
            token in evaluator for token in (" ", ";", "(", ")", "{", "}")
        ):
            raise GovernanceProblem("validation_error", "业务规则只能引用已登记命名求值器")
        planned["localName"] = head[2]
        planned["label"] = operation.get("label", head[5])
        planned["evaluator"] = evaluator.strip()
        planned["inputMap"] = current[1] if operation.get("inputMap") is None else operation.get("inputMap")
        planned["reasonCode"] = operation.get("reasonCode", current[2])
        planned["evidenceFields"] = list(
            current[3] if operation.get("evidenceFields") is None else operation.get("evidenceFields") or []
        )
        planned["baseRevisionId"] = str(head[4])
        return planned
    if kind == "create_projection_spec":
        local_name = require_local_name(operation.get("localName") or operation.get("specKey"))
        if name_taken(conn, draft.package_id, local_name, None):
            raise GovernanceProblem("validation_error", "包内已有同名元素")
        live_object(conn, scope, UUID(str(operation["objectTypeId"])))
        planned.setdefault("elementId", str(uuid4()))
        planned["localName"] = local_name
        planned["label"] = operation.get("label") or local_name
        planned["objectTypeId"] = str(operation["objectTypeId"])
        planned["sourceSystem"] = operation.get("sourceSystem") or "itsm"
        planned["sourceAdapter"] = operation.get("sourceAdapter") or "itsm.sample"
        planned["filter"] = operation.get("filter") or {}
        planned["fieldMap"] = operation.get("fieldMap") or {}
        planned["keyFields"] = list(operation.get("keyFields") or [])
        return planned
    if kind in {"create_data_binding", "put_data_binding"}:
        try:
            binding = validate_data_binding(operation)
        except ContractRejected as problem:
            _reject(problem)
        target = _live_kind(conn, scope, binding.target_id, "property" if binding.target_kind == "property" else "object_type")
        if target[6] != draft.id:
            raise GovernanceProblem("not_authorized", "不能给导入元素写绑定")
        if binding.target_kind == "property":
            owner = UUID(str(operation["ownerTypeId"]))
            if target[3] != owner:
                raise GovernanceProblem("validation_error", "属性绑定的 ownerTypeId 与归属不一致")
        catalog = _catalog_fields(conn, draft.package_key, operation)
        existing = conn.execute("""
            SELECT e.id, h.revision_id FROM draft_element h
            JOIN element e ON e.id = h.element_id
            JOIN element_revision r ON r.id = h.revision_id
            JOIN data_binding b ON b.revision_id = r.id
            WHERE h.draft_id = %s AND b.target_id = %s AND r.deleted_at IS NULL
        """, (draft.id, binding.target_id)).fetchone()
        if kind == "create_data_binding" and existing:
            raise GovernanceProblem("validation_error", "同一草稿中绑定目标必须唯一")
        if kind == "put_data_binding" and existing:
            planned["elementId"] = str(existing[0])
            planned["baseRevisionId"] = str(existing[1])
            planned["localName"] = conn.execute(
                "SELECT local_name FROM element WHERE id = %s", (existing[0],),
            ).fetchone()[0]
        else:
            planned.setdefault("elementId", str(uuid4()))
            planned.setdefault("localName", f"bind{uuid4().hex[:12]}")
        planned["label"] = operation.get("label") or planned["localName"]
        planned["targetKind"] = binding.target_kind
        planned["targetId"] = str(binding.target_id)
        planned["mode"] = binding.mode
        planned["system"] = binding.system
        planned["path"] = catalog.get("columnName") or binding.path
        planned["freshness"] = (
            {"kind": "live"} if binding.freshness.kind == "live"
            else {"kind": "maxAge", "maxAgeSeconds": binding.freshness.max_age_seconds}
        )
        planned["deferred"] = binding.deferred
        planned["deferredReason"] = binding.deferred_reason
        planned["transform"] = binding.transform
        planned["projectionSpecId"] = str(binding.projection_spec_id) if binding.projection_spec_id else None
        planned.update(catalog)
        planned["kind"] = "put_data_binding" if existing and kind == "put_data_binding" else "create_data_binding"
        if existing and kind == "put_data_binding":
            planned["kind"] = "put_data_binding"
        return planned
    if kind in QUERY_ROUTE_KINDS:
        return plan_query_route(conn, scope, draft.package_id, operation)
    if kind == "create_scenario":
        payload = {
            **operation,
            "packageKey": draft.package_key,
            "scenarioKey": operation.get("scenarioKey") or operation.get("localName"),
        }
        try:
            scenario = validate_scenario(payload, link_endpoints=link_endpoints(conn, scope))
        except ContractRejected as problem:
            _reject(problem)
        stored_name = require_local_name(scenario.scenario_key)
        if name_taken(conn, draft.package_id, stored_name, None):
            raise GovernanceProblem("validation_error", "包内已有同名场景")
        for type_id in scenario.include_type_ids:
            live_object(conn, scope, type_id)
        planned.setdefault("elementId", str(uuid4()))
        planned["localName"] = stored_name
        planned["scenarioKey"] = scenario.scenario_key
        planned["label"] = scenario.title
        planned["definition"] = scenario.summary
        planned["roles"] = list(scenario.roles)
        planned["includeTypeIds"] = [str(item) for item in scenario.include_type_ids]
        planned["includePropertyIds"] = [str(item) for item in scenario.include_property_ids]
        planned["includeLinkIds"] = [str(item) for item in scenario.include_link_ids]
        planned["includeFunctionIds"] = [str(item) for item in scenario.include_function_ids]
        planned["includeActionIds"] = [str(item) for item in scenario.include_action_ids]
        planned["includeRuleIds"] = [str(item) for item in scenario.include_rule_ids]
        planned["includeKnowledgeRefIds"] = [str(item) for item in scenario.include_knowledge_ref_ids]
        planned["relationPaths"] = [
            [{"linkTypeId": str(hop.link_type_id), "direction": hop.direction} for hop in path]
            for path in scenario.relation_paths
        ]
        planned["evidenceRequirements"] = scenario.evidence_requirements
        return planned
    if kind == "put_object_resolver":
        object_id = UUID(str(operation.get("objectTypeId") or operation.get("elementId")))
        owned = live_object(conn, scope, object_id)
        if owned[4] != draft.id:
            raise GovernanceProblem("not_authorized", "不能给导入对象写解析器")
        head = live_head(conn, draft.id, object_id)
        try:
            resolver = validate_object_resolver(
                {**operation, "objectTypeId": str(object_id)},
                function_catalog(conn, scope),
            )
        except ContractRejected as problem:
            _reject(problem)
        planned["elementId"] = str(object_id)
        planned["baseRevisionId"] = str(head[4])
        planned["objectTypeId"] = str(resolver.object_type_id)
        planned["exactFunctionId"] = str(resolver.exact_function_id) if resolver.exact_function_id else None
        planned["listFunctionId"] = str(resolver.list_function_id) if resolver.list_function_id else None
        planned["keyMap"] = resolver.key_map
        planned["filterMap"] = resolver.filter_map
        planned["pageMap"] = resolver.page_map
        planned["resultMap"] = resolver.result_map
        return planned
    link_id = UUID(str(operation.get("linkTypeId") or operation.get("elementId")))
    link = _live_kind(conn, scope, link_id, "link_type")
    if link[6] != draft.id:
        raise GovernanceProblem("not_authorized", "不能给导入关系写绑定")
    head = live_head(conn, draft.id, link_id)
    try:
        binding = validate_relation_binding({**operation, "linkTypeId": str(link_id)})
    except ContractRejected as problem:
        _reject(problem)
    endpoints = conn.execute(
        "SELECT source_type_id, target_type_id FROM link_type WHERE revision_id = %s",
        (head[4],),
    ).fetchone()
    expected_source, expected_target = endpoints if binding.direction == "forward" else endpoints[::-1]
    if binding.source_type_id != expected_source or binding.target_type_id != expected_target:
        raise GovernanceProblem("validation_error", "关系绑定两端类型与方向不一致")
    source_key = _live_kind(conn, scope, binding.source_key_id, "property")
    target_key = _live_kind(conn, scope, binding.target_key_id, "property")
    if source_key[3] != binding.source_type_id or target_key[3] != binding.target_type_id:
        raise GovernanceProblem("validation_error", "关系键必须属于对应两端对象")
    if source_key[2] != binding.source_property or target_key[2] != binding.target_primary_key:
        raise GovernanceProblem("validation_error", "关系键名必须与稳定属性一致")
    if binding.resolver_kind == "key":
        target_revision = live_object(conn, scope, binding.target_type_id)[3]
        exact = conn.execute(
            "SELECT exact_function_id FROM object_resolver WHERE revision_id = %s",
            (target_revision,),
        ).fetchone()
        if exact is None or exact[0] is None:
            raise GovernanceProblem("validation_error", "按键解析要求目标对象具备精确读解析器")
    if binding.resolver_kind == "function":
        registered = function_catalog(conn, scope).get(str(binding.function_id))
        if registered is None or registered.get("sideEffect") is not False:
            raise GovernanceProblem("validation_error", "关系绑定只能引用已登记只读 Function")
    if binding.resolver_kind == "projection":
        _live_kind(conn, scope, binding.projection_spec_id, "projection_spec")
    planned["elementId"] = str(link_id)
    planned["baseRevisionId"] = str(head[4])
    planned["linkTypeId"] = str(link_id)
    planned["direction"] = binding.direction
    planned["sourceTypeId"] = str(binding.source_type_id)
    planned["targetTypeId"] = str(binding.target_type_id)
    planned["sourceKeyId"] = str(binding.source_key_id)
    planned["targetKeyId"] = str(binding.target_key_id)
    planned["sourceProperty"] = binding.source_property
    planned["targetPrimaryKey"] = binding.target_primary_key
    planned["resolver"] = operation["resolver"]
    return planned


def _insert_data_binding(conn: Connection[TupleRow], revision: UUID, operation: dict) -> None:
    has_catalog = conn.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'data_binding' AND column_name = 'table_id'
        """
    ).fetchone()
    if has_catalog:
        conn.execute("""
            INSERT INTO data_binding (
              revision_id, target_kind, target_id, mode, system, path, freshness,
              deferred, deferred_reason, transform, projection_spec_id,
              table_id, snapshot_id, column_id, column_name
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            revision, operation["targetKind"], operation["targetId"], operation["mode"],
            operation["system"], operation["path"], Jsonb(operation["freshness"]),
            operation.get("deferred") or False, operation.get("deferredReason"),
            operation.get("transform"), operation.get("projectionSpecId"),
            operation.get("tableId"), operation.get("snapshotId"),
            operation.get("columnId"), operation.get("columnName"),
        ))
        return
    conn.execute("""
        INSERT INTO data_binding (
          revision_id, target_kind, target_id, mode, system, path, freshness,
          deferred, deferred_reason, transform, projection_spec_id
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """, (
        revision, operation["targetKind"], operation["targetId"], operation["mode"],
        operation["system"], operation["path"], Jsonb(operation["freshness"]),
        operation.get("deferred") or False, operation.get("deferredReason"),
        operation.get("transform"), operation.get("projectionSpecId"),
    ))


def _insert_element(conn: Connection[TupleRow], package_id: UUID, element_id: UUID, kind: str, local_name: str) -> None:
    conn.execute(
        "INSERT INTO element (id, package_id, kind, local_name) VALUES (%s, %s, %s, %s)",
        (element_id, package_id, kind, local_name),
    )


def apply_binding_change(conn: Connection[TupleRow], scope: DraftScope, operation: dict, insert_revision, put_head) -> list[dict]:
    package_id = conn.execute("SELECT package_id FROM draft WHERE id = %s", (scope.target.id,)).fetchone()[0]
    kind = operation["kind"]
    if kind == "create_function":
        element_id = UUID(operation["elementId"])
        _insert_element(conn, package_id, element_id, "function", operation["localName"])
        revision = insert_revision(conn, package_id, scope.target.id, element_id, operation["label"])
        conn.execute("""
            INSERT INTO function_def (
              revision_id, side_effect, timeout_ms, param_schema, result_schema, adapter, roles, bind_type_ids
            ) VALUES (%s, false, %s, %s, %s, %s, %s, %s)
        """, (
            revision, operation.get("timeoutMs") or 5000, Jsonb(operation["paramSchema"]),
            Jsonb(operation["resultSchema"]), operation["adapter"], operation.get("roles") or [],
            [UUID(item) for item in operation.get("bindTypeIds") or []],
        ))
        put_head(conn, scope.target.id, element_id, revision)
        return [{"elementId": str(element_id), "revisionId": str(revision), "kind": "function"}]
    if kind == "create_action":
        element_id = UUID(operation["elementId"])
        _insert_element(conn, package_id, element_id, "action", operation["localName"])
        revision = insert_revision(conn, package_id, scope.target.id, element_id, operation["label"])
        conn.execute("""
            INSERT INTO action_def (
              revision_id, risk, roles, param_schema, result_schema, rule_ids, adapter, bind_type_ids
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            revision, operation["risk"], operation.get("roles") or [], Jsonb(operation["paramSchema"]),
            Jsonb(operation["resultSchema"]), [UUID(item) for item in operation.get("ruleIds") or []],
            operation["adapter"], [UUID(item) for item in operation.get("bindTypeIds") or []],
        ))
        put_head(conn, scope.target.id, element_id, revision)
        return [{"elementId": str(element_id), "revisionId": str(revision), "kind": "action"}]
    if kind == "create_business_rule":
        element_id = UUID(operation["elementId"])
        _insert_element(conn, package_id, element_id, "business_rule", operation["localName"])
        revision = insert_revision(conn, package_id, scope.target.id, element_id, operation["label"])
        conn.execute("""
            INSERT INTO business_rule (revision_id, evaluator, input_map, reason_code, evidence_fields)
            VALUES (%s, %s, %s, %s, %s)
        """, (
            revision, operation["evaluator"], Jsonb(operation.get("inputMap") or {}),
            operation["reasonCode"], operation.get("evidenceFields") or [],
        ))
        put_head(conn, scope.target.id, element_id, revision)
        return [{"elementId": str(element_id), "revisionId": str(revision), "kind": "business_rule"}]
    if kind == "update_business_rule":
        element_id = UUID(operation["elementId"])
        head = live_head(conn, scope.target.id, element_id)
        revision = insert_revision(
            conn, package_id, scope.target.id, element_id, operation.get("label") or head[5], head[4],
            definition=head[6],
        )
        conn.execute("""
            INSERT INTO business_rule (revision_id, evaluator, input_map, reason_code, evidence_fields)
            VALUES (%s, %s, %s, %s, %s)
        """, (
            revision, operation["evaluator"], Jsonb(operation.get("inputMap") or {}),
            operation["reasonCode"], operation.get("evidenceFields") or [],
        ))
        updated = conn.execute("""
            UPDATE draft_element SET revision_id = %s
            WHERE draft_id = %s AND element_id = %s AND revision_id = %s
        """, (revision, scope.target.id, element_id, head[4]))
        if updated.rowcount != 1:
            raise GovernanceProblem("draft_conflict", "规则修订已变化，请重新预览")
        return [{"elementId": str(element_id), "revisionId": str(revision), "kind": "business_rule"}]
    if kind == "create_projection_spec":
        element_id = UUID(operation["elementId"])
        _insert_element(conn, package_id, element_id, "projection_spec", operation["localName"])
        revision = insert_revision(conn, package_id, scope.target.id, element_id, operation["label"])
        conn.execute("""
            INSERT INTO projection_spec (
              revision_id, object_type_id, source_system, source_adapter, filter_json, field_map, key_fields
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (
            revision, operation["objectTypeId"], operation["sourceSystem"], operation["sourceAdapter"],
            Jsonb(operation.get("filter") or {}), Jsonb(operation.get("fieldMap") or {}),
            operation.get("keyFields") or [],
        ))
        put_head(conn, scope.target.id, element_id, revision)
        return [{"elementId": str(element_id), "revisionId": str(revision), "kind": "projection_spec"}]
    if kind in {"create_data_binding", "put_data_binding"}:
        if operation.get("tableId"):
            from app.persistence.schema_catalog import require_current_column
            package_key = conn.execute(
                "SELECT p.package_key FROM draft d JOIN package p ON p.id = d.package_id WHERE d.id = %s",
                (scope.target.id,),
            ).fetchone()[0]
            require_current_column(
                conn, package_key, operation["tableId"], operation["snapshotId"], operation["columnId"],
            )
        if kind == "put_data_binding" and operation.get("baseRevisionId"):
            element_id = UUID(operation["elementId"])
            head = live_head(conn, scope.target.id, element_id)
            if str(head[4]) != str(operation["baseRevisionId"]):
                raise GovernanceProblem("draft_conflict", "绑定修订已变化，请重新预览")
            revision = insert_revision(conn, package_id, scope.target.id, element_id, operation["label"], head[4])
            _insert_data_binding(conn, revision, operation)
            updated = conn.execute("""
                UPDATE draft_element SET revision_id = %s
                WHERE draft_id = %s AND element_id = %s AND revision_id = %s
            """, (revision, scope.target.id, element_id, head[4]))
            if updated.rowcount != 1:
                raise GovernanceProblem("draft_conflict", "绑定修订已变化，请重新预览")
            return [{"elementId": str(element_id), "revisionId": str(revision), "kind": "data_binding"}]
        element_id = UUID(operation["elementId"])
        _insert_element(conn, package_id, element_id, "data_binding", operation["localName"])
        revision = insert_revision(conn, package_id, scope.target.id, element_id, operation["label"])
        _insert_data_binding(conn, revision, operation)
        put_head(conn, scope.target.id, element_id, revision)
        return [{"elementId": str(element_id), "revisionId": str(revision), "kind": "data_binding"}]
    if kind in QUERY_ROUTE_KINDS:
        return apply_query_route(conn, scope, package_id, operation, insert_revision, put_head)
    if kind == "create_scenario":
        element_id = UUID(operation["elementId"])
        _insert_element(conn, package_id, element_id, "scenario", operation["localName"])
        revision = uuid4()
        conn.execute("""
            INSERT INTO element_revision (id, package_id, draft_id, element_id, label, definition)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (revision, package_id, scope.target.id, element_id, operation["label"], operation.get("definition")))
        conn.execute("""
            INSERT INTO scenario (
              revision_id, roles, include_type_ids, include_property_ids, include_link_ids,
              include_function_ids, include_action_ids, include_rule_ids, include_knowledge_ref_ids,
              relation_paths, evidence_requirements
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            revision, operation.get("roles") or [],
            [UUID(item) for item in operation.get("includeTypeIds") or []],
            [UUID(item) for item in operation.get("includePropertyIds") or []],
            [UUID(item) for item in operation.get("includeLinkIds") or []],
            [UUID(item) for item in operation.get("includeFunctionIds") or []],
            [UUID(item) for item in operation.get("includeActionIds") or []],
            [UUID(item) for item in operation.get("includeRuleIds") or []],
            [UUID(item) for item in operation.get("includeKnowledgeRefIds") or []],
            Jsonb(operation.get("relationPaths") or []),
            Jsonb(operation.get("evidenceRequirements") or {}),
        ))
        put_head(conn, scope.target.id, element_id, revision)
        return [{"elementId": str(element_id), "revisionId": str(revision), "kind": "scenario"}]
    if kind == "put_object_resolver":
        element_id = UUID(operation["elementId"])
        head = live_head(conn, scope.target.id, element_id)
        if str(head[4]) != str(operation["baseRevisionId"]):
            raise GovernanceProblem("draft_conflict", "对象修订已变化，请重新预览")
        current = conn.execute("""
            SELECT primary_key_prop_id, super_type_id, color_token, interfaces, access_mode, deferred_reason
            FROM object_type WHERE revision_id = %s
        """, (head[4],)).fetchone()
        revision = insert_revision(conn, package_id, scope.target.id, element_id, head[5], head[4])
        conn.execute("""
            INSERT INTO object_type (
              revision_id, primary_key_prop_id, super_type_id, color_token, interfaces, access_mode, deferred_reason
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (revision, *current))
        conn.execute("""
            INSERT INTO object_resolver (
              revision_id, exact_function_id, list_function_id, key_map, filter_map, page_map, result_map
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (
            revision, operation.get("exactFunctionId"), operation.get("listFunctionId"),
            Jsonb(operation.get("keyMap") or {}), Jsonb(operation.get("filterMap") or {}),
            Jsonb(operation.get("pageMap") or {}), Jsonb(operation.get("resultMap") or {}),
        ))
        updated = conn.execute("""
            UPDATE draft_element SET revision_id = %s
            WHERE draft_id = %s AND element_id = %s AND revision_id = %s
        """, (revision, scope.target.id, element_id, head[4]))
        if updated.rowcount != 1:
            raise GovernanceProblem("draft_conflict", "对象修订已变化，请重新预览")
        return [{"elementId": str(element_id), "revisionId": str(revision), "kind": "object_type"}]
    element_id = UUID(operation["elementId"])
    head = live_head(conn, scope.target.id, element_id)
    if str(head[4]) != str(operation["baseRevisionId"]):
        raise GovernanceProblem("draft_conflict", "关系修订已变化，请重新预览")
    current = conn.execute("""
        SELECT source_type_id, target_type_id, cardinality, directed, inverse_link_id, temporal_flag, deferred_reason
        FROM link_type WHERE revision_id = %s
    """, (head[4],)).fetchone()
    revision = insert_revision(conn, package_id, scope.target.id, element_id, head[5], head[4])
    conn.execute("""
        INSERT INTO link_type (
          revision_id, source_type_id, target_type_id, cardinality, directed,
          inverse_link_id, temporal_flag, deferred_reason
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    """, (revision, *current))
    resolver = operation["resolver"]
    conn.execute("""
        INSERT INTO relation_binding (
          revision_id, direction, resolver_kind, source_key_id, target_key_id, function_id,
          param_map, result_key, projection_spec_id, projection_source_key, projection_target_key, max_age_seconds
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """, (
        revision, operation["direction"], resolver["kind"], operation["sourceKeyId"], operation["targetKeyId"],
        resolver.get("functionId"), Jsonb(resolver.get("paramMap")) if resolver.get("paramMap") else None,
        resolver.get("resultKey"), resolver.get("projectionSpecId"), resolver.get("projectionSourceKey"),
        resolver.get("projectionTargetKey"), resolver.get("maxAgeSeconds"),
    ))
    updated = conn.execute("""
        UPDATE draft_element SET revision_id = %s
        WHERE draft_id = %s AND element_id = %s AND revision_id = %s
    """, (revision, scope.target.id, element_id, head[4]))
    if updated.rowcount != 1:
        raise GovernanceProblem("draft_conflict", "关系修订已变化，请重新预览")
    return [{"elementId": str(element_id), "revisionId": str(revision), "kind": "link_type"}]


def _table_ready(conn: Connection[TupleRow], name: str) -> bool:
    return conn.execute("SELECT to_regclass(%s)", (f"public.{name}",)).fetchone()[0] is not None


def copy_binding_payload(conn: Connection[TupleRow], kind: str, revision: UUID, source_revision: UUID) -> None:
    required = {
        "object_type": "object_resolver",
        "link_type": "relation_binding",
        "function": "function_def",
        "action": "action_def",
        "business_rule": "business_rule",
        "scenario": "scenario",
        "data_binding": "data_binding",
        "projection_spec": "projection_spec",
        "query_route": "query_route_def",
    }.get(kind)
    if required and not _table_ready(conn, required):
        return
    if kind == "object_type":
        conn.execute("""
            INSERT INTO object_resolver (
              revision_id, exact_function_id, list_function_id, key_map, filter_map, page_map, result_map
            ) SELECT %s, exact_function_id, list_function_id, key_map, filter_map, page_map, result_map
              FROM object_resolver WHERE revision_id = %s
        """, (revision, source_revision))
    elif kind == "link_type":
        conn.execute("""
            INSERT INTO relation_binding (
              revision_id, direction, resolver_kind, source_key_id, target_key_id, function_id,
              param_map, result_key, projection_spec_id, projection_source_key, projection_target_key, max_age_seconds
            ) SELECT %s, direction, resolver_kind, source_key_id, target_key_id, function_id,
                     param_map, result_key, projection_spec_id, projection_source_key, projection_target_key, max_age_seconds
              FROM relation_binding WHERE revision_id = %s
        """, (revision, source_revision))
    elif kind == "function":
        conn.execute("""
            INSERT INTO function_def (
              revision_id, side_effect, timeout_ms, param_schema, result_schema, adapter,
              roles, scope_policy, bind_type_ids, rule_ids
            ) SELECT %s, side_effect, timeout_ms, param_schema, result_schema, adapter,
                     roles, scope_policy, bind_type_ids, rule_ids
              FROM function_def WHERE revision_id = %s
        """, (revision, source_revision))
    elif kind == "action":
        conn.execute("""
            INSERT INTO action_def (
              revision_id, risk, roles, scope_policy, param_schema, result_schema, preconditions,
              rule_ids, adapter, idempotent, confirm_required, bind_type_ids
            ) SELECT %s, risk, roles, scope_policy, param_schema, result_schema, preconditions,
                     rule_ids, adapter, idempotent, confirm_required, bind_type_ids
              FROM action_def WHERE revision_id = %s
        """, (revision, source_revision))
    elif kind == "business_rule":
        conn.execute("""
            INSERT INTO business_rule (revision_id, evaluator, input_map, reason_code, evidence_fields)
            SELECT %s, evaluator, input_map, reason_code, evidence_fields
              FROM business_rule WHERE revision_id = %s
        """, (revision, source_revision))
    elif kind == "scenario":
        conn.execute("""
            INSERT INTO scenario (
              revision_id, roles, include_type_ids, include_property_ids, include_link_ids,
              include_function_ids, include_action_ids, include_rule_ids, include_knowledge_ref_ids,
              relation_paths, evidence_requirements
            ) SELECT %s, roles, include_type_ids, include_property_ids, include_link_ids,
                     include_function_ids, include_action_ids, include_rule_ids, include_knowledge_ref_ids,
                     relation_paths, evidence_requirements
              FROM scenario WHERE revision_id = %s
        """, (revision, source_revision))
    elif kind == "data_binding":
        has_catalog = conn.execute(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'data_binding' AND column_name = 'table_id'
            """
        ).fetchone()
        if has_catalog:
            conn.execute("""
                INSERT INTO data_binding (
                  revision_id, target_kind, target_id, mode, system, path, freshness,
                  deferred, deferred_reason, transform, projection_spec_id,
                  table_id, snapshot_id, column_id, column_name
                ) SELECT %s, target_kind, target_id, mode, system, path, freshness,
                         deferred, deferred_reason, transform, projection_spec_id,
                         table_id, snapshot_id, column_id, column_name
                  FROM data_binding WHERE revision_id = %s
            """, (revision, source_revision))
        else:
            conn.execute("""
                INSERT INTO data_binding (
                  revision_id, target_kind, target_id, mode, system, path, freshness,
                  deferred, deferred_reason, transform, projection_spec_id
                ) SELECT %s, target_kind, target_id, mode, system, path, freshness,
                         deferred, deferred_reason, transform, projection_spec_id
                  FROM data_binding WHERE revision_id = %s
            """, (revision, source_revision))
    elif kind == "query_route":
        conn.execute("""
            INSERT INTO query_route_def (revision_id, scope, object_type_id, channel)
            SELECT %s, scope, object_type_id, channel FROM query_route_def WHERE revision_id = %s
        """, (revision, source_revision))
    elif kind == "projection_spec":
        conn.execute("""
            INSERT INTO projection_spec (
              revision_id, object_type_id, source_system, source_adapter, filter_json, field_map,
              key_fields, text_fields, payload_fields, sync_cron, on_delete
            ) SELECT %s, object_type_id, source_system, source_adapter, filter_json, field_map,
                     key_fields, text_fields, payload_fields, sync_cron, on_delete
              FROM projection_spec WHERE revision_id = %s
        """, (revision, source_revision))
