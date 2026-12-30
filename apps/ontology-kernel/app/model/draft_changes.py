"""Trusted identity and result types for draft governance."""

from dataclasses import dataclass
from typing import TypedDict
from uuid import UUID

from app.model.link_changes import Cardinality, LinkCardinalityPreview


@dataclass(frozen=True, slots=True)
class GovernancePrincipal:
    """Supplied by the trusted identity provider, never by the HTTP client."""

    actor_id: str
    roles: frozenset[str]
    writable_packages: frozenset[str]

    def require_engineer(self) -> None:
        if not self.actor_id or "ont_engineer" not in self.roles:
            raise GovernanceProblem("not_authorized", "当前主体没有建模写权限")

    def require_package(self, package_key: str) -> None:
        self.require_engineer()
        if package_key not in self.writable_packages:
            raise GovernanceProblem("not_authorized", "当前主体没有该包的建模写权限")

    def require_model_reader(self) -> None:
        if not self.actor_id or not ({"ont_engineer", "reviewer"} & self.roles):
            raise GovernanceProblem("not_authorized", "当前主体没有建模读取权限")


class GovernanceProblem(ValueError):
    def __init__(self, code: str, message: str, *, etag: int | None = None, trace_id: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.etag = etag
        self.trace_id = trace_id


class Dependencies(TypedDict):
    imports: list[list[str]]
    importedDrafts: dict[str, int]
    endpoints: dict[str, str]


class CardinalityDiff(TypedDict):
    elementId: str
    field: str
    before: str
    after: str


class ChangeImpact(TypedDict):
    requiresRevalidation: bool
    tightensCardinality: bool


def cardinality_diff(delta: LinkCardinalityPreview) -> CardinalityDiff:
    return {
        "elementId": str(delta.element_id), "field": "cardinality",
        "before": delta.before, "after": delta.after,
    }


def change_impact(delta: LinkCardinalityPreview | None) -> ChangeImpact:
    narrows = delta is not None and any(
        before != "1" and after == "1"
        for before, after in zip(delta.before.split(":"), delta.after.split(":"), strict=True)
    )
    return {"requiresRevalidation": delta is not None, "tightensCardinality": narrows}


@dataclass(frozen=True, slots=True)
class PreviewResult:
    change_id: UUID | None
    draft_id: UUID
    etag: int
    delta: LinkCardinalityPreview | None


@dataclass(frozen=True, slots=True)
class ApplyResult:
    change_id: UUID
    draft_id: UUID
    etag: int
    element_id: UUID
    revision_id: UUID
    cardinality: Cardinality
    undo_of: UUID | None
