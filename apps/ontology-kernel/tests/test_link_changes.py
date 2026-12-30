from dataclasses import FrozenInstanceError, replace
from uuid import UUID

import pytest

from app.model.link_changes import (
    Cardinality,
    DraftLinkHead,
    LinkCardinalityEdit,
    LinkChangeRejected,
    preview_link_cardinality_change,
)


@pytest.fixture
def head() -> DraftLinkHead:
    return DraftLinkHead(
        draft_id=UUID(int=1),
        draft_package_key="itsm",
        draft_etag=7,
        draft_status="editing",
        owner_package_key="itsm",
        element_id=UUID(int=2),
        revision_id=UUID(int=3),
        cardinality=Cardinality.MANY_TO_ONE,
    )


def test_preview_keeps_the_base_draft_and_link_revision_unchanged(
    head: DraftLinkHead,
) -> None:
    change = LinkCardinalityEdit(head.element_id, head.revision_id, "N:M")

    preview = preview_link_cardinality_change(head, change)

    assert preview is not None
    assert preview.draft_id == head.draft_id
    assert preview.base_etag == 7
    assert preview.element_id == head.element_id
    assert preview.base_revision_id == head.revision_id
    assert preview.before is Cardinality.MANY_TO_ONE
    assert preview.after is Cardinality.MANY_TO_MANY
    assert head.cardinality is Cardinality.MANY_TO_ONE
    assert head.draft_etag == 7
    with pytest.raises(FrozenInstanceError):
        setattr(preview, "after", Cardinality.ONE_TO_ONE)


@pytest.mark.parametrize("cardinality", ["1:1", "1:N"])
def test_publishable_draft_can_preview_other_valid_cardinalities(
    head: DraftLinkHead, cardinality: str
) -> None:
    publishable = replace(head, draft_status="publishable")
    change = LinkCardinalityEdit(head.element_id, head.revision_id, cardinality)

    preview = preview_link_cardinality_change(publishable, change)

    assert preview is not None
    assert preview.after.value == cardinality
    assert publishable.draft_status == "publishable"


def test_unchanged_cardinality_has_no_preview(head: DraftLinkHead) -> None:
    change = LinkCardinalityEdit(head.element_id, head.revision_id, "N:1")

    assert preview_link_cardinality_change(head, change) is None


def test_stale_revision_is_rejected_even_when_value_matches(head: DraftLinkHead) -> None:
    change = LinkCardinalityEdit(head.element_id, UUID(int=4), "N:1")

    with pytest.raises(LinkChangeRejected) as rejected:
        preview_link_cardinality_change(head, change)

    assert rejected.value.code == "draft_conflict"


def test_draft_cannot_edit_an_imported_link(head: DraftLinkHead) -> None:
    imported = replace(head, owner_package_key="core")
    change = LinkCardinalityEdit(head.element_id, head.revision_id, "N:M")

    with pytest.raises(LinkChangeRejected) as rejected:
        preview_link_cardinality_change(imported, change)

    assert rejected.value.code == "not_authorized"


def test_change_cannot_target_a_different_element(head: DraftLinkHead) -> None:
    change = LinkCardinalityEdit(UUID(int=4), head.revision_id, "N:M")

    with pytest.raises(LinkChangeRejected) as rejected:
        preview_link_cardinality_change(head, change)

    assert rejected.value.code == "validation_error"


@pytest.mark.parametrize("status", ["validating", "publishing", "released", "unknown"])
def test_draft_must_be_editable(head: DraftLinkHead, status: str) -> None:
    noneditable = replace(head, draft_status=status)
    change = LinkCardinalityEdit(head.element_id, head.revision_id, "N:M")

    with pytest.raises(LinkChangeRejected) as rejected:
        preview_link_cardinality_change(noneditable, change)

    assert rejected.value.code == "draft_conflict"


@pytest.mark.parametrize("cardinality", ["0:1", "n:m", " N:M ", ""])
def test_cardinality_must_be_a_supported_value(
    head: DraftLinkHead, cardinality: str
) -> None:
    change = LinkCardinalityEdit(head.element_id, head.revision_id, cardinality)

    with pytest.raises(LinkChangeRejected) as rejected:
        preview_link_cardinality_change(head, change)

    assert rejected.value.code == "validation_error"
