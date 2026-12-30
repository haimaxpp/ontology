"""Review candidates against the definitions they would actually apply."""

from uuid import uuid4

import pytest

from app.model.candidate_operations import CandidateRow, candidate_operations
from app.model.draft_changes import GovernanceProblem


def _row(kind: str, **payload: str) -> CandidateRow:
    return uuid4(), kind, payload, "pending", [], None


def test_matching_implicit_primary_key_does_not_create_a_duplicate_property() -> None:
    obj = _row("object_type", localName="Leave", primaryKey="leaveNo", primaryKeyLabel="单号")
    prop = _row("property", ownerLocalName="Leave", localName="leaveNo", dataType="string", label="单号")
    operations = candidate_operations("oa", [prop, obj], {obj[0], prop[0]}, {}, {})
    assert [item["kind"] for item in operations] == ["create_object_type"]


def test_conflicting_property_type_is_not_silently_accepted_with_another_candidate() -> None:
    prop = _row("property", ownerLocalName="Leave", localName="days", dataType="string", label="天数")
    other = _row("object_type", localName="Approval", primaryKey="approvalNo")
    existing = {("Leave", "days"): {"dataType": "integer", "label": "天数"}}
    with pytest.raises(GovernanceProblem) as caught:
        candidate_operations("oa", [prop, other], {prop[0], other[0]}, {}, existing)
    assert caught.value.code == "impact_blocked"


def test_different_labels_for_the_same_new_property_require_review() -> None:
    one = _row("property", ownerLocalName="Leave", localName="days", dataType="integer", label="天数")
    two = _row("property", ownerLocalName="Leave", localName="days", dataType="integer", label="时长")
    with pytest.raises(GovernanceProblem) as caught:
        candidate_operations("oa", [one, two], {one[0], two[0]}, {}, {})
    assert caught.value.code == "impact_blocked"
