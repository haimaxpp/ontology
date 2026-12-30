"""Isolated sample writes. Never used as live ITSM."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.adapters.sample.catalog import SAMPLE_CATALOG

WRITES: list[dict[str, Any]] = []
URGES: dict[str, int] = {}
FAIL_MODE: str | None = None

# Isolated sample equivalents of the registered ITSM incident states.
_STATUS_BY_LABEL = {
    "open": "open", "新建": "open", "处理中": "open",
    "pending": "pending", "搁置中": "pending",
    "closed": "closed", "已解决": "closed", "关闭": "closed", "取消": "closed",
}
_STATUS_BY_CODE = {1: "open", 2: "open", 3: "pending", 4: "closed", 5: "closed", 6: "closed"}


def _status(value: object) -> str | None:
    if type(value) is int:
        return _STATUS_BY_CODE.get(value)
    return _STATUS_BY_LABEL.get(value) if isinstance(value, str) else None


def urge_refusal(record: dict[str, Any]) -> str | None:
    status = _status(record.get("status"))
    raw_status = record.get("rawStatus")
    if status is None or record.get("statusMapped") is False or (
        raw_status is not None and _status(raw_status) != status
    ):
        return "incident_status_unknown"
    return "incident_closed" if status == "closed" else None


def reset_sample_writes() -> None:
    WRITES.clear()
    URGES.clear()


def create_incident(params: dict[str, Any], employee_code: str) -> dict[str, Any]:
    if FAIL_MODE == "timeout":
        raise TimeoutError("sample write timeout")
    if FAIL_MODE == "error":
        raise RuntimeError("sample write failed")
    ticket_no = "GZ2" + f"{uuid4().int % 10**7:07d}"
    record = {
        "ticketNo": ticket_no,
        "reporterCode": employee_code,
        "status": "open",
        "summary": params.get("title"),
        "source": "itsm.sample",
        "environment": "sample",
    }
    SAMPLE_CATALOG.records.setdefault("Incident", {})[ticket_no] = record
    WRITES.append({"action": "create_incident", **record})
    return {"ticketNo": ticket_no, "reporterCode": employee_code, "environment": "sample"}


def urge_incident(ticket_no: str, employee_code: str) -> dict[str, Any]:
    if FAIL_MODE == "timeout":
        raise TimeoutError("sample write timeout")
    record = SAMPLE_CATALOG.records.get("Incident", {}).get(ticket_no)
    if record is None:
        raise KeyError(ticket_no)
    URGES[ticket_no] = URGES.get(ticket_no, 0) + 1
    WRITES.append({"action": "urge_incident", "ticketNo": ticket_no, "operatorId": employee_code})
    return {
        "ticketNo": ticket_no,
        "urgeCount": URGES[ticket_no],
        "environment": "sample",
    }
