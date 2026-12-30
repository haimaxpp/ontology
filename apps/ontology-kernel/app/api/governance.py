"""P1 governance routes. Production providers are deliberately not connected yet."""

import logging
import re
from collections.abc import Callable, Coroutine
from typing import Annotated, Literal, NotRequired, TypedDict
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from psycopg import Error as DatabaseError
from psycopg.errors import DeadlockDetected, LockNotAvailable, SerializationFailure
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import get_governance_connection, get_identity_connection
from app.governance import ConnectionFactory, DraftChanges
from app.model.draft_changes import (
    ApplyResult, CardinalityDiff, ChangeImpact, GovernancePrincipal, GovernanceProblem,
    cardinality_diff, change_impact,
)
from app.model.link_changes import Cardinality, LinkCardinalityEdit, LinkChangeRejected

logger = logging.getLogger(__name__)
ERROR_STATUS = {
    "validation_error": 400, "unauthenticated": 401, "not_authorized": 403,
    "not_found": 404, "draft_conflict": 409, "impact_blocked": 409,
    "missing_key": 409, "stale_evidence": 409,
    "publish_blocked": 409, "release_changed": 409, "writes_disabled": 409,
    "package_conflict": 409, "catalog_stale": 409,
    "adapter_error": 502, "adapter_not_ready": 503, "timeout": 504,
    "dependency_unavailable": 503,
}
_ETAG = re.compile(r'"([0-9]{1,19})"|([0-9]{1,19})')
_MAX_ETAG = 2**63 - 1


def _problem_response(problem: GovernanceProblem | LinkChangeRejected) -> JSONResponse:
    details = {}
    if isinstance(problem, GovernanceProblem):
        if problem.etag is not None:
            details["etag"] = problem.etag
        if problem.trace_id is not None:
            details["traceId"] = problem.trace_id
    return JSONResponse(
        {"code": problem.code, "message": str(problem), "details": details},
        status_code=ERROR_STATUS[problem.code], headers={"Cache-Control": "no-store"},
    )


class GovernanceRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[object, object, Response]]:
        original = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await original(request)
            except RequestValidationError:
                return _problem_response(GovernanceProblem("validation_error", "请求参数格式不正确"))
            except (GovernanceProblem, LinkChangeRejected) as problem:
                return _problem_response(problem)
            except (SerializationFailure, DeadlockDetected, LockNotAvailable):
                return _problem_response(GovernanceProblem("draft_conflict", "草稿正在被修改，请刷新"))
            except DatabaseError as error:
                logger.error("Governance database operation failed (SQLSTATE %s)", error.sqlstate)
                return _problem_response(GovernanceProblem("dependency_unavailable", "草稿存储暂不可用"))

        return handle


def get_governance_principal(
    request: Request,
    factory: Annotated[ConnectionFactory, Depends(get_identity_connection)],
) -> GovernancePrincipal:
    from app.api.identity import principal_from_request

    if not request.headers.get("Authorization"):
        raise GovernanceProblem("unauthenticated", "治理接口需要可信登录身份")
    return principal_from_request(request, factory).as_governance()


def _get_writer(
    principal: Annotated[GovernancePrincipal, Depends(get_governance_principal)],
) -> GovernancePrincipal:
    principal.require_engineer()
    return principal


def _get_changes(
    principal: Annotated[GovernancePrincipal, Depends(_get_writer)],
    factory: Annotated[ConnectionFactory, Depends(get_governance_connection)],
) -> DraftChanges:
    return DraftChanges(factory, principal)


def _get_etag(request: Request, value: Annotated[str, Header(alias="If-Match")]) -> int:
    match = (
        _ETAG.fullmatch(value.strip())
        if len(request.headers.getlist("If-Match")) == 1 else None
    )
    etag = int(match.group(1) or match.group(2)) if match else 0
    if not 0 < etag <= _MAX_ETAG:
        raise GovernanceProblem("validation_error", "If-Match 必须为单个正整数标签")
    return etag


class LinkEditBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["update_link_cardinality"]
    element_id: UUID = Field(alias="elementId")
    base_revision_id: UUID = Field(alias="baseRevisionId")
    cardinality: Cardinality


class CreateObjectBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["create_object_type"]
    local_name: str = Field(alias="localName")
    label: str | None = None
    primary_key: str = Field(alias="primaryKey")
    color_token: str | None = Field(default=None, alias="colorToken")
    interfaces: list[str] | None = None


class CreatePropertyBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["create_property"]
    owner_type_id: UUID = Field(alias="ownerTypeId")
    local_name: str = Field(alias="localName")
    label: str | None = None
    data_type: str = Field(alias="dataType")
    required: bool = False
    enum_values: list[str] | None = Field(default=None, alias="enumValues")


class UpdatePropertyBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["update_property"]
    element_id: UUID = Field(alias="elementId")
    base_revision_id: UUID = Field(alias="baseRevisionId")
    label: str | None = None
    data_type: str | None = Field(default=None, alias="dataType")
    required: bool | None = None
    enum_values: list[str] | None = Field(default=None, alias="enumValues")
    local_name: str | None = Field(default=None, alias="localName")


class CreateLinkBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["create_link_type"]
    local_name: str = Field(alias="localName")
    label: str | None = None
    source_type_id: UUID = Field(alias="sourceTypeId")
    target_type_id: UUID = Field(alias="targetTypeId")
    cardinality: Cardinality


class CreateInterfaceBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["create_interface"]
    local_name: str = Field(alias="localName")
    label: str | None = None
    required_props: list[str] = Field(default_factory=list, alias="requiredProps")
    required_links: list[str] = Field(default_factory=list, alias="requiredLinks")


class CreateConstraintBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["create_constraint"]
    local_name: str = Field(alias="localName")
    label: str | None = None
    target_kind: Literal["object_type", "property", "link_type"] = Field(alias="targetKind")
    target_id: UUID = Field(alias="targetId")
    constraint_kind: Literal["shacl_shape", "axiom", "note"] = Field(alias="constraintKind")
    payload: dict[str, object] = Field(default_factory=dict)


class UpdateObjectBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["update_object_type"]
    element_id: UUID = Field(alias="elementId")
    base_revision_id: UUID = Field(alias="baseRevisionId")
    label: str | None = None
    definition: str | None = None
    synonyms: list[str] | None = None
    color_token: str | None = Field(default=None, alias="colorToken")
    interfaces: list[str] | None = None
    local_name: str | None = Field(default=None, alias="localName")


class DeleteBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal[
        "delete_object_type", "delete_property", "delete_link_type",
        "delete_function", "delete_action", "delete_business_rule", "delete_data_binding",
    ]
    element_id: UUID = Field(alias="elementId")
    base_revision_id: UUID = Field(alias="baseRevisionId")


class InheritQueryRouteBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["inherit_query_route"]
    object_type_id: UUID = Field(alias="objectTypeId")


class SetQueryRouteBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["create_query_route", "put_query_route"]
    scope: Literal["domain", "object"] = "object"
    channel: Literal["api", "sql"]
    object_type_id: UUID | None = Field(default=None, alias="objectTypeId")
    label: str | None = Field(default=None, max_length=120)


class BindingChangeBody(BaseModel):
    model_config = ConfigDict(extra="allow", frozen=True)
    kind: Literal[
        "create_function", "create_action", "create_business_rule", "update_business_rule", "create_scenario",
        "create_data_binding", "put_data_binding", "create_projection_spec",
        "put_object_resolver", "put_link_binding",
    ]


ModelOperation = (
    LinkEditBody | CreateObjectBody | CreatePropertyBody | CreateLinkBody
    | CreateInterfaceBody | CreateConstraintBody | UpdateObjectBody | UpdatePropertyBody
    | DeleteBody | BindingChangeBody | InheritQueryRouteBody | SetQueryRouteBody
)


class PreviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    source: Literal["manual"]
    operations: tuple[ModelOperation, ...] = Field(min_length=1, max_length=1)


class PreviewPayload(TypedDict):
    changeSetId: UUID | None
    draftId: UUID
    etag: int
    diff: list[CardinalityDiff]
    conflicts: list[object]
    impact: ChangeImpact


