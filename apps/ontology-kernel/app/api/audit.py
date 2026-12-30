"""Workbench summary and append-only audit reads."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import get_governance_connection, get_identity_connection
from app.api.governance import GovernanceRoute
from app.api.identity import principal_from_request
from app.audit import AuditReader
from app.governance import ConnectionFactory
from app.identity import IdentityPrincipal
from app.model.draft_changes import GovernanceProblem

router = APIRouter(prefix="/api/v1", tags=["audit"], route_class=GovernanceRoute)


def get_audit_principal(
    request: Request,
    factory: Annotated[ConnectionFactory, Depends(get_identity_connection)],
) -> IdentityPrincipal:
    if not request.headers.get("Authorization"):
        raise GovernanceProblem("unauthenticated", "审计查询需要可信登录身份")
    return principal_from_request(request, factory)


def reader_for(
    principal: Annotated[IdentityPrincipal, Depends(get_audit_principal)],
    factory: Annotated[ConnectionFactory, Depends(get_governance_connection)],
) -> AuditReader:
    return AuditReader(factory, principal)


@router.get("/workbench/summary")
def workbench_summary(reader: Annotated[AuditReader, Depends(reader_for)]) -> dict[str, Any]:
    return reader.workbench()


@router.get("/audit/actions")
def audit_actions(
    reader: Annotated[AuditReader, Depends(reader_for)],
    trace_id: Annotated[str | None, Query(alias="traceId")] = None,
    release_set_id: Annotated[str | None, Query(alias="releaseSetId")] = None,
    scenario_key: Annotated[str | None, Query(alias="scenarioKey")] = None,
    action: str | None = None,
    user: str | None = None,
    outcome: str | None = None,
    q: str | None = None,
    cursor: int = 0,
    limit: int = 20,
) -> dict[str, Any]:
    return reader.actions({
        "traceId": trace_id, "releaseSetId": release_set_id, "scenarioKey": scenario_key,
        "action": action, "user": user, "outcome": outcome, "q": q, "cursor": cursor, "limit": limit,
    })


@router.get("/audit/governance")
def audit_governance(
    reader: Annotated[AuditReader, Depends(reader_for)],
    trace_id: Annotated[str | None, Query(alias="traceId")] = None,
    release_set_id: Annotated[UUID | None, Query(alias="releaseSetId")] = None,
    outcome: str | None = None,
    q: str | None = None,
    cursor: int = 0,
    limit: int = 20,
) -> dict[str, Any]:
    return reader.governance({
        "traceId": trace_id, "releaseSetId": release_set_id, "outcome": outcome, "q": q,
        "cursor": cursor, "limit": limit,
    })


@router.get("/audit/evidence")
def audit_evidence(
    reader: Annotated[AuditReader, Depends(reader_for)],
    trace_id: Annotated[str | None, Query(alias="traceId")] = None,
    release_set_id: Annotated[str | None, Query(alias="releaseSetId")] = None,
    scenario_key: Annotated[str | None, Query(alias="scenarioKey")] = None,
    outcome: str | None = None,
    q: str | None = None,
    cursor: int = 0,
    limit: int = 20,
) -> dict[str, Any]:
    return reader.evidence({
        "traceId": trace_id, "releaseSetId": release_set_id, "scenarioKey": scenario_key,
        "outcome": outcome, "q": q, "cursor": cursor, "limit": limit,
    })
