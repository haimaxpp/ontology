"""Authenticated modeling reads and layout writes over the current draft."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import get_governance_connection, get_identity_connection
from app.api.governance import ETag, GovernanceRoute, get_governance_principal
from app.governance import ConnectionFactory, DraftChanges
from app.model.draft_changes import GovernancePrincipal, GovernanceProblem
from app.modeling import DraftModels

router = APIRouter(prefix="/api/v1", tags=["modeling"], route_class=GovernanceRoute)
PackageKey = Annotated[str, Path(alias="packageKey", pattern=r"^[a-z][a-z0-9_]{0,31}$")]
Mode = Annotated[Literal["draft", "release"], Query()]


def _history_set(
    mode: Mode = "draft", release_set_id: Annotated[UUID | None, Query(alias="releaseSetId")] = None,
) -> UUID | None:
    if release_set_id is not None and mode != "release":
        raise GovernanceProblem("validation_error", "指定历史集合时必须使用只读发布模式")
    return release_set_id


HistorySet = Annotated[UUID | None, Depends(_history_set)]


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    x: float
    y: float


class LayoutNode(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: UUID
    position: Position


class LayoutBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    nodes: list[LayoutNode] = Field(min_length=1)
    viewport: dict[str, float] | None = None


class ObjectTypeBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    local_name: str = Field(alias="localName")
    label: str
    primary_key: str = Field(alias="primaryKey")
    interfaces: list[str] | None = None
    color_token: str | None = Field(default=None, alias="colorToken")


class ObjectPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    base_revision_id: UUID = Field(alias="baseRevisionId")
    label: str | None = None
    color_token: str | None = Field(default=None, alias="colorToken")
    interfaces: list[str] | None = None


class PropertyBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    local_name: str = Field(alias="localName")
    label: str
    data_type: str = Field(alias="dataType")
    required: bool = False
    enum_values: list[str] | None = Field(default=None, alias="enumValues")


class LinkTypeBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    local_name: str = Field(alias="localName")
    label: str
    source_type_id: UUID = Field(alias="sourceTypeId")
    target_type_id: UUID = Field(alias="targetTypeId")
    cardinality: Literal["1:1", "1:N", "N:1", "N:M"]


class InterfaceBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    local_name: str = Field(alias="localName")
    label: str
    required_props: list[str] = Field(default_factory=list, alias="requiredProps")
    required_links: list[str] = Field(default_factory=list, alias="requiredLinks")


class LooseBody(BaseModel):
    model_config = ConfigDict(extra="allow", frozen=True)


def _reader(
    principal: Annotated[GovernancePrincipal, Depends(get_governance_principal)],
    factory: Annotated[ConnectionFactory, Depends(get_governance_connection)],
) -> DraftModels:
    return DraftModels(factory, principal)


def _writer(
    principal: Annotated[GovernancePrincipal, Depends(get_governance_principal)],
    factory: Annotated[ConnectionFactory, Depends(get_governance_connection)],
) -> DraftChanges:
    principal.require_engineer()
    return DraftChanges(factory, principal)


def _headers(response: Response, etag: int) -> None:
    response.headers["ETag"] = f'"{etag}"'
    response.headers["Cache-Control"] = "no-store"


@router.get("/spaces")
def list_spaces(response: Response, models: Annotated[DraftModels, Depends(_reader)]) -> dict:
    payload = models.spaces()
    response.headers["Cache-Control"] = "no-store"
    return payload


@router.get("/packages/{packageKey}/working-copy")
def working_copy(
    package_key: PackageKey, response: Response,
    models: Annotated[DraftModels, Depends(_reader)], release_set_id: HistorySet, mode: Mode = "draft",
) -> dict:
    payload = models.working_copy(package_key, mode, release_set_id)
    _headers(response, payload["etag"])
    return payload


@router.get("/packages/{packageKey}/canvas")
def canvas(
    package_key: PackageKey, response: Response,
    models: Annotated[DraftModels, Depends(_reader)], release_set_id: HistorySet, mode: Mode = "draft",
) -> dict:
    payload = models.canvas(package_key, mode, release_set_id)
    _headers(response, payload["etag"])
    return payload


@router.patch("/packages/{packageKey}/canvas/layout")
def patch_layout(
    package_key: PackageKey, body: LayoutBody, response: Response,
    models: Annotated[DraftModels, Depends(_reader)], etag: ETag,
) -> dict:
    payload = models.patch_layout(
        package_key, etag,
        [{"id": str(node.id), "position": {"x": node.position.x, "y": node.position.y}} for node in body.nodes],
        body.viewport,
    )
    _headers(response, payload["etag"])
    return payload


@router.get("/packages/{packageKey}/interfaces")
def list_interfaces(
    package_key: PackageKey, response: Response,
    models: Annotated[DraftModels, Depends(_reader)], release_set_id: HistorySet, mode: Mode = "draft",
) -> dict:
    payload = models.interfaces(package_key, mode, release_set_id)
    _headers(response, payload["etag"])
    return payload


@router.get("/object-types/{id}/neighborhood")
def neighborhood(
    element_id: Annotated[UUID, Path(alias="id")],
    models: Annotated[DraftModels, Depends(_reader)],
    hops: int = 1,
) -> dict:
    return models.neighborhood(element_id, hops)


def _preview_on_working_draft(changes: DraftChanges, package_key: str, operation: dict, response: Response) -> dict:
    from app.governance import _transaction
    from app.persistence.draft_model import find_working_draft

    with _transaction(changes.connect) as conn:
        draft = find_working_draft(conn, package_key)
        draft_id = draft.id
    result = changes.preview_model(package_key, draft_id, operation)
    _headers(response, result["etag"])
    return result


@router.post("/packages/{packageKey}/object-types")
def create_object_type(
    package_key: PackageKey, body: ObjectTypeBody, response: Response,
    changes: Annotated[DraftChanges, Depends(_writer)],
) -> dict:
    return _preview_on_working_draft(changes, package_key, {
        "kind": "create_object_type", **body.model_dump(mode="json", by_alias=True, exclude_none=True),
    }, response)


@router.patch("/object-types/{id}")
def patch_object_type(
    element_id: Annotated[UUID, Path(alias="id")], body: ObjectPatchBody, response: Response,
    changes: Annotated[DraftChanges, Depends(_writer)],
) -> dict:
    with changes.connect() as conn:
        from app.persistence.draft_model import find_object_draft
        draft, _ = find_object_draft(conn, element_id)
    result = changes.preview_model(draft.package_key, draft.id, {
        "kind": "update_object_type",
        "elementId": str(element_id),
        **body.model_dump(mode="json", by_alias=True, exclude_none=True),
    })
    _headers(response, result["etag"])
    return result


@router.post("/object-types/{id}/properties")
def create_property(
    element_id: Annotated[UUID, Path(alias="id")], body: PropertyBody, response: Response,
    changes: Annotated[DraftChanges, Depends(_writer)],
) -> dict:
    with changes.connect() as conn:
        from app.persistence.draft_model import find_object_draft
        draft, _ = find_object_draft(conn, element_id)
    result = changes.preview_model(draft.package_key, draft.id, {
        "kind": "create_property",
        "ownerTypeId": str(element_id),
        **body.model_dump(mode="json", by_alias=True, exclude_none=True),
    })
    _headers(response, result["etag"])
    return result


@router.post("/packages/{packageKey}/link-types")
def create_link_type(
    package_key: PackageKey, body: LinkTypeBody, response: Response,
    changes: Annotated[DraftChanges, Depends(_writer)],
) -> dict:
    return _preview_on_working_draft(changes, package_key, {
        "kind": "create_link_type", **body.model_dump(mode="json", by_alias=True),
    }, response)


@router.post("/packages/{packageKey}/interfaces")
def create_interface(
    package_key: PackageKey, body: InterfaceBody, response: Response,
    changes: Annotated[DraftChanges, Depends(_writer)],
) -> dict:
    return _preview_on_working_draft(changes, package_key, {
        "kind": "create_interface", **body.model_dump(mode="json", by_alias=True),
    }, response)


@router.post("/metadata/collect")
def collect_metadata(body: LooseBody, models: Annotated[DraftModels, Depends(_reader)]) -> dict:
    payload = body.model_dump(mode="json")
    return models.collect_catalog(str(payload.get("packageKey") or ""), str(payload.get("profile") or "baseline"))


@router.get("/metadata/tables")
def list_metadata_tables(
    models: Annotated[DraftModels, Depends(_reader)],
    package_key: Annotated[str, Query(alias="packageKey")],
) -> dict:
    return models.catalog_tables(package_key)


@router.get("/metadata/tables/{tableId}")
def get_metadata_table(
    table_id: Annotated[str, Path(alias="tableId")],
    models: Annotated[DraftModels, Depends(_reader)],
    snapshot_id: Annotated[UUID, Query(alias="snapshotId")],
) -> dict:
    return models.catalog_table(table_id, snapshot_id)


@router.get("/data-mappings")
def list_data_mappings(
    models: Annotated[DraftModels, Depends(_reader)],
    package_key: Annotated[str | None, Query(alias="packageKey")] = None,
    route: Annotated[str | None, Query()] = None,
    q: Annotated[str, Query()] = "",
) -> dict:
    return models.mapping_inventory(package_key, q, route)


@router.get("/data-mappings/drifts")
def list_mapping_drifts(
    models: Annotated[DraftModels, Depends(_reader)],
    package_key: Annotated[str, Query(alias="packageKey")],
) -> dict:
    return models.catalog_drifts(package_key)


@router.get("/data-mappings/connections")
def list_mapping_connections(models: Annotated[DraftModels, Depends(_reader)]) -> dict:
    return models.mapping_connections()


class MappingPreviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type_id: UUID = Field(alias="typeId")
    scope: Literal["draft", "live"] = "draft"
    mode: Literal["exact", "list"] = "exact"
    draft_id: UUID | None = Field(default=None, alias="draftId")
    etag: int | None = Field(default=None, ge=0)
    release_set_id: UUID | None = Field(default=None, alias="releaseSetId")
    scenario_key: str | None = Field(default=None, alias="scenarioKey", max_length=80)


@router.post("/data-mappings/request-preview")
def preview_mapping_request(
    body: MappingPreviewBody, models: Annotated[DraftModels, Depends(_reader)], request: Request,
    identity_factory: Annotated[ConnectionFactory, Depends(get_identity_connection)],
) -> dict:
    payload = body.model_dump(mode="json", by_alias=True, exclude_none=True)
    if body.scope == "live":
        from app.api.runtime import get_runtime_principal
        from app.runtime.authorized import AuthorizedRuntime

        models.principal.require_model_reader()
        return AuthorizedRuntime(models.connect, get_runtime_principal(request, identity_factory)).request_preview(payload)
    return models.mapping_preview(payload)


@router.put("/properties/{id}/binding")
def put_property_binding(
    element_id: Annotated[UUID, Path(alias="id")], body: LooseBody, response: Response,
    changes: Annotated[DraftChanges, Depends(_writer)],
) -> dict:
    with changes.connect() as conn:
        from app.persistence.draft_model import find_object_draft
        owner = conn.execute("SELECT owner_type_id FROM element WHERE id = %s", (element_id,)).fetchone()
        if owner is None or owner[0] is None:
            from app.model.draft_changes import GovernanceProblem
            raise GovernanceProblem("not_found", "属性不存在")
        draft, _ = find_object_draft(conn, owner[0])
    payload = body.model_dump(mode="json")
    result = changes.preview_model(draft.package_key, draft.id, {
        "kind": "put_data_binding",
        "targetId": str(element_id),
        **payload,
    })
    _headers(response, result["etag"])
    return result


@router.get("/object-types/{id}/bindings")
def get_object_bindings(
    element_id: Annotated[UUID, Path(alias="id")],
    models: Annotated[DraftModels, Depends(_reader)],
    release_set_id: HistorySet, mode: Mode = "draft",
) -> dict:
    return models.object_bindings(element_id, mode, release_set_id)


@router.get("/object-types/{id}/resolver")
def get_resolver(
    element_id: Annotated[UUID, Path(alias="id")],
    models: Annotated[DraftModels, Depends(_reader)],
    release_set_id: HistorySet, mode: Mode = "draft",
) -> dict:
    return models.object_resolver(element_id, mode, release_set_id)


@router.put("/object-types/{id}/resolver")
def put_resolver(
    element_id: Annotated[UUID, Path(alias="id")], body: LooseBody, response: Response,
    changes: Annotated[DraftChanges, Depends(_writer)],
) -> dict:
    with changes.connect() as conn:
        from app.persistence.draft_model import find_object_draft
        draft, _ = find_object_draft(conn, element_id)
    payload = body.model_dump(mode="json")
    result = changes.preview_model(draft.package_key, draft.id, {
        "kind": "put_object_resolver",
        "objectTypeId": str(element_id),
        **payload,
    })
    _headers(response, result["etag"])
    return result


@router.get("/link-types/{id}/binding")
def get_binding(
    element_id: Annotated[UUID, Path(alias="id")],
    models: Annotated[DraftModels, Depends(_reader)],
    release_set_id: HistorySet, mode: Mode = "draft",
) -> dict:
    return models.link_binding(element_id, mode, release_set_id)


@router.put("/link-types/{id}/binding")
def put_binding(
    element_id: Annotated[UUID, Path(alias="id")], body: LooseBody, response: Response,
    changes: Annotated[DraftChanges, Depends(_writer)],
) -> dict:
    with changes.connect() as conn:
        from app.persistence.draft_model import find_link_draft
        draft = find_link_draft(conn, element_id)
    payload = body.model_dump(mode="json")
    result = changes.preview_model(draft.package_key, draft.id, {
        "kind": "put_link_binding",
        "linkTypeId": str(element_id),
        **payload,
    })
    _headers(response, result["etag"])
    return result


@router.get("/object-types/{id}/availability")
def get_availability(
    element_id: Annotated[UUID, Path(alias="id")],
    models: Annotated[DraftModels, Depends(_reader)],
    release_set_id: HistorySet, mode: Mode = "draft",
) -> dict:
    return models.availability(element_id, mode, release_set_id)


@router.get("/object-types/{id}/samples")
def get_samples(
    element_id: Annotated[UUID, Path(alias="id")],
    models: Annotated[DraftModels, Depends(_reader)],
    draft_id: Annotated[UUID, Query(alias="draftId")],
) -> dict:
    return models.samples(element_id, draft_id)


@router.get("/packages/{packageKey}/functions")
def list_functions(
    package_key: PackageKey, response: Response,
    models: Annotated[DraftModels, Depends(_reader)], release_set_id: HistorySet, mode: Mode = "draft",
) -> dict:
    payload = models.list_kind(package_key, "function", mode, release_set_id)
    _headers(response, payload["etag"])
    return payload


@router.post("/packages/{packageKey}/functions")
def create_function(
    package_key: PackageKey, body: LooseBody, response: Response,
    changes: Annotated[DraftChanges, Depends(_writer)],
) -> dict:
    payload = body.model_dump(mode="json")
    return _preview_on_working_draft(changes, package_key, {
        "kind": "create_function",
        "localName": payload.get("localName") or payload.get("name"),
        **payload,
    }, response)


@router.get("/packages/{packageKey}/actions")
def list_actions(
    package_key: PackageKey, response: Response,
    models: Annotated[DraftModels, Depends(_reader)], release_set_id: HistorySet, mode: Mode = "draft",
) -> dict:
    payload = models.list_kind(package_key, "action", mode, release_set_id)
    _headers(response, payload["etag"])
    return payload


@router.post("/packages/{packageKey}/actions")
def create_action(
    package_key: PackageKey, body: LooseBody, response: Response,
    changes: Annotated[DraftChanges, Depends(_writer)],
) -> dict:
    payload = body.model_dump(mode="json")
    return _preview_on_working_draft(changes, package_key, {
        "kind": "create_action",
        "localName": payload.get("localName") or payload.get("name"),
        **payload,
    }, response)


@router.get("/packages/{packageKey}/business-rules")
def list_rules(
    package_key: PackageKey, response: Response,
    models: Annotated[DraftModels, Depends(_reader)], release_set_id: HistorySet, mode: Mode = "draft",
) -> dict:
    payload = models.list_kind(package_key, "business_rule", mode, release_set_id)
    _headers(response, payload["etag"])
    return payload


@router.post("/packages/{packageKey}/business-rules")
def create_rule(
    package_key: PackageKey, body: LooseBody, response: Response,
    changes: Annotated[DraftChanges, Depends(_writer)],
) -> dict:
    payload = body.model_dump(mode="json")
    return _preview_on_working_draft(changes, package_key, {
        "kind": "create_business_rule",
        "localName": payload.get("localName") or payload.get("name"),
        **payload,
    }, response)


@router.get("/packages/{packageKey}/scenarios")
def list_scenarios(
    package_key: PackageKey, response: Response,
    models: Annotated[DraftModels, Depends(_reader)], release_set_id: HistorySet, mode: Mode = "draft",
) -> dict:
    payload = models.list_kind(package_key, "scenario", mode, release_set_id)
    _headers(response, payload["etag"])
    return payload


@router.post("/packages/{packageKey}/scenarios")
def create_scenario(
    package_key: PackageKey, body: LooseBody, response: Response,
    changes: Annotated[DraftChanges, Depends(_writer)],
) -> dict:
    payload = body.model_dump(mode="json")
    return _preview_on_working_draft(changes, package_key, {
        "kind": "create_scenario",
        **payload,
    }, response)
