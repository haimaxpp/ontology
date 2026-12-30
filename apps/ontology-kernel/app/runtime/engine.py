"""Function/Action 引擎骨架：fail-closed + preview/submit（D5）。"""

from __future__ import annotations

import secrets
import time
from typing import Any

from app.adapters.itsm import stub as itsm


class RuntimeEngine:
    def __init__(self) -> None:
        self._tokens: dict[str, dict[str, Any]] = {}
        self._audit: list[dict[str, Any]] = []

    def invoke_function(self, name: str, body: dict) -> dict:
        role = body.get("role") or "itsm_user"
        if name == "get_incident":
            ticket_no = (body.get("ticketNo") or "").strip()
            data = itsm.get_incident(ticket_no)
            return {"data": data, "meta": {"tool": "query_object", "function": name, "role": role}}
        if name == "find_similar_resolutions":
            text = (body.get("text") or "").strip()
            data = itsm.find_similar(text)
            return {"data": data, "meta": {"tool": "semantic_search", "function": name, "role": role}}
        return {
            "data": {"ok": True, "name": name, "note": "stub"},
            "meta": {"tool": "query_object", "function": name, "role": role},
        }

    def preview_action(self, name: str, body: dict) -> dict:
        role = body.get("role") or ""
        allowed = {"itsm_user", "itsm_ops"}
        if role not in allowed:
            return {
                "outcome": "rejected",
                "reason": "not_authorized",
                "confirmToken": None,
                "meta": {"adapter_called": False},
            }
        token = "tok_" + secrets.token_hex(4)
        self._tokens[token] = {
            "name": name,
            "body": body,
            "exp": time.time() + 600,
            "used": False,
        }
        impact = (
            f"将催办 {body.get('ticketNo')}"
            if name == "urge_incident"
            else "将在 ITSM 创建故障单"
        )
        return {
            "outcome": "preview_ok",
            "confirmToken": token,
            "impact": impact,
            "meta": {"adapter_called": False, "mode": "preview"},
        }

    def submit_action(self, name: str, body: dict) -> dict:
        role = body.get("role") or ""
        if role not in {"itsm_user", "itsm_ops"}:
            return {"outcome": "rejected", "reason": "not_authorized", "meta": {"adapter_called": False}}

        token = body.get("confirmToken") or ""
        entry = self._tokens.get(token)
        if not entry or entry["used"] or entry["exp"] < time.time() or entry["name"] != name:
            return {
                "outcome": "rejected",
                "reason": "confirm_token_required_or_invalid",
                "meta": {"adapter_called": False},
            }

        entry["used"] = True
        params = {**entry["body"], **body}
        if name == "urge_incident":
            result = itsm.urge_incident(params.get("ticketNo") or "")
        elif name == "create_incident":
            if not params.get("contact"):
                return {
                    "outcome": "pending",
                    "missing": ["contact"],
                    "meta": {"adapter_called": False},
                }
            result = itsm.create_incident(params)
        else:
            result = {"outcome": "rejected", "reason": "unknown_action"}

        self._audit.append(
            {
                "action": name,
                "role": role,
                "outcome": result.get("outcome"),
                "ticketNo": result.get("ticketNo"),
            }
        )
        result["meta"] = {
            "adapter_called": result.get("outcome") == "executed",
            "mode": "submit",
            "audit": True,
        }
        return result
