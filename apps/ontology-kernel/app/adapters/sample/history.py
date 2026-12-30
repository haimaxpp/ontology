"""Isolated closed-incident and knowledge sample history. Never loaded as live."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

FAIL_PAGE = False
FAIL_CLOSE_NOTES: set[str] = set()

_CLOSED: list[dict[str, Any]] = [
    {
        "ticketNo": "INC-20001",
        "reporterCode": "10001",
        "rawStatus": 5,
        "status": "closed",
        "title": "VPN 连上后立刻断开",
        "description": "办公室网络下 VPN 握手成功后掉线",
        "closeNotes": "重启 VPN 客户端后重连成功",
        "closedAt": "2026-12-01T08:00:00+00:00",
        "knowledgeId": "KB-18",
        "source": "itsm.sample",
    },
    {
        "ticketNo": "INC-20002",
        "reporterCode": "10003",
        "rawStatus": 5,
        "status": "closed",
        "title": "打印机无响应",
        "description": "三楼打印机队列卡住",
        "closeNotes": "",
        "closedAt": "2026-12-01T09:00:00+00:00",
        "source": "itsm.sample",
    },
    {
        "ticketNo": "INC-20003",
        "reporterCode": "10003",
        "rawStatus": 6,
        "status": "cancelled",
        "title": "误报的邮箱告警",
        "description": "用户自行取消",
        "closeNotes": "取消单不应入索引",
        "closedAt": "2026-12-01T10:00:00+00:00",
        "source": "itsm.sample",
    },
    {
        "ticketNo": "INC-20004",
        "reporterCode": "10001",
        "rawStatus": 4,
        "status": "resolved",
        "title": "邮箱无法登录",
        "description": "重置后仍提示密码错误",
        "closeNotes": "清理本地邮箱缓存后可登录",
        "closedAt": "2026-12-02T08:00:00+00:00",
        "source": "itsm.sample",
    },
    {
        "ticketNo": "INC-20005",
        "reporterCode": "10008",
        "rawStatus": 5,
        "status": "closed",
        "title": "VPN 证书过期",
        "description": "联系电话 13800001111 后仍无法建立隧道",
        "closeNotes": "更新证书并联系 13800001111 确认恢复",
        "closedAt": "2026-12-02T09:00:00+00:00",
        "source": "itsm.sample",
    },
]
_KNOWLEDGE: list[dict[str, Any]] = [
    {
        "knowledgeId": "KB-18",
        "title": "VPN 断开处理",
        "summary": "先重启 VPN 客户端再重连",
        "withdrawn": False,
        "source": "itsm.sample",
    },
    {
        "knowledgeId": "KB-19",
        "title": "已撤回的旧邮箱方案",
        "summary": "该条知识已撤回，不应检索",
        "withdrawn": True,
        "source": "itsm.sample",
    },
]


def reset_sample_history() -> None:
    global FAIL_PAGE, FAIL_CLOSE_NOTES
    FAIL_PAGE = False
    FAIL_CLOSE_NOTES = set()
    SAMPLE_HISTORY["closed"] = deepcopy(_CLOSED)
    SAMPLE_HISTORY["knowledge"] = deepcopy(_KNOWLEDGE)


SAMPLE_HISTORY: dict[str, list[dict[str, Any]]] = {
    "closed": deepcopy(_CLOSED),
    "knowledge": deepcopy(_KNOWLEDGE),
}


def list_closed_incidents() -> list[dict[str, Any]]:
    if FAIL_PAGE:
        raise RuntimeError("sample closed-incident page failed")
    return deepcopy(SAMPLE_HISTORY["closed"])


def list_knowledge() -> list[dict[str, Any]]:
    if FAIL_PAGE:
        raise RuntimeError("sample knowledge page failed")
    return deepcopy(SAMPLE_HISTORY["knowledge"])


def read_close_notes(ticket_no: str) -> str | None:
    if ticket_no in FAIL_CLOSE_NOTES:
        raise RuntimeError("sample closeNotes reread failed")
    for item in SAMPLE_HISTORY["closed"]:
        if item["ticketNo"] == ticket_no:
            return str(item.get("closeNotes") or "")
    return None


def closed_record(ticket_no: str) -> dict[str, Any] | None:
    for item in SAMPLE_HISTORY["closed"]:
        if item["ticketNo"] == ticket_no:
            return deepcopy(item)
    return None


def knowledge_record(knowledge_id: str) -> dict[str, Any] | None:
    for item in SAMPLE_HISTORY["knowledge"]:
        if item["knowledgeId"] == knowledge_id:
            return deepcopy(item)
    return None
