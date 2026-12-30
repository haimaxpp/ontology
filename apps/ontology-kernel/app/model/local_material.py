"""Deterministic, local candidate extraction for the Studio material template."""

from __future__ import annotations

import re
from typing import Any

from app.model.draft_changes import GovernanceProblem

_FIELDS = {
    "对象": ("object_type", ("label", "localName", "primaryKey", "primaryKeyLabel")),
    "属性": ("property", ("ownerLocalName", "localName", "label", "dataType")),
    "关系": ("link_type", ("ownerLocalName", "localName", "label", "targetRef", "cardinality")),
    "同义词": ("alias", ("ownerLocalName", "label")),
}
_LINE = re.compile(r"^\s*(对象|属性|关系|同义词)\s*[:：](.*)$")
_LOCAL_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
_REFERENCE = re.compile(r"(?:[a-z][a-z0-9_]{0,31}:)?[A-Za-z][A-Za-z0-9_-]{0,63}")
_PROPERTY_TYPES = {"string", "integer", "decimal", "boolean", "date", "dateTime"}
_CARDINALITIES = {"1:1", "1:N", "N:1", "N:M"}
_MAX_CANDIDATES = 100
_MAX_LABEL_LENGTH = 120


class LocalMaterialGenerator:
    def generate(self, text: str, goal: str | None) -> list[dict[str, Any]]:
        candidates = []
        offset = 0
        for index, raw in enumerate(text.splitlines(keepends=True), start=1):
            line = raw.rstrip("\r\n")
            match = _LINE.fullmatch(line)
            if match:
                kind, keys = _FIELDS[match[1]]
                parts = [part.strip() for part in match[2].split("|")]
                if len(parts) != len(keys) or any(not part or len(part) > _MAX_LABEL_LENGTH for part in parts):
                    raise GovernanceProblem("validation_error", f"第 {index} 行的候选字段缺失或过长")
                payload = dict(zip(keys, parts, strict=True))
                _check_payload(payload, index)
                candidates.append({
                    "kind": kind,
                    "payload": payload,
                    "sourceSpan": {"start": offset, "end": offset + len(line)},
                })
                if len(candidates) > _MAX_CANDIDATES:
                    raise GovernanceProblem("validation_error", "一份文本最多生成 100 条候选")
            offset += len(raw)
        if not candidates:
            raise GovernanceProblem("validation_error", "本地规则未识别到结构定义，请按对象、属性、关系或同义词示例填写")
        return candidates


def _check_payload(payload: dict[str, str], index: int) -> None:
    if any(not _LOCAL_NAME.fullmatch(payload[key]) for key in ("localName", "ownerLocalName", "primaryKey") if key in payload):
        raise GovernanceProblem("validation_error", f"第 {index} 行包含无效的定义标识")
    if "dataType" in payload and payload["dataType"] not in _PROPERTY_TYPES:
        raise GovernanceProblem("validation_error", f"第 {index} 行包含不支持的属性类型")
    if "targetRef" in payload and (
        not _REFERENCE.fullmatch(payload["targetRef"]) or payload["cardinality"] not in _CARDINALITIES
    ):
        raise GovernanceProblem("validation_error", f"第 {index} 行关系的目标或基数无效")
