from typing import Any

import pytest

from app.exchange import _text_candidates


class SampleGenerator:
    def __init__(self, span: Any) -> None:
        self.span = span

    def generate(self, text: str, goal: str | None) -> list[dict[str, Any]]:
        return [{
            "kind": "property",
            "payload": {"localName": "title", "bindingPlan": {"fields": []}},
            "sourceSpan": self.span,
        }]


def test_text_candidate_uses_actual_excerpt_and_omits_mapping_metadata() -> None:
    text = "😀故障单包含标题"
    span = {"start": 1, "end": 4, "quote": "模型概述"}

    (candidate,) = _text_candidates(SampleGenerator(span), text, None, "s1")

    assert candidate["sourceSpan"] == {
        "sourceId": "s1", "sourceKind": "text", "start": 1, "end": 4, "quote": "故障单",
    }
    assert candidate["payload"] == {"localName": "title"}
    assert span["quote"] == "模型概述"


@pytest.mark.parametrize("span", [None, [], {"start": -1, "end": 2}, {"start": False, "end": 2},
                                   {"start": 2, "end": 2}, {"start": 0, "end": 50}])
def test_text_candidate_marks_unverified_source_without_a_quote(span: Any) -> None:
    (candidate,) = _text_candidates(SampleGenerator(span), "故障单", None, "s0")

    assert candidate["sourceSpan"] == {"sourceId": "s0", "sourceKind": "text"}


def test_text_candidate_stores_a_bounded_excerpt_instead_of_full_material() -> None:
    text = "文" * 300
    (candidate,) = _text_candidates(SampleGenerator({"start": 0, "end": len(text)}), text, None, "s0")

    assert candidate["sourceSpan"]["quote"] == text[:240]
    assert candidate["sourceSpan"]["end"] == 240
