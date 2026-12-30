"""Confirmed sample actions with persistent tokens, idempotency and audit."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from app.adapters.sample import writer as sample_writer
from app.adapters.sample.catalog import SAMPLE_CATALOG
from app.governance import ConnectionFactory, _transaction
from app.identity import IdentityPrincipal, hash_token
from app.model.draft_changes import GovernanceProblem
from app.runtime.context import new_trace_id, reject_forged_fields, require_runtime_reader
from app.runtime.registry import load_active_registry, require_scenario

TOKEN_TTL = timedelta(minutes=10)
URGE_WINDOW = timedelta(minutes=30)


def _digest(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


class ActionRuntime:
    def __init__(self, connect: ConnectionFactory, principal: IdentityPrincipal) -> None:
        self.connect = connect
        self.principal = principal

    def preview(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        ctx = self._prepare(name, body)
        denied = self._authorize_action(name, ctx)
        if denied:
            return self._result(ctx, "rejected", denied, token=None, adapter=False)
        missing = self._missing(name, ctx["params"])
        if missing:
            return self._result(ctx, "pending", None, missing=missing, token=None, adapter=False)
        with _transaction(self.connect) as conn:
            self._require_tables(conn)
            pointer = self._lock_pointer(conn)
            if str(pointer[0]) != ctx["releaseSetId"] or pointer[1] != ctx["pointerVersion"]:
                raise GovernanceProblem("release_changed", "调用集合与当前运行集合不一致")
            refusal = self._urge_target_refusal(ctx["target"]) if name == "urge_incident" else None
            if refusal in {"not_found", "not_authorized"}:
                return self._result(ctx, "rejected", refusal, adapter=False)
            if refusal:
                self._audit(conn, ctx, name, "preview", "rejected", False, reason=refusal)
                return self._result(ctx, "rejected", refusal, adapter=False, audit_trace_id=ctx["traceId"])
            token = secrets.token_urlsafe(24)
            conn.execute(
                """
                INSERT INTO confirm_token (
                  token_digest, release_set_id, pointer_version, package_key, action_name, scenario_key,
                  user_id, employee_code, target_key, client_key, payload_digest, expires_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    hash_token(token), ctx["releaseSetId"], ctx["pointerVersion"], ctx["packageKey"],
                    name, ctx["scenarioKey"], self.principal.actor_id, self.principal.employee_code,
                    ctx["target"], ctx["clientKey"], ctx["digest"], datetime.now(UTC) + TOKEN_TTL,
                ),
            )
            self._audit(conn, ctx, name, "preview", "preview_ok", False)
        return self._result(
            ctx, "preview_ok", None, token=token, adapter=False,
            impact=self._impact(name, ctx), audit_trace_id=ctx["traceId"],
        )

    def submit(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        ctx = self._prepare(name, body)
        token = str(body.get("confirmToken") or "")
        if not token:
            return self._result(ctx, "rejected", "token_invalid", token=None, adapter=False)
        with _transaction(self.connect) as conn:
            self._require_tables(conn)
            existing = conn.execute(
                """
                SELECT payload_digest, status, result, release_set_id
                FROM action_idempotency
                WHERE user_id = %s AND package_key = %s AND action_name = %s AND client_key = %s
                """,
                (self.principal.actor_id, ctx["packageKey"], name, ctx["clientKey"]),
            ).fetchone()
            if existing:
                if existing[0] != ctx["digest"]:
                    return self._result(ctx, "rejected", "idempotency_conflict", adapter=False)
                stored = existing[2] or {}
                outcome = {"in_flight": "pending", "succeeded": "executed", "failed": "rejected", "unknown": "unknown"}[existing[1]]
                return self._result(
                    ctx, outcome, stored.get("reason"), adapter=False, replay=True,
                    extra=stored, original_set=str(existing[3]),
                    audit_trace_id=self._submit_trace(conn, ctx, name, existing[3]),
                )
        denied = self._authorize_action(name, ctx)
        if denied:
            return self._result(ctx, "rejected", denied, adapter=False)
        with _transaction(self.connect) as conn:
            self._require_tables(conn)
            pointer = self._lock_pointer(conn)
            row = conn.execute(
                """
                SELECT release_set_id, pointer_version, package_key, action_name, scenario_key, user_id,
                       employee_code, target_key, client_key, payload_digest, expires_at, used_at
                FROM confirm_token WHERE token_digest = %s
                """,
                (hash_token(token),),
            ).fetchone()
            if row is None or row[5] != self.principal.actor_id:
                return self._result(ctx, "rejected", "token_invalid", adapter=False)
            if str(row[0]) != str(pointer[0]) or row[1] != pointer[1] or str(pointer[0]) != ctx["releaseSetId"]:
                return self._result(ctx, "rejected", "release_changed", adapter=False)
            if row[11] is not None:
                return self._result(ctx, "rejected", "token_reused", adapter=False)
            if row[10] <= datetime.now(UTC):
                return self._result(ctx, "rejected", "token_invalid", adapter=False)
            if (
                row[2] != ctx["packageKey"] or row[3] != name or row[4] != ctx["scenarioKey"]
                or row[7] != ctx["target"] or str(row[8]) != str(ctx["clientKey"]) or row[9] != ctx["digest"]
            ):
                return self._result(ctx, "rejected", "token_invalid", adapter=False)
            refusal = self._urge_target_refusal(ctx["target"]) if name == "urge_incident" else None
            if refusal == "not_authorized":
                return self._result(ctx, "rejected", refusal, adapter=False)
            conn.execute("UPDATE confirm_token SET used_at = now() WHERE token_digest = %s AND used_at IS NULL", (hash_token(token),))
            try:
                conn.execute(
                    """
                    INSERT INTO action_idempotency (
                      user_id, package_key, action_name, client_key, release_set_id, payload_digest, status
                    ) VALUES (%s, %s, %s, %s, %s, %s, 'in_flight')
                    """,
                    (self.principal.actor_id, ctx["packageKey"], name, ctx["clientKey"], ctx["releaseSetId"], ctx["digest"]),
                )
            except Exception as exc:
                if getattr(exc, "sqlstate", None) != "23505":
                    raise
                return self._result(ctx, "pending", "in_flight", adapter=False)
            if name == "urge_incident":
                if refusal:
                    return self._reject_reserved_submit(conn, ctx, name, "stale_precondition")
                leased = conn.execute(
                    "SELECT until_at FROM urge_lease WHERE operator_id = %s AND ticket_no = %s",
                    (self.principal.employee_code, ctx["target"]),
                ).fetchone()
                if leased and leased[0] > datetime.now(UTC):
                    return self._reject_reserved_submit(conn, ctx, name, "urge_throttled")
                conn.execute(
                    """
                    INSERT INTO urge_lease (operator_id, ticket_no, client_key, until_at)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (operator_id, ticket_no)
                    DO UPDATE SET client_key = EXCLUDED.client_key, until_at = EXCLUDED.until_at
                    """,
                    (self.principal.employee_code, ctx["target"], ctx["clientKey"], datetime.now(UTC) + URGE_WINDOW),
                )
            self._audit(conn, ctx, name, "submit", "in_flight", False)
        try:
            adapter_result = self._write(name, ctx)
            status, outcome, reason = "succeeded", "executed", None
        except TimeoutError:
            adapter_result, status, outcome, reason = {}, "unknown", "unknown", "timeout"
        except Exception:
            adapter_result, status, outcome, reason = {}, "failed", "rejected", "adapter_error"
        with _transaction(self.connect) as conn:
            conn.execute(
                """
                UPDATE action_idempotency SET status = %s, result = %s
                WHERE user_id = %s AND package_key = %s AND action_name = %s AND client_key = %s
                """,
                (
                    status, Jsonb({**adapter_result, "reason": reason}),
                    self.principal.actor_id, ctx["packageKey"], name, ctx["clientKey"],
                ),
            )
            self._audit(conn, ctx, name, "result", outcome, outcome == "executed", reason=reason)
        return self._result(
            ctx, outcome, reason, adapter=outcome == "executed", extra=adapter_result,
            audit_trace_id=ctx["traceId"],
        )

    def _reject_reserved_submit(self, conn, ctx: dict[str, Any], name: str, reason: str) -> dict[str, Any]:
        conn.execute(
            """
            UPDATE action_idempotency SET status = 'failed', result = %s
            WHERE user_id = %s AND package_key = %s AND action_name = %s AND client_key = %s
            """,
            (Jsonb({"reason": reason}), self.principal.actor_id, ctx["packageKey"], name, ctx["clientKey"]),
        )
        self._audit(conn, ctx, name, "submit", "rejected", False, reason=reason)
        return self._result(ctx, "rejected", reason, adapter=False, audit_trace_id=ctx["traceId"])

    def _submit_trace(self, conn, ctx: dict[str, Any], name: str, original_set: UUID) -> str | None:
        row = conn.execute(
            """
            SELECT trace_id FROM action_audit
            WHERE user_id = %s AND package_key = %s AND action_name = %s AND client_key = %s
              AND release_set_id = %s AND params_digest = %s AND scenario_key = %s AND phase = 'submit'
            ORDER BY id LIMIT 1
            """,
            (
                self.principal.actor_id, ctx["packageKey"], name, ctx["clientKey"],
                original_set, ctx["digest"], ctx["scenarioKey"],
            ),
        ).fetchone()
        return row[0] if row else None

    def _prepare(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        require_runtime_reader(self.principal)
        reject_forged_fields(body)
        if name not in {"create_incident", "urge_incident"}:
            raise GovernanceProblem("not_found", "未知 Action")
        package_key = str(body.get("packageKey") or "")
        scenario_key = str(body.get("scenarioKey") or "")
        params = body.get("params") if isinstance(body.get("params"), dict) else {}
        client_key = body.get("clientKey")
        try:
            client_uuid = UUID(str(client_key))
        except (TypeError, ValueError) as exc:
            raise GovernanceProblem("validation_error", "必须提供 clientKey") from exc
        if package_key != "itsm" or not scenario_key:
            raise GovernanceProblem("validation_error", "必须提供 itsm 包与 scenarioKey")
        with _transaction(self.connect) as conn:
            registry = load_active_registry(conn)
        requested = body.get("releaseSetId")
        if requested and str(requested) != registry["releaseSetId"]:
            raise GovernanceProblem("release_changed", "调用集合与当前运行集合不一致")
        scenario = require_scenario(registry, scenario_key, self.principal.roles)
        target = (
            str(self.principal.employee_code or "")
            if name == "create_incident"
            else str(params.get("ticketNo") or "")
        )
        digest = _digest({
            "employeeCode": self.principal.employee_code,
            "scenarioKey": scenario_key,
            "target": target,
            "params": {key: params[key] for key in sorted(params) if key not in {"contact"}},
            "contactPresent": bool(str(params.get("contact") or "").strip()),
        })
        return {
            "packageKey": package_key,
            "scenarioKey": scenario_key,
            "params": params,
            "clientKey": client_uuid,
            "releaseSetId": registry["releaseSetId"],
            "pointerVersion": registry["pointerVersion"],
            "scenario": scenario,
            "registry": registry,
            "target": target,
            "digest": digest,
            "traceId": new_trace_id(),
        }

    def _authorize_action(self, name: str, ctx: dict[str, Any]) -> str | None:
        action = ctx["registry"]["actions"].get(f"itsm.{name}")
        if action is None:
            return "not_found"
        included = {str(item) for item in ctx["scenario"].get("includeActionIds") or []}
        if str(action.get("elementId")) not in included:
            return "not_authorized"
        allowed = set(action.get("roles") or [])
        if not allowed.intersection(self.principal.roles):
            return "not_authorized"
        if name == "create_incident":
            if not self.principal.employee_code or "authenticated_employee" not in self.principal.roles:
                return "not_authorized"
            reporter = ctx["params"].get("reporter")
            if reporter not in (None, self.principal.employee_code):
                return "not_authorized"
        return None

    def _urge_target_refusal(self, target: str) -> str | None:
        record = SAMPLE_CATALOG.records.get("Incident", {}).get(target)
        if record is None:
            return "not_found"
        if "itsm_ops" not in self.principal.roles and record.get("reporterCode") != self.principal.employee_code:
            return "not_authorized"
        return sample_writer.urge_refusal(record)

    def _missing(self, name: str, params: dict[str, Any]) -> list[str]:
        if name != "create_incident":
            return [] if params.get("ticketNo") else ["ticketNo"]
        return [field for field in ("title", "description", "contact") if not str(params.get(field) or "").strip()]

    def _write(self, name: str, ctx: dict[str, Any]) -> dict[str, Any]:
        if name == "create_incident":
            return sample_writer.create_incident(ctx["params"], str(self.principal.employee_code))
        return sample_writer.urge_incident(ctx["target"], str(self.principal.employee_code))

    def _impact(self, name: str, ctx: dict[str, Any]) -> str:
        if name == "urge_incident":
            return f"将催办 {ctx['target']}"
        return "将在样例环境创建本人故障单"

    def _require_tables(self, conn) -> None:
        if conn.execute("SELECT to_regclass('public.confirm_token')").fetchone()[0] is None:
            raise GovernanceProblem("dependency_unavailable", "尚未配置确认写存储")

    def _lock_pointer(self, conn):
        row = conn.execute(
            "SELECT release_set_id, pointer_version FROM runtime_pointer WHERE label = 'current' FOR UPDATE",
        ).fetchone()
        if row is None:
            raise GovernanceProblem("release_changed", "当前没有活动运行集合")
        return row

    def _audit(
        self, conn, ctx: dict[str, Any], name: str, phase: str, outcome: str, adapter_ok: bool,
        *, reason: str | None = None,
    ) -> None:
        detail = {"environment": "sample", **({"code": reason} if reason else {})}
        conn.execute(
            """
            INSERT INTO action_audit (
              trace_id, user_id, employee_code, roles, package_key, action_name, scenario_key,
              release_set_id, params_digest, target_key, phase, outcome, adapter_ok, client_key, detail
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                ctx["traceId"], self.principal.actor_id, self.principal.employee_code,
                list(self.principal.roles), ctx["packageKey"], name, ctx["scenarioKey"],
                ctx["releaseSetId"], ctx["digest"], ctx["target"], phase, outcome, adapter_ok,
                ctx["clientKey"], Jsonb(detail),
            ),
        )

    def _result(
        self, ctx: dict[str, Any], outcome: str, reason: str | None, *,
        token: str | None = None, adapter: bool, missing: list[str] | None = None,
        impact: str | None = None, extra: dict[str, Any] | None = None,
        replay: bool = False, original_set: str | None = None, audit_trace_id: str | None = None,
    ) -> dict[str, Any]:
        data = {"outcome": outcome, "reason": reason, **(extra or {})}
        if missing:
            data["missing"] = missing
        if impact:
            data["impact"] = impact
        if token:
            data["confirmToken"] = token
        return {
            "data": data,
            "meta": {
                "traceId": ctx["traceId"],
                "releaseSetId": ctx["releaseSetId"],
                "pointerVersion": ctx["pointerVersion"],
                "scenarioKey": ctx["scenarioKey"],
                "packageKey": ctx["packageKey"],
                "environment": "sample",
                "adapter_called": adapter,
                "replay": replay,
                "originalReleaseSetId": original_set,
                **({"auditTraceId": audit_trace_id} if audit_trace_id else {}),
            },
        }
