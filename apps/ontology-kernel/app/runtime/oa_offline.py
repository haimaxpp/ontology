"""Offline OA sample runtime. Not an online release-set member."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.adapters.sample.catalog import SAMPLE_CATALOG
from app.identity import IdentityPrincipal
from app.model.draft_changes import GovernanceProblem
from app.model.sample_walk import walk_declared_path
from app.runtime.authorized import EVIDENCE
from app.runtime.context import reject_forged_fields, require_runtime_reader

OA_TOOLS = ("query_object", "traverse_graph", "get_evidence")


class OfflineOaRuntime:
    def __init__(self, principal: IdentityPrincipal) -> None:
        self.principal = principal

    def invoke(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        require_runtime_reader(self.principal)
        reject_forged_fields(body)
        if str(body.get("packageKey") or "") != "oa":
            raise GovernanceProblem("validation_error", "离线 OA 样例只接受 packageKey=oa")
        if not ({"ont_engineer", "itsm_ops", "authenticated_employee"} & self.principal.roles):
            raise GovernanceProblem("not_authorized", "当前主体没有 OA 离线样例读权限")
        params = body.get("params") if isinstance(body.get("params"), dict) else {
            key: value for key, value in body.items()
            if key not in {"packageKey", "scenarioKey", "params", "releaseSetId"}
        }
        trace_id = str(uuid4())
        if name == "query_object":
            return self._query(params, trace_id)
        if name in {"traverse_graph", "traverse"}:
            return self._traverse(params, trace_id)
        if name == "get_evidence":
            return self._evidence(params, trace_id)
        raise GovernanceProblem("not_found", "离线 OA 样例不新增工具名")

    def _query(self, params: dict[str, Any], trace_id: str) -> dict[str, Any]:
        has_type = params.get("type") and params.get("id")
        has_function = params.get("function")
        if bool(has_type) == bool(has_function):
            raise GovernanceProblem("validation_error", "query_object 必须在 type+id 与 function+params 中二选一")
        if has_function:
            if str(params["function"]) != "get_leave_request":
                raise GovernanceProblem("not_found", "离线 OA 未登记该 Function")
            nested = params.get("params") if isinstance(params.get("params"), dict) else {}
            leave_no = str(nested.get("leaveNo") or nested.get("id") or "")
        else:
            if str(params["type"]) != "LeaveRequest":
                raise GovernanceProblem("not_found", "离线 OA 只解析 LeaveRequest")
            leave_no = str(params["id"])
        if not leave_no:
            raise GovernanceProblem("validation_error", "精确读必须提供业务键")
        record = SAMPLE_CATALOG.records.get("LeaveRequest", {}).get(leave_no)
        payload = {
            "found": record is not None,
            "type": "LeaveRequest",
            "id": leave_no,
            "record": dict(record) if record else None,
            "environment": "sample",
            "source": "oa.sample",
            "collectedAt": datetime.now(UTC).isoformat(),
        }
        return self._store(trace_id, "query_object", payload)

    def _traverse(self, params: dict[str, Any], trace_id: str) -> dict[str, Any]:
        relations = params.get("relations") or []
        names = [item["localName"] if isinstance(item, dict) else str(item) for item in relations]
        if names != ["applicant", "worksIn"]:
            raise GovernanceProblem("not_authorized", "离线 OA 场景未声明该遍历路径")
        start_id = str(params.get("startId") or "")
        walked = walk_declared_path(
            SAMPLE_CATALOG,
            start_type="LeaveRequest",
            start_key=start_id,
            path=(("applicant", "forward"), ("worksIn", "forward")),
            environment="sample",
            caller_roles=("itsm_ops",),
        )
        walked["environment"] = "sample"
        walked["traceId"] = trace_id
        return self._store(trace_id, "traverse_graph", walked)

    def _evidence(self, params: dict[str, Any], trace_id: str) -> dict[str, Any]:
        lookup = str(params.get("evidenceId") or (f"trace:{params.get('traceId')}" if params.get("traceId") else ""))
        stored = EVIDENCE.get(lookup)
        if stored is None or stored.get("packageKey") != "oa":
            raise GovernanceProblem("not_found", "证据不存在或不属于 OA 离线样例")
        if stored.get("actorId") != self.principal.actor_id:
            raise GovernanceProblem("not_authorized", "不能借证据引用读取其他主体的明细")
        return self._envelope(trace_id, stored)

    def _store(self, trace_id: str, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        evidence_id = f"ev-{trace_id}"
        stored = {
            **payload,
            "evidenceId": evidence_id,
            "traceId": trace_id,
            "actorId": self.principal.actor_id,
            "packageKey": "oa",
            "capability": capability,
            "environment": "sample",
        }
        EVIDENCE[evidence_id] = stored
        EVIDENCE[f"trace:{trace_id}"] = stored
        payload = {**payload, "evidenceId": evidence_id}
        return self._envelope(trace_id, payload)

    def _envelope(self, trace_id: str, data: dict[str, Any]) -> dict[str, Any]:
        return {
            "data": data,
            "meta": {
                "traceId": data.get("traceId") or trace_id,
                "packageKey": "oa",
                "environment": "sample",
                "onlineMember": False,
            },
        }
