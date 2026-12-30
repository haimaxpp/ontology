"""Authorized sample reads over the active release set. Live ITSM is out of scope."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from app.adapters.middle_platform.read_only import MAX_ROWS, SAMPLE_SQL
from app.adapters.middle_platform.read_plan import IncidentReadPlan, compile_incident_plan
from app.adapters.sample.catalog import SAMPLE_API, SAMPLE_CATALOG, sample_incident_rows
from app.governance import ConnectionFactory, _transaction
from app.identity import IdentityPrincipal
from app.model.draft_changes import GovernanceProblem
from app.model.incident_fields import ASSIGNEE_KEYS, REPORTER_KEYS
from psycopg.types.json import Jsonb

from app.projections.embedder import Embedder, UnavailableEmbedder
from app.projections.filters import classify_ticket_query, is_exact_ticket, is_incomplete_ticket
from app.projections.search import knowledge_evidence, search_sample
from app.runtime.context import RequestContext, new_trace_id, reject_forged_fields, require_runtime_reader
from app.runtime.graph_paths import MAX_LINK_TARGETS, DirectedLink, Neighbors, Visit, build_graph, declared_paths, key_binding
from app.runtime.list_cursor import make_cursor, read_cursor
from app.runtime.read_permissions import project_fields, relation_key_value, require_reader, require_type
from app.runtime.read_routing import resolve_query_route, type_id_for
from app.runtime.registry import load_active_registry, require_function, require_scenario

SampleFault = Literal["api", "sql"]
EVIDENCE: dict[str, dict[str, Any]] = {}


class AuthorizedRuntime:
    def __init__(
        self, connect: ConnectionFactory, principal: IdentityPrincipal, embedder: Embedder | None = None,
        *, sample_fault: SampleFault | None = None,
    ) -> None:
        self.connect = connect
        self.principal = principal
        self.embedder = embedder or UnavailableEmbedder()
        self.sample_fault = sample_fault

    def _require_sample_read_available(self, channel: str) -> None:
        # Request-scoped rehearsal only; never select or mutate a data route.
        if self.sample_fault == channel:
            source = "中台只读 SQL" if channel == "sql" else "业务 API"
            raise GovernanceProblem("adapter_error", f"模拟{source} 拒绝，未改走其他渠道")

    def object_types(self, package_key: str, scenario_key: str) -> dict[str, Any]:
        require_runtime_reader(self.principal)
        with _transaction(self.connect) as conn:
            registry = load_active_registry(conn)
        scenario = require_scenario(registry, scenario_key, self.principal.roles)
        included = {str(item) for item in scenario.get("includeTypeIds") or []}
        items = []
        for type_id, item in registry["types"].items():
            if type_id not in included:
                continue
            read_modes = []
            for mode in ("exact", "list"):
                try:
                    require_reader(registry, scenario, item, self.principal.roles, mode)
                except GovernanceProblem as problem:
                    if problem.code not in {"not_found", "not_authorized"}:
                        raise
                else:
                    read_modes.append(mode)
            channel = resolve_query_route(registry, type_id, item["packageKey"]) if read_modes else "none"
            items.append({
                "packageKey": item.get("packageKey"),
                "typeId": type_id,
                "localName": item.get("localName"),
                "label": item.get("label") or item.get("localName"),
                "primaryKey": item.get("primaryKey"),
                "channel": channel,
                "readModes": read_modes,
                "scenarios": [scenario_key],
            })
        items.sort(key=lambda row: (row["packageKey"] or "", row["localName"] or ""))
        if package_key:
            items = [row for row in items if row["packageKey"] in {package_key, "core"}]
        return {"releaseSetId": registry["releaseSetId"], "items": items}

    def request_preview(self, body: dict[str, Any]) -> dict[str, Any]:
        registry = self.authorize_scope(body)
        scenario = require_scenario(registry, str(body["scenarioKey"]), self.principal.roles)
        type_id = str(body.get("typeId") or "")
        if type_id not in (scenario.get("includeTypeIds") or []):
            raise GovernanceProblem("not_authorized", "对象不在当前场景的可预览范围内")
        item = require_type(registry, scenario, type_id)
        mode = body.get("mode", "exact")
        if mode not in ("exact", "list"):
            raise GovernanceProblem("validation_error", "请求预览只接受精确查询或列表查询")
        require_reader(registry, scenario, item, self.principal.roles, mode)
        channel = resolve_query_route(registry, item["elementId"], item["packageKey"])
        statement = None
        display_limited = False
        if channel == "sql":
            mine = "itsm_ops" not in self.principal.roles
            if mine and ("itsm_user" not in self.principal.roles or not self.principal.employee_code):
                raise GovernanceProblem("not_authorized", "身份条件不能下推到只读 SQL")
            plan = self._sql_plan(registry, item)
            template = plan.statement(mode=mode, mine=mine)
            # Omit the entire statement if its SELECT, joins or predicates would describe hidden bindings.
            plan_fields = dict.fromkeys(col.field for col in plan.columns)
            visible = project_fields(registry, scenario, item, plan_fields, channel="sql")
            display_limited = plan_fields.keys() != visible.keys()
            statement = None if display_limited else template
        summary = f"按已上线的 {channel} 通道读取 {item['localName']}；预览不会执行请求。"
        if display_limited:
            summary += "当前场景不展示完整物理模板。"
        return {
            "scope": "live", "mode": mode, "channel": channel, "releaseSetId": registry["releaseSetId"],
            "summary": summary, "statementTemplate": statement,
        }

    def instance_lists(self, body: dict[str, Any]) -> dict[str, Any]:
        registry = self.authorize_scope(body)
        scenario = require_scenario(registry, str(body["scenarioKey"]), self.principal.roles)
        item = require_type(registry, scenario, str(body.get("typeId") or ""))
        if body.get("packageKey") != item["packageKey"]:
            raise GovernanceProblem("validation_error", "packageKey 与列表对象不一致")
        require_reader(registry, scenario, item, self.principal.roles, "list")
        limit = body.get("limit", 20)
        if type(limit) is not int or not 1 <= limit <= MAX_ROWS:
            raise GovernanceProblem("validation_error", "列表行数超出上限")
        ctx = RequestContext(
            self.principal, UUID(registry["releaseSetId"]), registry["pointerVersion"],
            str(body["scenarioKey"]), item["packageKey"], new_trace_id(),
        )
        scope = "ops" if "itsm_ops" in self.principal.roles else "mine"
        channel = resolve_query_route(registry, item["elementId"], item["packageKey"])
        with self._audit_read_failure(ctx, "query_incidents", item["localName"], channel):
            after = read_cursor(ctx, item["elementId"], scope, body.get("cursor"))
            listed = self._query_incidents(registry, ctx, {"scope": scope, "limit": limit}, after=after, paged=True)
        rows = listed["data"]["items"]
        next_cursor = (
            make_cursor(ctx, item["elementId"], scope, rows[-1][item["primaryKey"]])
            if listed["data"]["hasMore"] else None
        )
        channel = listed["data"]["channel"]
        payload = {
            "releaseSetId": registry["releaseSetId"],
            "traceId": ctx.trace_id,
            "channel": channel,
            "items": [{
                "id": row[item["primaryKey"]], "title": row.get("summary"), "status": row.get("status"),
                "fields": {key: value for key, value in row.items() if value is not None},
            } for row in rows],
            "nextCursor": next_cursor,
        }
        if listed["data"].get("asOf"):
            payload["asOf"] = listed["data"]["asOf"]
        self._record_verification(ctx, f"list-{ctx.trace_id}", "query_incidents", "listed", {
            "type": item["localName"], "channel": channel, "scope": scope, "count": len(rows),
            **({"asOf": payload["asOf"]} if "asOf" in payload else {}),
        })
        return payload

    def instance_graph(self, body: dict[str, Any]) -> dict[str, Any]:
        registry = self.authorize_scope(body)
        hops = body.get("hops", 1)
        if type(hops) is not int or hops not in {1, 2}:
            raise GovernanceProblem("validation_error", "图谱跳数只接受 1 或 2")
        start = body.get("start") if isinstance(body.get("start"), dict) else {}
        scenario = require_scenario(registry, str(body["scenarioKey"]), self.principal.roles)
        item = require_type(registry, scenario, str(start.get("typeId") or ""))
        package = str(body.get("packageKey") or "")
        if package not in {item["packageKey"], scenario.get("packageKey")}:
            raise GovernanceProblem("validation_error", "packageKey 与图谱起点或场景不一致")
        ctx = RequestContext(
            self.principal, UUID(registry["releaseSetId"]), registry["pointerVersion"],
            str(body["scenarioKey"]), package, new_trace_id(),
        )
        root_channel = resolve_query_route(registry, item["elementId"], item["packageKey"])
        with self._audit_read_failure(ctx, "instance_graph", item["localName"], root_channel):
            root = self._graph_read(registry, scenario, ctx, item, str(start.get("id") or ""))
        graph = build_graph(
            registry, scenario, root, hops,
            lambda origin, hop: self._graph_neighbors(registry, scenario, ctx, origin, hop),
        )
        self._record_verification(ctx, f"ev-{ctx.trace_id}", "instance_graph", "partial" if graph["stops"] else "ok", {
            "objectId": root.key, "type": item["localName"], "channel": root.channel,
            "nodeCount": len(graph["nodes"]), "stopCodes": sorted({stop["code"] for stop in graph["stops"]}),
        })
        return {"releaseSetId": registry["releaseSetId"], "traceId": ctx.trace_id, **graph}

    def _graph_read(self, registry: dict, scenario: dict, ctx: RequestContext, item: dict, key: str) -> Visit:
        require_reader(registry, scenario, item, self.principal.roles)
        if not key or item["localName"] == "Incident" and is_incomplete_ticket(key):
            raise GovernanceProblem("validation_error", "图谱读取需要完整业务键")
        loaded = self._load_record(registry, ctx, item["localName"], key, type_id=item["elementId"])
        record = loaded["record"]
        if record is None:
            raise GovernanceProblem("not_found", "实例不存在")
        if item["localName"] == "Incident" and not self._can_see_incident(loaded.get("reporterCode")):
            raise GovernanceProblem("not_authorized", "当前主体看不到该故障单")
        return Visit(item, key, record, loaded["channel"], loaded.get("asOf"))

    def _graph_neighbors(
        self, registry: dict, scenario: dict, ctx: RequestContext, origin: Visit, hop: DirectedLink,
    ) -> Neighbors:
        target = require_type(registry, scenario, hop.target)
        require_reader(registry, scenario, target, self.principal.roles)
        if hop.direction == "reverse" and hop.name in {"assignedTo", "reportedBy", "worksIn"}:
            return self._reverse_neighbors(registry, scenario, ctx, origin, hop, target)
        binding = key_binding(registry, hop)
        field = binding["sourceProperty"]
        key = relation_key_value(registry, origin.type, origin.record, field, origin.channel)
        if not key or binding["targetPrimaryKey"] != target.get("primaryKey"):
            raise GovernanceProblem("missing_key", "缺少关系目标的稳定业务键")
        return Neighbors((self._graph_read(registry, scenario, ctx, target, str(key)),))

    def _reverse_neighbors(
        self, registry: dict, scenario: dict, ctx: RequestContext, origin: Visit, hop: DirectedLink, target: dict,
    ) -> Neighbors:
        binding = key_binding(registry, hop, inverted=True)
        is_employee_lookup = hop.name == "worksIn"
        resolver = require_reader(
            registry, scenario, target, self.principal.roles, "related" if is_employee_lookup else "list",
        )
        accepted_fields = {"assignedTo": ASSIGNEE_KEYS, "reportedBy": REPORTER_KEYS, "worksIn": ("orgCode",)}[hop.name]
        field = binding["sourceProperty"]
        value = origin.record.get(binding["targetPrimaryKey"])
        if not isinstance(value, str) or not value.strip() or field not in accepted_fields:
            raise GovernanceProblem("missing_key", "缺少反向关系的稳定业务键")
        if (resolver.get("filterMap") or {}).get(field) != accepted_fields[0]:
            raise GovernanceProblem("missing_key", "未发布反向关系所需的列表筛选映射")
        limit = MAX_LINK_TARGETS + 1
        if is_employee_lookup:
            if resolve_query_route(registry, target["elementId"], target["packageKey"]) != "api":
                raise GovernanceProblem("adapter_not_ready", "组织员工查询只登记了业务 API 通道")
            self._require_sample_read_available("api")
            keys = SAMPLE_API.list_employees_by_org(value, limit=limit)
        else:
            args = {"scope": "ops" if "itsm_ops" in self.principal.roles else "mine", "limit": limit}
            filters = {"assignee_key": value} if hop.name == "assignedTo" else {"reporter_key": value}
            rows = self._query_incidents(registry, ctx, args, **filters)["data"]["items"]
            keys = [row["ticketNo"] for row in rows]
        visits = self._read_reverse_targets(registry, scenario, ctx, target, keys, field, value)
        return Neighbors(tuple(visits), truncated=len(keys) > MAX_LINK_TARGETS)

    def _read_reverse_targets(
        self, registry: dict, scenario: dict, ctx: RequestContext, item: dict,
        keys: list[str], field: str, value: str,
    ) -> list[Visit]:
        neighbors = []
        for key in keys:
            try:
                candidate = self._graph_read(registry, scenario, ctx, item, key)
            except GovernanceProblem as problem:
                if problem.code not in {"not_authorized", "not_found"}:
                    raise
                continue
            if relation_key_value(registry, item, candidate.record, field, candidate.channel) == value:
                neighbors.append(candidate)
        return neighbors


    def authorize_scope(self, body: dict[str, Any]) -> dict[str, Any]:
        require_runtime_reader(self.principal)
        reject_forged_fields(body)
        scenario_key = str(body.get("scenarioKey") or "")
        if not scenario_key:
            raise GovernanceProblem("validation_error", "必须提供 packageKey 与 scenarioKey")
        with _transaction(self.connect) as conn:
            registry = load_active_registry(conn)
        require_scenario(registry, scenario_key, self.principal.roles)
        requested = body.get("releaseSetId")
        if requested and str(requested) != registry["releaseSetId"]:
            raise GovernanceProblem("release_changed", "调用集合与当前运行集合不一致")
        return registry

    def invoke(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        require_runtime_reader(self.principal)
        reject_forged_fields(body)
        package_key = str(body.get("packageKey") or "")
        scenario_key = str(body.get("scenarioKey") or "")
        params = body.get("params") if isinstance(body.get("params"), dict) else {
            key: value for key, value in body.items()
            if key not in {"packageKey", "scenarioKey", "params", "releaseSetId"}
        }
        if not package_key or not scenario_key:
            raise GovernanceProblem("validation_error", "必须提供 packageKey 与 scenarioKey")
        with _transaction(self.connect) as conn:
            registry = load_active_registry(conn)
        requested = body.get("releaseSetId")
        if requested and str(requested) != registry["releaseSetId"]:
            raise GovernanceProblem("release_changed", "调用集合与当前运行集合不一致")
        scenario = require_scenario(registry, scenario_key, self.principal.roles)
        ctx = RequestContext(
            self.principal, UUID(registry["releaseSetId"]), registry["pointerVersion"],
            scenario_key, package_key, new_trace_id(),
        )
        if name == "query_object":
            return self._query_object(registry, scenario, ctx, params)
        if name == "get_incident":
            self._require_named(registry, scenario, ctx, "itsm", "get_incident")
            return self._exact(registry, ctx, "Incident", str(params.get("ticketNo") or params.get("id") or ""))
        if name == "query_incidents":
            self._require_named(registry, scenario, ctx, "itsm", "query_incidents")
            return self._query_incidents(registry, ctx, params)
        if name == "get_employee":
            self._require_named(registry, scenario, ctx, "core", "get_employee")
            return self._exact(registry, ctx, "Employee", str(params.get("employeeCode") or params.get("id") or ""))
        if name == "get_organization":
            self._require_named(registry, scenario, ctx, "core", "get_organization")
            return self._exact(registry, ctx, "Organization", str(params.get("orgCode") or params.get("id") or ""))
        if name == "get_configuration_item":
            self._require_named(registry, scenario, ctx, "itsm", "get_configuration_item")
            return self._exact(registry, ctx, "ConfigurationItem", str(params.get("ciId") or params.get("id") or ""))
        if name in {"traverse_graph", "traverse"}:
            return self._traverse(registry, scenario, ctx, params)
        if name == "get_evidence":
            return self._evidence(registry, scenario, ctx, params)
        if name in {"find_similar_resolutions", "semantic_search", "search_ops"}:
            if ctx.package_key != "itsm":
                raise GovernanceProblem("validation_error", "packageKey 与检索范围不一致")
            text = str(params.get("text") or "")
            if is_incomplete_ticket(text):
                raise GovernanceProblem("validation_error", "请输入完整单号")
            if is_exact_ticket(text):
                self._require_named(registry, scenario, ctx, "itsm", "get_incident")
                return self._envelope(ctx, {
                    "route": "exact", "candidates": [], "hint": "use query_object",
                })
            self._require_search(registry, scenario, ctx)
            return self._similar(registry, ctx, text, int(params.get("topK") or 5))
        raise GovernanceProblem("not_found", "未知 Function")

    def _require_named(self, registry, scenario, ctx: RequestContext, owner: str, name: str) -> dict[str, Any]:
        if ctx.package_key != owner:
            raise GovernanceProblem("validation_error", "packageKey 与能力所属包不一致")
        return require_function(registry, scenario, owner, name, self.principal.roles)

    def _query_object(self, registry, scenario, ctx: RequestContext, params: dict[str, Any]) -> dict[str, Any]:
        has_type = params.get("type") and params.get("id")
        has_function = params.get("function")
        if bool(has_type) == bool(has_function):
            raise GovernanceProblem("validation_error", "query_object 必须在 type+id 与 function+params 中二选一")
        if has_function:
            nested = params.get("params") if isinstance(params.get("params"), dict) else {}
            function_name = str(params["function"])
            if function_name == "query_object":
                raise GovernanceProblem("validation_error", "query_object 不能递归调用自身")
            return self.invoke(function_name, {
                "packageKey": ctx.package_key, "scenarioKey": ctx.scenario_key, "params": nested,
                "releaseSetId": str(ctx.release_set_id),
            })
        return self._exact(registry, ctx, str(params["type"]), str(params["id"]))

    def _exact(self, registry: dict, ctx: RequestContext, type_name: str, object_id: str) -> dict[str, Any]:
        scenario = require_scenario(registry, ctx.scenario_key, self.principal.roles)
        item = require_type(registry, scenario, type_id_for(registry, ctx.package_key, type_name) or "")
        if item["packageKey"] != ctx.package_key:
            raise GovernanceProblem("not_found", "当前包未登记该对象类型")
        require_reader(registry, scenario, item, self.principal.roles)
        channel = resolve_query_route(registry, item["elementId"], item["packageKey"])
        evidence_id = f"ev-{ctx.trace_id}"
        capability = f"get_{type_name.lower()}"
        with self._audit_read_failure(ctx, capability, type_name, channel):
            if not object_id:
                raise GovernanceProblem("validation_error", "精确读必须提供业务键")
            if type_name == "Incident" and classify_ticket_query(object_id) == "incomplete":
                raise GovernanceProblem("validation_error", "请输入完整单号")
            loaded = self._load_record(registry, ctx, type_name, object_id, type_id=item["elementId"])
            record = loaded.get("record")
            if record is not None and type_name == "Incident" and not self._can_see_incident(loaded.get("reporterCode")):
                raise GovernanceProblem("not_authorized", "当前主体看不到该故障单")
        if record is None:
            self._record_verification(ctx, evidence_id, capability, "empty", {
                "type": type_name, "channel": channel, "code": "not_found",
            })
            miss = {"found": False, "id": object_id, "type": type_name, "channel": channel}
            if loaded.get("asOf"):
                miss["asOf"] = loaded["asOf"]
            return self._envelope(ctx, miss)
        payload = {
            "found": True,
            "type": type_name,
            "id": object_id,
            "record": project_fields(registry, scenario, item, record, channel=loaded["channel"]),
            "environment": "sample",
            "source": record.get("source"),
            "collectedAt": datetime.now(UTC).isoformat(),
            "evidenceId": evidence_id,
            "channel": loaded["channel"],
        }
        if loaded.get("asOf"):
            payload["asOf"] = loaded["asOf"]
        EVIDENCE[evidence_id] = {
            **payload, "releaseSetId": str(ctx.release_set_id), "actorId": ctx.principal.actor_id,
            "scenarioKey": ctx.scenario_key, "typeId": item["elementId"],
            "reporterCode": loaded.get("reporterCode") if type_name == "Incident" else None,
        }
        EVIDENCE[f"trace:{ctx.trace_id}"] = EVIDENCE[evidence_id]
        self._record_verification(ctx, evidence_id, capability, "found", {
            "objectId": object_id, "type": type_name, "channel": loaded["channel"],
        })
        return self._envelope(ctx, payload)

    def _query_incidents(
        self, registry: dict, ctx: RequestContext, params: dict[str, Any], *, assignee_key: str | None = None,
        reporter_key: str | None = None, after: str | None = None, paged: bool = False,
    ) -> dict[str, Any]:
        scope = str(params.get("scope") or "ops")
        if scope == "group":
            raise GovernanceProblem("not_authorized", "当前未证明组范围，拒绝 group 查询")
        if scope not in {"mine", "ops"}:
            raise GovernanceProblem("validation_error", "列表范围未登记")
        if scope == "ops" and "itsm_ops" not in self.principal.roles:
            raise GovernanceProblem("not_authorized", "列表查询必须使用已授权范围")
        if scope == "mine" and not self.principal.employee_code:
            raise GovernanceProblem("not_authorized", "未确认当前主体的本人查询范围")
        limit = params.get("limit", 20)
        if type(limit) is not int or not 1 <= limit <= MAX_ROWS:
            raise GovernanceProblem("validation_error", "列表行数超出上限")
        scenario = require_scenario(registry, ctx.scenario_key, self.principal.roles)
        type_id = type_id_for(registry, "itsm", "Incident")
        item = require_type(registry, scenario, type_id or "")
        resolver = require_reader(registry, scenario, item, self.principal.roles, "list")
        channel = resolve_query_route(registry, item["elementId"], item["packageKey"])
        fetch = limit + int(paged)
        if channel == "sql":
            plan = self._sql_plan(registry, item)
            self._require_sample_read_available(channel)
            records = SAMPLE_SQL.list_incidents({
                "limit": fetch, "scope": scope, "assigneeKey": assignee_key, "reporterKey": reporter_key,
                "afterKey": after,
                "identity": {"roles": list(self.principal.roles), "employeeCode": self.principal.employee_code},
            }, plan=plan)
        else:
            adapter = registry["functionsById"][resolver["listFunctionId"]].get("adapter")
            if adapter != "itsm.query_incidents":
                raise GovernanceProblem("adapter_not_ready", "故障单列表业务 API 适配器未登记")
            self._require_sample_read_available(channel)
            if SAMPLE_API.fail:
                raise GovernanceProblem("adapter_error", "业务 API 读取失败，未改走其他渠道")
            own_reporter = self.principal.employee_code if scope == "mine" else None
            records = sample_incident_rows(
                limit=fetch, reporter_code=own_reporter or reporter_key, assignee_code=assignee_key, after=after,
            ) if own_reporter is None or reporter_key in {None, own_reporter} else []
        items = [project_fields(registry, scenario, item, record, channel=channel) for record in records[:limit]]
        as_of = {"asOf": datetime.now(UTC).isoformat()} if channel == "sql" else {}
        continuation = {"hasMore": len(records) > limit} if paged else {}
        return self._envelope(ctx, {
            "items": items, "scope": scope, "environment": "sample", "channel": channel, **as_of, **continuation,
        })

    def _traverse(self, registry: dict, scenario: dict, ctx: RequestContext, params: dict[str, Any]) -> dict[str, Any]:
        path = self._select_path(registry, scenario, ctx, params)
        root_item = require_type(registry, scenario, path[0].source)
        start_key = str(params.get("startId") or "")
        try:
            current = self._graph_read(registry, scenario, ctx, root_item, start_key)
        except GovernanceProblem as problem:
            if problem.code != "not_found":
                raise
            channel = resolve_query_route(registry, root_item["elementId"], root_item["packageKey"])
            return self._envelope(ctx, {"status": "unresolved", "found": False, "hops": [], "channel": channel})
        steps = []
        channel, root_as_of = current.channel, current.as_of
        evidence_id = f"ev-{ctx.trace_id}"
        code = None
        for hop in path:
            try:
                targets = self._graph_neighbors(registry, scenario, ctx, current, hop)
            except GovernanceProblem as problem:
                code = problem.code
                break
            if targets.truncated or len(targets.visits) > 1:
                code = "ambiguous"
                break
            if not targets.visits:
                code = "not_found"
                break
            target = targets.visits[0]
            steps.append({
                "link": hop.name, "direction": hop.direction, "sourceKey": target.key,
                "targetKey": target.key, "source": target.record.get("source"),
                "collectedAt": datetime.now(UTC).isoformat(), "evidenceId": evidence_id,
                "traceId": ctx.trace_id, "environment": "sample", "resolverKind": "key",
                "channel": target.channel, **({"asOf": target.as_of} if target.as_of else {}),
            })
            current = target
        outcome = "unresolved" if code else "resolved"
        self._record_verification(ctx, evidence_id, "traverse_graph", outcome, {
            "objectId": start_key, "type": root_item["localName"], "hopCount": len(steps), "code": code,
        })
        return self._envelope(ctx, {
            "status": outcome, "readiness": "bound" if code else "verified",
            **({"code": code} if code else {}), "hops": steps, "channel": channel,
            **({"asOf": root_as_of} if root_as_of else {}),
            "environment": "sample", "traceId": ctx.trace_id,
        })

    def _select_path(
        self, registry: dict, scenario: dict, ctx: RequestContext, params: dict[str, Any],
    ) -> tuple[DirectedLink, ...]:
        relations = params.get("relations")
        max_hops = params.get("maxHops", 3)
        if type(max_hops) is not int or not isinstance(relations, list) or not 1 <= len(relations) <= min(3, max_hops):
            raise GovernanceProblem("validation_error", "遍历路径必须为 1 到 3 跳")
        if ctx.package_key != scenario.get("packageKey"):
            raise GovernanceProblem("validation_error", "packageKey 与场景不一致")
        requested = tuple(
            (item.get("localName"), item.get("direction", "forward")) if isinstance(item, dict) else (item, "forward")
            for item in relations
        )
        start_type = str(params.get("startType") or "Incident")
        paths = [
            path for path in declared_paths(registry, scenario)
            if tuple((hop.name, hop.direction) for hop in path) == requested
            and registry["types"].get(path[0].source, {}).get("localName") == start_type
        ]
        if len(paths) != 1:
            raise GovernanceProblem("not_authorized", "场景未声明唯一的匹配遍历路径")
        return paths[0]

    def _evidence(self, registry, scenario, ctx: RequestContext, params: dict[str, Any]) -> dict[str, Any]:
        keys = [key for key in ("evidenceId", "ticketNo", "knowledgeId", "traceId") if params.get(key)]
        if len(keys) != 1:
            raise GovernanceProblem("validation_error", "证据查询必须且只能提供一个定位键")
        if params.get("knowledgeId"):
            payload = knowledge_evidence(self.principal, str(params["knowledgeId"]))
            evidence_id = f"ev-{ctx.trace_id}"
            stored = {
                **payload, "evidenceId": evidence_id, "type": "Knowledge",
                "releaseSetId": str(ctx.release_set_id), "actorId": ctx.principal.actor_id,
                "collectedAt": datetime.now(UTC).isoformat(),
            }
            EVIDENCE[evidence_id] = stored
            EVIDENCE[f"trace:{ctx.trace_id}"] = stored
            self._record_verification(ctx, evidence_id, "get_evidence", "ok", {
                "objectId": str(params["knowledgeId"]), "type": "Knowledge",
            })
            return self._envelope(ctx, stored)
        if params.get("ticketNo"):
            self._require_named(registry, scenario, ctx, "itsm", "get_incident")
            exact = self._exact(registry, ctx, "Incident", str(params["ticketNo"]))
            return exact
        lookup = str(params.get("evidenceId") or f"trace:{params.get('traceId')}")
        stored = EVIDENCE.get(lookup)
        if stored is None or stored.get("releaseSetId") != str(ctx.release_set_id):
            raise GovernanceProblem("not_found", "证据不存在或不属于当前集合")
        if stored.get("actorId") != self.principal.actor_id:
            raise GovernanceProblem("not_authorized", "不能借证据引用读取其他主体的明细")
        type_name = str(stored.get("type") or "")
        if type_name == "Knowledge":
            knowledge_evidence(self.principal, str(stored.get("knowledgeId") or ""))
            return self._envelope(ctx, {
                "evidenceId": stored["evidenceId"],
                "source": stored.get("source"),
                "collectedAt": stored.get("collectedAt"),
                "environment": "sample",
                "record": stored,
            })
        if stored.get("typeId"):
            item = require_type(registry, scenario, stored["typeId"])
            if stored.get("scenarioKey") != ctx.scenario_key or item["packageKey"] != ctx.package_key:
                raise GovernanceProblem("not_authorized", "证据不在当前场景及包的可读范围内")
            require_reader(registry, scenario, item, self.principal.roles)
        if type_name == "Incident" and not self._can_see_incident(stored.get("reporterCode")):
            raise GovernanceProblem("not_authorized", "当前主体看不到该证据")
        return self._envelope(ctx, {
            "evidenceId": stored["evidenceId"],
            "source": stored.get("source"),
            "collectedAt": stored.get("collectedAt"),
            "environment": "sample",
            "record": stored.get("record"),
        })

    def _require_search(self, registry, scenario, ctx: RequestContext) -> None:
        if ctx.package_key != "itsm":
            raise GovernanceProblem("validation_error", "packageKey 与检索范围不一致")
        if "itsm.find_similar_resolutions" in registry["functions"]:
            require_function(registry, scenario, "itsm", "find_similar_resolutions", self.principal.roles)
            return
        if "itsm.search_ops" in registry["functions"]:
            require_function(registry, scenario, "itsm", "search_ops", self.principal.roles)
            return
        raise GovernanceProblem("not_found", "当前集合未登记检索能力")

    def _similar(self, registry, ctx: RequestContext, text: str, top_k: int) -> dict[str, Any]:
        with _transaction(self.connect) as conn:
            payload = search_sample(
                conn, registry, ctx, self.principal, self.embedder, text, max(1, min(top_k, 10)),
            )
        evidence_id = f"ev-{ctx.trace_id}"
        stored = {
            **payload, "evidenceId": evidence_id, "type": "Search",
            "releaseSetId": str(ctx.release_set_id), "actorId": ctx.principal.actor_id,
            "collectedAt": datetime.now(UTC).isoformat(), "source": "itsm.sample",
        }
        EVIDENCE[evidence_id] = stored
        EVIDENCE[f"trace:{ctx.trace_id}"] = stored
        payload["evidenceId"] = evidence_id
        self._record_verification(ctx, evidence_id, "semantic_search", "ok", {
            "objectId": None, "candidateCount": len(payload.get("candidates") or []),
        })
        return self._envelope(ctx, payload)

    @contextmanager
    def _audit_read_failure(self, ctx: RequestContext, capability: str, type_name: str, channel: str) -> Iterator[None]:
        try:
            yield
        except GovernanceProblem as problem:
            self._record_verification(ctx, f"ev-{ctx.trace_id}", capability, "failed", {
                "type": type_name, "channel": channel, "code": problem.code,
            })
            raise GovernanceProblem(problem.code, str(problem), etag=problem.etag, trace_id=ctx.trace_id) from problem

    def _record_verification(
        self, ctx: RequestContext, evidence_id: str, capability: str, outcome: str, detail: dict[str, Any],
    ) -> None:
        try:
            with _transaction(self.connect) as conn:
                if conn.execute("SELECT to_regclass('public.verification_run')").fetchone()[0] is None:
                    raise GovernanceProblem("dependency_unavailable", "只读证据未能写入审计")
                conn.execute("""
                    INSERT INTO verification_run (
                      trace_id, evidence_id, actor_id, release_set_id, scenario_key, package_key,
                      capability, environment, outcome, detail
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'sample', %s, %s)
                """, (
                    ctx.trace_id, evidence_id, ctx.principal.actor_id, ctx.release_set_id,
                    ctx.scenario_key, ctx.package_key, capability, outcome, Jsonb(detail),
                ))
        except GovernanceProblem:
            raise
        except Exception as error:
            raise GovernanceProblem("dependency_unavailable", "只读证据未能写入审计") from error

    def _load_record(
        self, registry: dict, ctx: RequestContext, type_name: str, object_id: str, *, type_id: str | None = None,
    ) -> dict[str, Any]:
        type_id = type_id or type_id_for(registry, ctx.package_key, type_name)
        if type_id is None:
            raise GovernanceProblem("not_found", "当前集合未登记该对象类型")
        item = registry["types"][type_id]
        channel = resolve_query_route(registry, type_id, item["packageKey"])
        if channel == "sql":
            plan = self._sql_plan(registry, item)
            self._require_sample_read_available(channel)
            result = SAMPLE_SQL.execute({
                "objectType": type_name,
                "ticketNo": object_id,
                "typeCode": "GZ" if type_name == "Incident" else "",
                "identity": {"roles": list(self.principal.roles), "employeeCode": self.principal.employee_code},
            }, plan=plan)
            if not result.get("found"):
                return {"record": None, "channel": "sql", "asOf": result.get("asOf")}
            record = {key: value for key, value in result.items() if key not in {"found", "channel", "asOf", "statement", "params"}}
            reporter_column = plan.reporter_column
            return {
                "record": record, "channel": "sql", "asOf": result.get("asOf"),
                "reporterCode": record.get(reporter_column.field) if reporter_column else None,
            }
        self._require_sample_read_available(channel)
        if SAMPLE_API.fail:
            raise GovernanceProblem("adapter_error", "业务 API 读取失败，未改走其他渠道")
        record = SAMPLE_CATALOG.records.get(type_name, {}).get(object_id)
        return {
            "record": dict(record) if record else None, "channel": "api",
            "reporterCode": record.get(REPORTER_KEYS[0]) if record and type_name == "Incident" else None,
        }

    def _sql_plan(self, registry: dict, item: dict) -> IncidentReadPlan:
        from app.persistence.schema_catalog import require_compatible_published_columns

        package = item["packageKey"]
        bindings = [
            binding for binding in registry.get("dataBindings", [])
            if binding.get("ownerTypeId") == item["elementId"] and binding.get("packageKey") == package
            and binding.get("targetKind") == "property"
            and any(binding.get(key) for key in ("tableId", "columnId", "snapshotId", "columnName"))
        ]
        plan = compile_incident_plan({
            "objectTypes": [item], "dataBindings": bindings, "properties": registry["properties"].values(),
        }, item)
        with _transaction(self.connect) as conn:
            require_compatible_published_columns(conn, package, bindings)
        return plan

    def _can_see_incident(self, reporter_code: str | None) -> bool:
        if "itsm_ops" in self.principal.roles:
            return True
        employee_code = self.principal.employee_code
        return bool(employee_code and "itsm_user" in self.principal.roles and reporter_code == employee_code)

    def _envelope(self, ctx: RequestContext, data: dict[str, Any]) -> dict[str, Any]:
        return {
            "data": data,
            "meta": {
                "traceId": ctx.trace_id,
                "releaseSetId": str(ctx.release_set_id),
                "pointerVersion": ctx.pointer_version,
                "scenarioKey": ctx.scenario_key,
                "packageKey": ctx.package_key,
                "environment": "sample",
                "channel": data.get("channel") or "api",
            },
        }
