"""Catalog snapshot comparison. Definitions only; never reads business rows."""

from __future__ import annotations

import re
from typing import Any

ColumnMap = dict[str, dict[str, Any]]
TableMap = dict[str, ColumnMap]
_VARCHAR = re.compile(r"(?:varchar|character varying)\(([0-9]+)\)")


def column_shape_compatible(old_type: str, old_nullable: bool, new_type: str, new_nullable: bool) -> bool:
    if old_nullable != new_nullable:
        return False
    before = old_type.strip().lower()
    after = new_type.strip().lower()
    if before == after:
        return True
    old_width = _VARCHAR.fullmatch(before)
    new_width = _VARCHAR.fullmatch(after)
    return bool(old_width and new_width and int(old_width[1]) <= int(new_width[1]))


def column_id(table_id: str, column_name: str) -> str:
    return f"{table_id}:{column_name}"


def _length(data_type: str) -> int | None:
    lowered = data_type.lower()
    if "(" not in lowered or not lowered.endswith(")"):
        return None
    inner = lowered[lowered.find("(") + 1 : -1]
    return int(inner) if inner.isdigit() else None


def compare_catalogs(
    previous: TableMap | None,
    current: TableMap | None,
    *,
    collection_status: str,
) -> list[dict[str, Any]]:
    if collection_status != "complete" or previous is None or current is None:
        return []
    findings: list[dict[str, Any]] = []
    for table_id, old_columns in previous.items():
        new_columns = current.get(table_id)
        if new_columns is None:
            findings.append({
                "kind": "table_unseen",
                "tableId": table_id,
                "autoReplace": False,
                "blockPublish": False,
                "blockSqlRead": False,
                "blockApiRead": False,
            })
            continue
        missing = [name for name in old_columns if name not in new_columns]
        added = [name for name in new_columns if name not in old_columns]
        for name in missing:
            findings.append({
                "kind": "column_missing",
                "tableId": table_id,
                "columnName": name,
                "autoReplace": False,
            })
            candidates = [
                candidate for candidate in added
                if old_columns[name].get("dataType") == new_columns[candidate].get("dataType")
            ]
            if len(candidates) == 1:
                findings.append({
                    "kind": "rename_candidate",
                    "tableId": table_id,
                    "columnName": name,
                    "candidateColumn": candidates[0],
                    "autoReplace": False,
                })
        for name in added:
            findings.append({
                "kind": "column_added",
                "tableId": table_id,
                "columnName": name,
                "autoReplace": False,
                "blockPublish": False,
                "blockSqlRead": False,
                "blockApiRead": False,
            })
        for name, old in old_columns.items():
            new = new_columns.get(name)
            if new is None:
                continue
            old_len = _length(str(old.get("dataType") or ""))
            new_len = _length(str(new.get("dataType") or ""))
            if (
                old_len is not None and new_len is not None and new_len > old_len
                and column_shape_compatible(old["dataType"], old["nullable"], new["dataType"], new["nullable"])
            ):
                findings.append({
                    "kind": "length_expanded",
                    "tableId": table_id,
                    "columnName": name,
                    "fromType": old.get("dataType"),
                    "toType": new.get("dataType"),
                    "autoReplace": False,
                    "blockPublish": False,
                    "blockSqlRead": False,
                    "blockApiRead": False,
                })
            elif old.get("dataType") != new.get("dataType") or old.get("nullable") != new.get("nullable"):
                findings.append({
                    "kind": "type_changed",
                    "tableId": table_id,
                    "columnName": name,
                    "fromType": old.get("dataType"),
                    "toType": new.get("dataType"),
                    "autoReplace": False,
                    "blockPublish": True,
                    "blockSqlRead": True,
                    "blockApiRead": False,
                })
    return findings


def drift_findings(changes: list[dict[str, Any]], bindings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    bound = {(item.get("tableId"), item.get("columnName")): item for item in bindings}
    for change in changes:
        item = dict(change)
        key = (change.get("tableId"), change.get("columnName"))
        binding = bound.get(key)
        if change["kind"] == "column_missing" and binding:
            item["propertyId"] = binding.get("propertyId")
            item["blockPublish"] = True
            item["blockSqlRead"] = True
            item["blockApiRead"] = False
        elif change["kind"] == "rename_candidate" and binding:
            item["propertyId"] = binding.get("propertyId")
            item["blockPublish"] = True
            item["blockSqlRead"] = True
            item["blockApiRead"] = False
        elif change["kind"] in {"length_expanded", "column_added"}:
            item.setdefault("blockPublish", False)
            item.setdefault("blockSqlRead", False)
            item.setdefault("blockApiRead", False)
            if binding:
                item["propertyId"] = binding.get("propertyId")
        if binding:
            item["propertyName"] = binding.get("propertyName")
            item["objectTypeId"] = binding.get("objectTypeId")
            item["objectLocalName"] = binding.get("objectLocalName")
            item["draftChannel"] = binding.get("draftChannel") or binding.get("queryRoute")
            item["liveChannel"] = binding.get("liveChannel")
            item["tableId"] = binding.get("tableId") or item.get("tableId")
        findings.append(item)
    return findings
