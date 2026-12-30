"""Package registration, export/import and AI candidate routes."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse

from app.api.deps import get_governance_connection
from app.api.governance import ETag, GovernanceRoute, _get_changes, _get_etag, get_governance_principal
from app.exchange import CandidateGenerator, ExchangeService
from app.governance import ConnectionFactory, DraftChanges
from app.model.draft_changes import GovernancePrincipal, GovernanceProblem
from app.model.local_material import LocalMaterialGenerator
from app.model.structure_import import MAX_STRUCTURE_BYTES

router = APIRouter(prefix="/api/v1", tags=["exchange"], route_class=GovernanceRoute)


def get_candidate_generator() -> CandidateGenerator:
    return LocalMaterialGenerator()


def _service(
    principal: Annotated[GovernancePrincipal, Depends(get_governance_principal)],
    factory: Annotated[ConnectionFactory, Depends(get_governance_connection)],
    changes: Annotated[DraftChanges, Depends(_get_changes)],
    generator: Annotated[CandidateGenerator, Depends(get_candidate_generator)],
) -> ExchangeService:
    principal.require_engineer()
    return ExchangeService(factory, principal, changes, generator)


@router.post("/packages", status_code=201)
def create_package(body: dict[str, Any], service: Annotated[ExchangeService, Depends(_service)]) -> dict:
    return service.create_package(body)


@router.get("/packages/{packageKey}/export")
def export_package(
    package_key: Annotated[str, Path(alias="packageKey")],
    service: Annotated[ExchangeService, Depends(_service)],
    fmt: Annotated[str, Query(alias="format")] = "model",
    mode: str = "draft",
    release_set_id: Annotated[UUID | None, Query(alias="releaseSetId")] = None,
    scope: str = "package",
):
    payload = service.export_package(package_key, fmt, mode, release_set_id, scope=scope)
    headers = {"Cache-Control": "no-store"}
    if isinstance(payload, bytes):
        return PlainTextResponse(payload.decode("utf-8"), headers=headers)
    return JSONResponse(payload, headers=headers)


async def _check_structure_size(request: Request) -> None:
    if len(await request.body()) > MAX_STRUCTURE_BYTES:
        raise GovernanceProblem("validation_error", "结构 JSON 最多 512 KiB")


@router.post("/packages/{packageKey}/import", dependencies=[Depends(_check_structure_size)])
def import_package(
    package_key: Annotated[str, Path(alias="packageKey")],
    body: dict[str, Any],
    request: Request,
    service: Annotated[ExchangeService, Depends(_service)],
    tag: Annotated[str | None, Header(alias="If-Match")] = None,
) -> dict:
    etag = _get_etag(request, tag) if tag is not None else None
    return service.import_model(package_key, body, etag)


@router.get("/ai/modeling/candidates")
def list_candidate_batches(
    service: Annotated[ExchangeService, Depends(_service)],
    package_key: Annotated[str | None, Query(alias="packageKey")] = None,
) -> dict:
    return service.list_batches(package_key)


@router.get("/ai/modeling/candidates/{batchId}")
def get_candidate_batch(
    batch_id: Annotated[UUID, Path(alias="batchId")],
    service: Annotated[ExchangeService, Depends(_service)],
) -> dict:
    return service.get_batch(batch_id)


@router.post("/ai/modeling/candidates")
def generate_candidates(
    body: dict[str, Any],
    request: Request,
    service: Annotated[ExchangeService, Depends(_service)],
    etag: ETag,
) -> dict:
    return service.generate_candidates(body, etag)


@router.post("/ai/modeling/candidates/accept")
def accept_candidates(
    body: dict[str, Any],
    service: Annotated[ExchangeService, Depends(_service)],
    etag: ETag,
) -> dict:
    ids = [UUID(str(item)) for item in body.get("candidateIds") or []]
    return service.accept_candidates(UUID(str(body.get("batchId"))), ids, etag)


@router.patch("/ai/modeling/candidates/{batchId}/items/{candidateId}")
def reject_candidate(
    batch_id: Annotated[UUID, Path(alias="batchId")],
    candidate_id: Annotated[UUID, Path(alias="candidateId")],
    body: dict[str, Any],
    request: Request,
    service: Annotated[ExchangeService, Depends(_service)],
    tag: Annotated[str | None, Header(alias="If-Match")] = None,
) -> dict:
    if body.get("status") != "rejected":
        raise GovernanceProblem("validation_error", "只能将待审候选标为拒绝")
    etag = _get_etag(request, tag) if tag is not None else None
    return service.reject_candidate(batch_id, candidate_id, etag)
