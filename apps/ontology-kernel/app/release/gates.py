"""Publish gate evaluation. Required checks only pass; illegal na becomes fail."""

from __future__ import annotations

from typing import Any


def normalize_item(
    key: str, status: str, message: str, *, required: bool, applicable: bool,
) -> dict[str, Any]:
    text = (message or "").strip()
    if status == "na" and (required or applicable or not text):
        return {
            "key": key, "status": "fail", "required": required, "applicable": applicable,
            "message": text or "不适用项必须说明理由，且不得用于适用必检",
        }
    if status not in {"pass", "warn", "fail", "skipped", "na"}:
        return {
            "key": key, "status": "fail", "required": required, "applicable": applicable,
            "message": "未知检查状态",
        }
    return {
        "key": key, "status": status, "required": required, "applicable": applicable, "message": text,
    }


def block_publish(items: list[dict[str, Any]]) -> bool:
    if not items:
        return True
    for item in items:
        status = item.get("status")
        if status == "fail":
            return True
        if item.get("required") and item.get("applicable") and status != "pass":
            return True
        if status == "na" and not str(item.get("message") or "").strip():
            return True
        if status not in {"pass", "warn", "fail", "skipped", "na"}:
            return True
    return False
