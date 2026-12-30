"""Closed-incident and knowledge projection filters. Open tickets stay live-read only."""

from __future__ import annotations

import re
from typing import Any

NEW_TICKET = re.compile(r"^(GZ|FW|GY|BG)\d{8}$")
HISTORICAL_TICKET = re.compile(r"^INC-[0-9A-Za-z-]+$")
INCOMPLETE_TICKET = re.compile(r"^(?:\d{1,8}|(?:GZ|FW|GY|BG)\d{0,7})$")
PHONE = re.compile(r"1[3-9]\d{9}")
CLOSED_STATUSES = {4, 5}


def classify_ticket_query(text: str) -> str:
    value = (text or "").strip()
    if NEW_TICKET.fullmatch(value):
        return "exact"
    if HISTORICAL_TICKET.fullmatch(value):
        return "historical"
    if INCOMPLETE_TICKET.fullmatch(value):
        return "incomplete"
    return "text"


def is_exact_ticket(text: str) -> bool:
    return classify_ticket_query(text) in {"exact", "historical"}


def is_incomplete_ticket(text: str) -> bool:
    return classify_ticket_query(text) == "incomplete"


def redact(text: str) -> str:
    return PHONE.sub("[redacted]", text or "")


def eligible_closed_incident(record: dict[str, Any]) -> bool:
    try:
        raw_status = int(record.get("rawStatus"))
    except (TypeError, ValueError):
        return False
    notes = str(record.get("closeNotes") or "").strip()
    return raw_status in CLOSED_STATUSES and bool(notes)


def incident_text(record: dict[str, Any]) -> str:
    parts = [
        redact(str(record.get("title") or "")),
        redact(str(record.get("description") or "")),
        redact(str(record.get("closeNotes") or "")),
    ]
    return "\n".join(parts)


def eligible_knowledge(record: dict[str, Any]) -> bool:
    return not record.get("withdrawn") and bool(str(record.get("summary") or "").strip())


def knowledge_text(record: dict[str, Any]) -> str:
    return f"{redact(str(record.get('title') or ''))}\n{redact(str(record.get('summary') or ''))}"