class RevisionPayload(TypedDict):
    elementId: UUID
    revisionId: UUID


class EdgePayload(TypedDict):
    id: UUID
    cardinality: Cardinality


class CanvasDiff(TypedDict):
    updatedEdges: list[EdgePayload]


class ApplyPayload(TypedDict):
    changeSetId: UUID
    draftId: UUID
    etag: int
    revisions: list[RevisionPayload]
    canvasDiff: CanvasDiff
    undoOf: NotRequired[UUID]


class ErrorPayload(TypedDict):
    code: str
    message: str
    details: dict[str, object]


router = APIRouter(
    prefix="/api/v1", tags=["draft-governance"], route_class=GovernanceRoute,
    responses={
        200: {"headers": {"ETag": {
            "description": "Current draft etag, as a quoted integer",
            "schema": {"type": "string", "example": '"2"'},
        }}},
        400: {"model": ErrorPayload, "description": "Invalid request or If-Match"},
        401: {"model": ErrorPayload, "description": "Trusted identity required"},
        403: {"model": ErrorPayload, "description": "Write scope denied"},
        404: {"model": ErrorPayload, "description": "Draft, relation, or change not found"},
        409: {"model": ErrorPayload, "description": "Draft or dependency conflict"},
        "4XX": {"model": ErrorPayload, "description": "Governance request rejected"},
        503: {"model": ErrorPayload, "description": "Draft storage unavailable"},
    },
)
Changes = Annotated[DraftChanges, Depends(_get_changes)]
ETag = Annotated[int, Depends(_get_etag)]
ChangeId = Annotated[UUID, Path(alias="changeSetId")]


def _response_headers(response: Response, etag: int) -> None:
    response.headers["ETag"] = f'"{etag}"'
    response.headers["Cache-Control"] = "no-store"


@router.post("/packages/{packageKey}/drafts/{draftId}/changes/preview")
def preview(
    package_key: Annotated[str, Path(alias="packageKey", pattern=r"^[a-z][a-z0-9_]{0,31}$")],
    draft_id: Annotated[UUID, Path(alias="draftId")],
    body: PreviewBody, response: Response, changes: Changes,
) -> PreviewPayload | dict:
    operation = body.operations[0]
    if operation.kind != "update_link_cardinality":
        result = changes.preview_model(
            package_key, draft_id, operation.model_dump(mode="json", by_alias=True, exclude_none=True),
        )
        _response_headers(response, result["etag"])
        return result
    edit = LinkCardinalityEdit(operation.element_id, operation.base_revision_id, operation.cardinality)
    result = changes.preview(package_key, draft_id, edit)
    _response_headers(response, result.etag)
    return {
        "changeSetId": result.change_id, "draftId": result.draft_id, "etag": result.etag,
        "diff": [cardinality_diff(result.delta)] if result.delta else [],
        "conflicts": [], "impact": change_impact(result.delta),
    }


def _apply_response(result: ApplyResult | dict, response: Response) -> ApplyPayload | dict:
    if isinstance(result, dict):
        _response_headers(response, result["etag"])
        return result
    _response_headers(response, result.etag)
    return {
        "changeSetId": result.change_id, "draftId": result.draft_id, "etag": result.etag,
        "revisions": [{"elementId": result.element_id, "revisionId": result.revision_id}],
        "canvasDiff": {"updatedEdges": [{"id": result.element_id, "cardinality": result.cardinality}]},
        **({"undoOf": result.undo_of} if result.undo_of else {}),
    }


@router.post("/changes/{changeSetId}/confirm")
def confirm(change_id: ChangeId, response: Response, changes: Changes, etag: ETag) -> ApplyPayload | dict:
    return _apply_response(changes.apply(change_id, etag, "confirm"), response)


@router.post("/changes/{changeSetId}/undo")
def undo(change_id: ChangeId, response: Response, changes: Changes, etag: ETag) -> ApplyPayload | dict:
    return _apply_response(changes.apply(change_id, etag, "undo"), response)
