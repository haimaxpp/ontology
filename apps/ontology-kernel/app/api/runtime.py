"""Authorized runtime reads. Production identity and database stay fail-closed."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Path, Query, Request

from app.api.deps import get_embedder, get_governance_connection, get_identity_connection
from app.projections.embedder import Embedder
from app.api.governance import GovernanceRoute
from app.api.identity import principal_from_request
from app.governance import ConnectionFactory, _transaction
from app.identity import IdentityPrincipal
from app.model.draft_changes import GovernanceProblem
from app.runtime.actions import ActionRuntime
from app.runtime.authorized import AuthorizedRuntime, SampleFault
from app.runtime.context import new_trace_id, reject_forged_fields, require_runtime_reader
from app.runtime.registry import load_active_registry
from app.runtime.scope import catalog_payload, context_pack_payload, pick_scenario

router = APIRouter(prefix="/api/v1", tags=["runtime"], route_class=GovernanceRoute)


def get_runtime_principal(
    request: Request,
    factory: Annotated[ConnectionFactory, Depends(get_identity_connection)],
) -> IdentityPrincipal:
    if not request.headers.get("Authorization"):
        raise GovernanceProblem("unauthenticated", "运行时需要可信登录身份")
    return principal_from_request(request, factory)


def runtime_for(
    principal: Annotated[IdentityPrincipal, Depends(get_runtime_principal)],
    factory: Annotated[ConnectionFactory, Depends(get_governance_connection)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
) -> AuthorizedRuntime:
    return AuthorizedRuntime(factory, principal, embedder)


def sample_query_runtime_for(
    runtime: Annotated[AuthorizedRuntime, Depends(runtime_for)],
    fault: Annotated[SampleFault | None, Header(alias="X-OntoCore-Sample-Fault")] = None,
) -> AuthorizedRuntime:
    if fault is None:
        return runtime
    return AuthorizedRuntime(runtime.connect, runtime.principal, runtime.embedder, sample_fault=fault)


SampleQueryRuntime = Annotated[AuthorizedRuntime, Depends(sample_query_runtime_for)]


def actions_for(
    principal: Annotated[IdentityPrincipal, Depends(get_runtime_principal)],
    factory: Annotated[ConnectionFactory, Depends(get_governance_connection)],
) -> ActionRuntime:
    return ActionRuntime(factory, principal)


@router.post("/runtime/functions/{name}/invoke")
def invoke_function(
    name: Annotated[str, Path()],
    body: dict[str, Any],
    runtime: Annotated[AuthorizedRuntime, Depends(runtime_for)],
) -> dict:
    return runtime.invoke(name, body)


@router.get("/runtime/object-types")
def object_types(
    runtime: Annotated[AuthorizedRuntime, Depends(runtime_for)],
    scenario_key: Annotated[str, Query(alias="scenarioKey")],
    package_key: Annotated[str, Query(alias="packageKey")] = "",
) -> dict:
    return runtime.object_types(package_key, scenario_key)


@router.post("/runtime/request-preview")
def request_preview(body: dict[str, Any], runtime: Annotated[AuthorizedRuntime, Depends(runtime_for)]) -> dict:
    return runtime.request_preview(body)


@router.post("/runtime/instance-lists")
def instance_lists(body: dict[str, Any], runtime: SampleQueryRuntime) -> dict:
    return runtime.instance_lists(body)


@router.post("/runtime/instance-graph")
def instance_graph(body: dict[str, Any], runtime: SampleQueryRuntime) -> dict:
    return runtime.instance_graph(body)


@router.post("/runtime/query-object")
def query_object(body: dict[str, Any], runtime: SampleQueryRuntime) -> dict:
    return runtime.invoke("query_object", body)


@router.post("/runtime/traverse")
def traverse(body: dict[str, Any], runtime: Annotated[AuthorizedRuntime, Depends(runtime_for)]) -> dict:
    params = body.get("params") if isinstance(body.get("params"), dict) else {
        key: value for key, value in body.items()
        if key not in {"packageKey", "scenarioKey", "params", "releaseSetId"}
    }
    return runtime.invoke("traverse_graph", {
        "packageKey": body.get("packageKey"),
        "scenarioKey": body.get("scenarioKey"),
        "releaseSetId": body.get("releaseSetId"),
        "params": params,
    })


@router.post("/runtime/evidence")
def evidence(body: dict[str, Any], runtime: Annotated[AuthorizedRuntime, Depends(runtime_for)]) -> dict:
    params = body.get("params") if isinstance(body.get("params"), dict) else {
        key: value for key, value in body.items()
        if key not in {"packageKey", "scenarioKey", "params", "releaseSetId"}
    }
    return runtime.invoke("get_evidence", {
        "packageKey": body.get("packageKey"),
        "scenarioKey": body.get("scenarioKey"),
        "releaseSetId": body.get("releaseSetId"),
        "params": params,
    })


@router.get("/runtime/evidence/{traceId}")
def evidence_by_trace(
    trace_id: Annotated[str, Path(alias="traceId")],
    runtime: Annotated[AuthorizedRuntime, Depends(runtime_for)],
    scenario_key: Annotated[str, Query(alias="scenarioKey")],
    package_key: Annotated[str, Query(alias="packageKey")] = "itsm",
) -> dict:
    return runtime.invoke("get_evidence", {
        "packageKey": package_key,
        "scenarioKey": scenario_key,
        "params": {"traceId": trace_id},
    })


@router.post("/runtime/actions/{name}/preview")
def preview_action(
    name: Annotated[str, Path()],
    body: dict[str, Any],
    runtime: Annotated[ActionRuntime, Depends(actions_for)],
) -> dict:
    return runtime.preview(name, body)


@router.post("/runtime/actions/{name}/submit")
def submit_action(
    name: Annotated[str, Path()],
    body: dict[str, Any],
    runtime: Annotated[ActionRuntime, Depends(actions_for)],
) -> dict:
    return runtime.submit(name, body)


@router.get("/mcp/catalog")
def mcp_catalog(
    principal: Annotated[IdentityPrincipal, Depends(get_runtime_principal)],
    factory: Annotated[ConnectionFactory, Depends(get_governance_connection)],
    scenario_key: Annotated[str | None, Query(alias="scenarioKey")] = None,
) -> dict:
    require_runtime_reader(principal)
    with _transaction(factory) as conn:
        registry = load_active_registry(conn)
    scenario = pick_scenario(registry, scenario_key, principal.roles)
    return catalog_payload(registry, scenario, principal)


@router.post("/context-packs")
def context_pack(
    body: dict[str, Any],
    principal: Annotated[IdentityPrincipal, Depends(get_runtime_principal)],
    factory: Annotated[ConnectionFactory, Depends(get_governance_connection)],
) -> dict:
    require_runtime_reader(principal)
    reject_forged_fields(body)
    scenario_key = str(body.get("scenarioKey") or "")
    if not scenario_key:
        raise GovernanceProblem("validation_error", "必须提供 scenarioKey")
    with _transaction(factory) as conn:
        registry = load_active_registry(conn)
    scenario = pick_scenario(registry, scenario_key, principal.roles)
    focus = body.get("objectFocus") if isinstance(body.get("objectFocus"), dict) else None
    return context_pack_payload(
        registry, scenario, principal, object_focus=focus, trace_id=new_trace_id(),
    )
