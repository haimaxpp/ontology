"""ITSM 适配器桩：联调前不打真系统。字段对齐附录契约。"""

from __future__ import annotations

import uuid

from app.projections.filters import classify_ticket_query

TICKETS = {
    "GZ00000086": {
        "rawStatus": "处理中",
        "status": "处理中",
        "assigneeName": "李四",
        "assigneeCode": "10002",
        "summary": "VPN 连上后立刻断开",
    },
    "GZ00000021": {
        "rawStatus": "关闭",
        "status": "关闭",
        "assigneeName": "李四",
        "assigneeCode": "10002",
        "summary": "VPN 频繁掉线",
        "resolution": "重启 VPN 客户端后重连，并清理本地证书缓存。",
    },
}

_urge_count = {"GZ00000086": 1}


def get_incident(ticket_no: str) -> dict:
    kind = classify_ticket_query(ticket_no)
    if kind == "incomplete":
        return {"found": False, "ticketNo": ticket_no, "message": "请输入完整单号"}
    t = TICKETS.get(ticket_no)
    if not t:
        return {"found": False, "ticketNo": ticket_no, "message": f"未找到工单：{ticket_no}"}
    return {
        "found": True,
        "ticketNo": ticket_no,
        "rawStatus": t["rawStatus"],
        "status": t["status"],
        "statusMapped": True,
        "assigneeName": t.get("assigneeName"),
        "assigneeCode": t.get("assigneeCode"),
        "summary": t.get("summary"),
    }


def find_similar(text: str) -> dict:
    kind = classify_ticket_query(text)
    if kind in {"exact", "historical", "incomplete"}:
        hint = "请输入完整单号" if kind == "incomplete" else "完整单号应走 get_incident"
        return {"route": "exact", "candidates": [], "hint": hint}
    return {
        "route": "similar",
        "threshold": 0.75,
        "candidates": [
            {
                "ticketNo": "GZ00000021",
                "score": 0.82,
                "aboveThreshold": True,
                "resolution": TICKETS["GZ00000021"]["resolution"],
                "knowledgeId": "KB-18",
            }
        ],
    }


def create_incident(params: dict) -> dict:
    ticket_no = "GZ2" + f"{uuid.uuid4().int % 10**7:07d}"
    return {
        "outcome": "executed",
        "ticketNo": ticket_no,
        "clientKey": params.get("clientKey") or str(uuid.uuid4()),
    }


def urge_incident(ticket_no: str) -> dict:
    t = TICKETS.get(ticket_no)
    if not t:
        return {"outcome": "rejected", "reason": "not_found", "ticketNo": ticket_no}
    if t["status"] == "关闭":
        return {"outcome": "rejected", "reason": "not_open", "ticketNo": ticket_no}
    _urge_count[ticket_no] = _urge_count.get(ticket_no, 0) + 1
    return {
        "outcome": "executed",
        "ticketNo": ticket_no,
        "urgeCount": _urge_count[ticket_no],
        "notified": True,
    }
