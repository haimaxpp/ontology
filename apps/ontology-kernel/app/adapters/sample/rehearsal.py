"""Rehearsal-only read/write doubles. Preview never writes; submit stays sample."""

from __future__ import annotations

from typing import Any
from uuid import uuid4


class SampleRehearsal:
    def __init__(self) -> None:
        self.writes: list[dict[str, Any]] = []
        self._tokens: dict[str, dict[str, Any]] = {}

    def preview_create(
        self,
        *,
        actor_id: str,
        roles: tuple[str, ...],
        employee_code: str | None,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        if not actor_id or "authenticated_employee" not in roles or not employee_code:
            return {"outcome": "rejected", "reason": "not_authorized", "adapterCalled": False, "confirmToken": None}
        if params.get("reporter") not in (None, employee_code):
            return {"outcome": "rejected", "reason": "not_authorized", "adapterCalled": False, "confirmToken": None}
        required = ("title", "description", "contact")
        if any(not str(params.get(field) or "").strip() for field in required):
            return {"outcome": "rejected", "reason": "validation_error", "adapterCalled": False, "confirmToken": None}
        token = uuid4().hex
        self._tokens[token] = {
            "actorId": actor_id,
            "employeeCode": employee_code,
            "params": {key: params[key] for key in required},
        }
        return {
            "outcome": "preview_ok",
            "adapterCalled": False,
            "confirmToken": token,
            "reporter": employee_code,
            "environment": "sample",
        }

    def submit_create(self, *, actor_id: str, confirm_token: str, params: dict[str, Any]) -> dict[str, Any]:
        pending = self._tokens.pop(confirm_token, None)
        if pending is None or pending["actorId"] != actor_id:
            return {"outcome": "rejected", "reason": "not_authorized", "adapterCalled": False}
        required = ("title", "description", "contact")
        if any(params.get(field) != pending["params"][field] for field in required):
            return {"outcome": "rejected", "reason": "validation_error", "adapterCalled": False}
        ticket = {
            "ticketNo": "GZ20000003",
            "reporter": pending["employeeCode"],
            "environment": "sample",
        }
        self.writes.append(ticket)
        return {"outcome": "executed", "adapterCalled": True, **ticket}
