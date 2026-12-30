"""Pure draft rules for editing a LinkType's declared cardinality."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal
from uuid import UUID


class Cardinality(StrEnum):
    ONE_TO_ONE = "1:1"
    ONE_TO_MANY = "1:N"
    MANY_TO_ONE = "N:1"
    MANY_TO_MANY = "N:M"


@dataclass(frozen=True, slots=True)
class DraftLinkHead:
    """One trusted, non-deleted LinkType head read from a selected draft."""

    draft_id: UUID
    draft_package_key: str
    draft_etag: int
    draft_status: str
    owner_package_key: str
    element_id: UUID
    revision_id: UUID
    cardinality: Cardinality


@dataclass(frozen=True, slots=True)
class LinkCardinalityEdit:
    element_id: UUID
    base_revision_id: UUID
    cardinality: str


@dataclass(frozen=True, slots=True)
class LinkCardinalityPreview:
    draft_id: UUID
    base_etag: int
    element_id: UUID
    base_revision_id: UUID
    before: Cardinality
    after: Cardinality


class LinkChangeRejected(ValueError):
    def __init__(
        self,
        code: Literal["not_authorized", "draft_conflict", "validation_error"],
        message: str,
    ) -> None:
        super().__init__(message)
        self.code = code


def preview_link_cardinality_change(
    head: DraftLinkHead, change: LinkCardinalityEdit
) -> LinkCardinalityPreview | None:
    """Plan a delta after caller checks actor ACL and loads the current head."""
    if head.owner_package_key != head.draft_package_key:
        raise LinkChangeRejected("not_authorized", "不能修改其他包定义的关系")
    if head.draft_status not in ("editing", "publishable"):
        raise LinkChangeRejected("draft_conflict", "草稿当前不可编辑")
    if change.element_id != head.element_id:
        raise LinkChangeRejected("validation_error", "关系变更目标不匹配")
    if change.base_revision_id != head.revision_id:
        raise LinkChangeRejected("draft_conflict", "关系修订已变化，请重新预览")

    try:
        desired = Cardinality(change.cardinality)
    except ValueError as error:
        raise LinkChangeRejected("validation_error", "不支持的关系基数") from error
    if desired == head.cardinality:
        return None

    return LinkCardinalityPreview(
        draft_id=head.draft_id,
        base_etag=head.draft_etag,
        element_id=head.element_id,
        base_revision_id=head.revision_id,
        before=head.cardinality,
        after=desired,
    )
