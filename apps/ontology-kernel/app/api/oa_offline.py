"""Authenticated offline OA sample routes. OA is not an online runtime member."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path

from app.api.runtime import get_runtime_principal
from app.api.governance import GovernanceRoute
from app.identity import IdentityPrincipal
from app.runtime.oa_offline import OfflineOaRuntime

router = APIRouter(prefix="/api/v1/offline/oa", tags=["oa-offline"], route_class=GovernanceRoute)


def oa_runtime(
    principal: Annotated[IdentityPrincipal, Depends(get_runtime_principal)],
) -> OfflineOaRuntime:
    return OfflineOaRuntime(principal)


@router.post("/functions/{name}/invoke")
def invoke_oa(
    name: Annotated[str, Path()],
    body: dict[str, Any],
    runtime: Annotated[OfflineOaRuntime, Depends(oa_runtime)],
) -> dict:
    return runtime.invoke(name, body)
