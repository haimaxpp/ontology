"""Joint validation, publish and runtime pointer routes."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import get_artifact_store, get_governance_connection
from app.api.governance import GovernanceRoute, get_governance_principal
from app.governance import ConnectionFactory
from app.model.draft_changes import GovernancePrincipal, GovernanceProblem
from app.release.service import ReleaseSets
from app.release.store import ArtifactStore

router = APIRouter(prefix="/api/v1", tags=["releases"], route_class=GovernanceRoute)


class MemberBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    package_key: str = Field(alias="packageKey")
    draft_id: UUID = Field(alias="draftId")
    etag: int


class ValidateBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    release_tag: str = Field(alias="releaseTag")
    members: list[MemberBody]


class PublishBody(ValidateBody):
    validation_id: UUID = Field(alias="validationId")
    comment: str | None = None


class ActivateBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    release_set_id: UUID = Field(alias="releaseSetId")
    expected_release_set_id: UUID | None = Field(alias="expectedReleaseSetId")


class DiffBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    members: list[MemberBody]


class RestoreBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    members: list[MemberBody]
    change_set_id: UUID | None = Field(default=None, alias="changeSetId")


def _service(
    principal: Annotated[GovernancePrincipal, Depends(get_governance_principal)],
    factory: Annotated[ConnectionFactory, Depends(get_governance_connection)],
    store: Annotated[ArtifactStore, Depends(get_artifact_store)],
) -> ReleaseSets:
    return ReleaseSets(factory, principal, store)


def _members(body: ValidateBody | DiffBody) -> list[dict[str, Any]]:
    return [item.model_dump(mode="json", by_alias=True) for item in body.members]


@router.post("/release-sets/validate")
def validate_release_set(body: ValidateBody, service: Annotated[ReleaseSets, Depends(_service)]) -> dict:
    return service.validate(body.release_tag, _members(body))


@router.post("/release-sets/publish")
def publish_release_set(body: PublishBody, service: Annotated[ReleaseSets, Depends(_service)]) -> dict:
    return service.publish(body.release_tag, _members(body), body.validation_id, body.comment)


@router.get("/release-sets")
def list_release_sets(service: Annotated[ReleaseSets, Depends(_service)]) -> dict:
    return service.list_sets()


@router.post("/release-sets/diff")
def diff_release_candidates(body: DiffBody, service: Annotated[ReleaseSets, Depends(_service)]) -> dict:
    return service.diff_candidates(_members(body))


@router.post("/release-sets/{releaseSetId}/restore-preview")
def restore_preview(
    release_set_id: Annotated[UUID, Path(alias="releaseSetId")],
    body: DiffBody, service: Annotated[ReleaseSets, Depends(_service)],
) -> dict:
    return service.restore_preview(release_set_id, _members(body))


@router.post("/release-sets/{releaseSetId}/restore-confirm")
def restore_confirm(
    release_set_id: Annotated[UUID, Path(alias="releaseSetId")],
    body: RestoreBody, service: Annotated[ReleaseSets, Depends(_service)],
) -> dict:
    if body.change_set_id is None:
        raise GovernanceProblem("validation_error", "恢复确认必须提供 changeSetId")
    return service.restore_confirm(release_set_id, body.change_set_id, _members(body))


@router.post("/release-sets/{releaseSetId}/restore-undo")
def restore_undo(
    release_set_id: Annotated[UUID, Path(alias="releaseSetId")],
    body: RestoreBody, service: Annotated[ReleaseSets, Depends(_service)],
) -> dict:
    if body.change_set_id is None:
        raise GovernanceProblem("validation_error", "恢复撤销必须提供 changeSetId")
    return service.restore_undo(release_set_id, body.change_set_id, _members(body))


@router.get("/release-sets/{releaseSetId}")
def get_release_set(
    release_set_id: Annotated[UUID, Path(alias="releaseSetId")],
    service: Annotated[ReleaseSets, Depends(_service)],
) -> dict:
    return service.get_set(release_set_id)


@router.get("/release-sets/{releaseSetId}/diff")
def diff_release_set(
    release_set_id: Annotated[UUID, Path(alias="releaseSetId")],
    service: Annotated[ReleaseSets, Depends(_service)],
) -> dict:
    return service.diff_set(release_set_id)


@router.get("/releases")
def list_releases(service: Annotated[ReleaseSets, Depends(_service)]) -> dict:
    return service.list_releases()


@router.get("/releases/{releaseId}")
def get_release(release_id: UUID, service: Annotated[ReleaseSets, Depends(_service)]) -> dict:
    return service.get_release(release_id)


@router.get("/runtime/current-release")
def get_current_release(service: Annotated[ReleaseSets, Depends(_service)]) -> dict:
    return service.current()


@router.put("/runtime/current-release")
def put_current_release(body: ActivateBody, service: Annotated[ReleaseSets, Depends(_service)]) -> dict:
    return service.activate(
        body.release_set_id, body.expected_release_set_id, expected_provided=True,
    )


@router.post("/packages/{packageKey}/drafts/{draftId}/validate")
def reject_package_validate(packageKey: str, draftId: UUID) -> dict:
    raise GovernanceProblem("publish_blocked", "单包校验不能作为集合发布凭据，请改走 /release-sets/validate")


@router.post("/packages/{packageKey}/drafts/{draftId}/publish")
def reject_package_publish(packageKey: str, draftId: UUID) -> dict:
    raise GovernanceProblem("publish_blocked", "单包发布已停用，请改走集合校验和发布")
