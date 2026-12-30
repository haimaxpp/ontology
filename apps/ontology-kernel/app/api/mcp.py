"""Streamable HTTP MCP endpoint sharing the authorized runtime."""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response

from app.api.runtime import actions_for, runtime_for
from app.runtime.actions import ActionRuntime
from app.api.governance import GovernanceRoute
from app.config import settings
from app.model.draft_changes import GovernanceProblem
from app.runtime.authorized import AuthorizedRuntime
from app.runtime.context import reject_forged_fields

router = APIRouter(tags=["mcp"], route_class=GovernanceRoute)

TOOL_SCHEMAS = {
    "query_object": {
        "type": "object",
        "required": ["scenarioKey", "packageKey"],
        "properties": {
            "scenarioKey": {"type": "string"},
            "packageKey": {"type": "string"},
            "type": {"type": "string"},
            "id": {"type": "string"},
            "function": {"type": "string"},
            "params": {"type": "object"},
            "releaseSetId": {"type": "string"},
        },
    },
    "traverse_graph": {
        "type": "object",
        "required": ["scenarioKey", "packageKey", "startId", "relations"],
        "properties": {
            "scenarioKey": {"type": "string"},
            "packageKey": {"type": "string"},
            "startType": {"type": "string"},
            "startId": {"type": "string"},
            "relations": {"type": "array"},
            "maxHops": {"type": "integer"},
            "releaseSetId": {"type": "string"},
        },
    },
    "semantic_search": {
        "type": "object",
        "required": ["scenarioKey", "packageKey", "text"],
        "properties": {
            "scenarioKey": {"type": "string"},
            "packageKey": {"type": "string"},
            "text": {"type": "string"},
            "topK": {"type": "integer"},
            "scope": {"type": "string"},
            "releaseSetId": {"type": "string"},
        },
    },
    "execute_action": {
        "type": "object",
        "required": ["scenarioKey", "packageKey", "action"],
        "properties": {
            "scenarioKey": {"type": "string"},
            "packageKey": {"type": "string"},
            "action": {"type": "string"},
            "mode": {"type": "string"},
            "params": {"type": "object"},
            "clientKey": {"type": "string"},
            "confirmToken": {"type": "string"},
        },
    },
    "get_evidence": {
        "type": "object",
        "required": ["scenarioKey", "packageKey"],
        "properties": {
            "scenarioKey": {"type": "string"},
            "packageKey": {"type": "string"},
            "evidenceId": {"type": "string"},
            "ticketNo": {"type": "string"},
            "knowledgeId": {"type": "string"},
            "traceId": {"type": "string"},
            "releaseSetId": {"type": "string"},
        },
    },
}


def _rpc_error(rpc_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": code, "message": message}}


def _rpc_result(rpc_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rpc_id, "result": result}


def _tool_error(problem: GovernanceProblem) -> dict[str, Any]:
    details = {"traceId": problem.trace_id} if problem.trace_id is not None else {}
    envelope = {"code": problem.code, "message": str(problem), "details": details}
    return {
        "isError": True,
        "content": [{"type": "text", "text": json.dumps(envelope, ensure_ascii=False)}],
        "structuredContent": envelope,
    }


def _tool_ok(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "isError": False,
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
        "structuredContent": payload,
    }


def _call_tool(
    runtime: AuthorizedRuntime, actions: ActionRuntime, name: str, arguments: dict[str, Any],
) -> dict[str, Any]:
    if name not in settings.mcp_tools:
        raise GovernanceProblem("not_found", "未知工具")
    reject_forged_fields(arguments)
    if name == "execute_action":
        action = str(arguments.get("action") or "")
        mode = str(arguments.get("mode") or "preview")
        body = {
            "packageKey": arguments.get("packageKey"),
            "scenarioKey": arguments.get("scenarioKey"),
            "params": arguments.get("params") if isinstance(arguments.get("params"), dict) else {},
            "clientKey": arguments.get("clientKey"),
            "releaseSetId": arguments.get("releaseSetId"),
            "confirmToken": arguments.get("confirmToken"),
        }
        return actions.submit(action, body) if mode == "submit" else actions.preview(action, body)
    params = dict(arguments)
    package_key = params.pop("packageKey", None)
    scenario_key = params.pop("scenarioKey", None)
    release_set_id = params.pop("releaseSetId", None)
    body: dict[str, Any] = {"packageKey": package_key, "scenarioKey": scenario_key, "params": params}
    if release_set_id:
        body["releaseSetId"] = release_set_id
    if name == "query_object":
        body["params"] = {
            key: arguments[key] for key in ("type", "id", "function", "params") if key in arguments
        }
        return runtime.invoke("query_object", body)
    if name == "traverse_graph":
        return runtime.invoke("traverse_graph", body)
    if name == "semantic_search":
        return runtime.invoke("semantic_search", body)
    return runtime.invoke("get_evidence", body)


@router.post("/mcp")
async def mcp_endpoint(
    request: Request,
    runtime: Annotated[AuthorizedRuntime, Depends(runtime_for)],
    actions: Annotated[ActionRuntime, Depends(actions_for)],
) -> Response:
    try:
        payload = await request.json()
    except Exception as exc:
        raise GovernanceProblem("validation_error", "MCP 请求必须是 JSON") from exc
    if not isinstance(payload, dict):
        return JSONResponse(_rpc_error(None, -32600, "无效请求"), status_code=400)
    method = payload.get("method")
    rpc_id = payload.get("id")
    if method == "notifications/initialized" or (method and str(method).startswith("notifications/")):
        return Response(status_code=202)
    if method == "initialize":
        version = str((payload.get("params") or {}).get("protocolVersion") or "2024-11-05")
        return JSONResponse(_rpc_result(rpc_id, {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "ontocore-kernel", "version": settings.release_id},
        }))
    if method == "tools/list":
        tools = [
            {
                "name": name,
                "description": name,
                "inputSchema": TOOL_SCHEMAS[name],
            }
            for name in settings.mcp_tools
        ]
        return JSONResponse(_rpc_result(rpc_id, {"tools": tools}))
    if method == "tools/call":
        params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
        name = str(params.get("name") or "")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            result = _call_tool(runtime, actions, name, arguments)
        except GovernanceProblem as problem:
            if problem.code == "unauthenticated":
                raise
            return JSONResponse(_rpc_result(rpc_id, _tool_error(problem)))
        if name == "execute_action":
            return JSONResponse(_rpc_result(rpc_id, _tool_ok(result)))
        return JSONResponse(_rpc_result(rpc_id, _tool_ok(result)))
    return JSONResponse(_rpc_error(rpc_id, -32601, "未知方法"))
