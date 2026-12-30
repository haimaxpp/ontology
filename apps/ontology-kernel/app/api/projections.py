"""Engineer-triggered sample projection sync. Admin roles do not grant business reads."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Request

from app.api.deps import get_embedder, get_governance_connection, get_identity_connection
from app.api.governance import GovernanceRoute
from app.api.identity import principal_from_request
from app.governance import ConnectionFactory
from app.identity import IdentityPrincipal
from app.model.draft_changes import GovernanceProblem
from app.projections.embedder import Embedder
from app.projections.worker import ProjectionWorker

router = APIRouter(prefix="/api/v1/admin", tags=["projections"], route_class=GovernanceRoute)


def get_sync_principal(
    request: Request,
    factory: Annotated[ConnectionFactory, Depends(get_identity_connection)],
) -> IdentityPrincipal:
    if not request.headers.get("Authorization"):
        raise GovernanceProblem("unauthenticated", "同步管理需要可信登录身份")
    return principal_from_request(request, factory)


def worker_for(
    principal: Annotated[IdentityPrincipal, Depends(get_sync_principal)],
    factory: Annotated[ConnectionFactory, Depends(get_governance_connection)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
) -> ProjectionWorker:
    return ProjectionWorker(factory, principal, embedder)


@router.post("/sync/{specKey}")
def sync_spec(
    spec_key: Annotated[str, Path(alias="specKey")],
    worker: Annotated[ProjectionWorker, Depends(worker_for)],
) -> dict[str, Any]:
    return worker.sync(spec_key)


@router.get("/sync/{specKey}/status")
def sync_status(
    spec_key: Annotated[str, Path(alias="specKey")],
    worker: Annotated[ProjectionWorker, Depends(worker_for)],
) -> dict[str, Any]:
    return worker.status(spec_key)
