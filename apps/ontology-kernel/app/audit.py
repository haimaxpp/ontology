"""Read-only audit and workbench projections. Lists never include secrets or source dumps."""

from __future__ import annotations

from typing import Any

from app.governance import ConnectionFactory, _transaction
from app.identity import IdentityPrincipal
from app.model.draft_changes import GovernanceProblem
from app.persistence.draft_model import list_live_packages

MAX_LIMIT = 50


def _draft_diff_count(conn, drafts, active_set_id) -> int:
    members = {draft.package_key: draft for draft in drafts if draft.package_key in {"core", "itsm"}}
    if set(members) != {"core", "itsm"}:
        return 0
    from app.release.history import snapshot_for_release_set
    from app.release.semantic_diff import compare_definitions
    from app.release.snapshot import load_member_snapshot

    total = 0
    for key, draft in members.items():
        current = load_member_snapshot(conn, draft.id)
        if active_set_id:
            try:
                baseline = snapshot_for_release_set(conn, active_set_id, key)
            except GovernanceProblem:
                baseline = {"revisions": []}
        else:
            baseline = {"revisions": []}
        total += len(compare_definitions(conn, baseline, current))
    return total


class AuditReader:
    def __init__(self, connect: ConnectionFactory, principal: IdentityPrincipal) -> None:
        self.connect = connect
        self.principal = principal

    def workbench(self) -> dict[str, Any]:
        self._require_login()
        with _transaction(self.connect) as conn:
            drafts = list_live_packages(conn)
            pointer = None
            if conn.execute("SELECT to_regclass('public.runtime_pointer')").fetchone()[0]:
                pointer = conn.execute("""
                    SELECT p.release_set_id, p.pointer_version, s.release_tag
                    FROM runtime_pointer p JOIN release_set s ON s.id = p.release_set_id
                    WHERE p.label = 'current'
                """).fetchone()
            from app.persistence.candidate_review import batch_summaries

            pending_candidates = sum(item["pendingCount"] for item in batch_summaries(
                conn, self.principal.actor_id, self.principal.writable_packages,
            ))
            drift_count = 0
            blocking_drifts = 0
            if conn.execute("SELECT to_regclass('public.catalog_snapshot')").fetchone()[0]:
                from app.persistence.schema_catalog import list_drifts
                drifts = list_drifts(conn, "itsm")
                drift_count = len(drifts.get("items") or [])
                blocking_drifts = sum(1 for item in drifts.get("items") or [] if item.get("blockPublish"))
            current_report = None
            members = [draft.id for draft in drafts if draft.package_key in {"core", "itsm"}]
            if len(members) == 2 and conn.execute("SELECT to_regclass('public.validation_run')").fetchone()[0]:
                current_report = conn.execute("""
                    SELECT v.block_publish, (
                      SELECT count(*) FROM validation_item i WHERE i.validation_id = v.id
                        AND i.required AND i.applicable AND i.status = 'fail'
                    )
                    FROM validation_run v
                    WHERE v.invalidated_at IS NULL AND (
                      SELECT count(*) FROM validation_member m JOIN draft d ON d.id = m.draft_id
                      WHERE m.validation_id = v.id AND d.id = ANY(%s) AND m.etag = d.etag
                    ) = 2
                    ORDER BY v.completed_at DESC, v.id DESC LIMIT 1
                """, (members,)).fetchone()
            counts = dict(conn.execute("""
                SELECT e.kind, count(*) FROM draft_element h
                JOIN element e ON e.id = h.element_id
                JOIN element_revision r ON r.id = h.revision_id AND r.deleted_at IS NULL
                WHERE h.draft_id = ANY(%s) AND e.kind IN ('object_type', 'link_type')
                GROUP BY e.kind
            """, ([draft.id for draft in drafts],)).fetchall())
            draft_diff_count = _draft_diff_count(conn, drafts, pointer[0] if pointer else None)
        failed_checks = max(blocking_drifts, current_report[1] if current_report else 0)
        if blocking_drifts or (current_report and current_report[0]):
            check_status = "blocked"
        else:
            check_status = "sample_pass" if current_report else "unchecked"
        todos = []
        if pointer is None:
            todos.append({
                "id": "activate-runtime",
                "title": "尚未激活运行集合",
                "href": "/studio/releases",
            })
        if pending_candidates:
            todos.append({
                "id": "pending-candidates",
                "title": f"待审 AI 候选 {pending_candidates} 条",
                "href": "/studio/ai",
            })
        if blocking_drifts:
            todos.append({
                "id": "catalog-drift",
                "title": f"未修复目录漂移 {blocking_drifts} 项",
                "href": "/data/mapping?tab=drifts",
            })
        todos.append({
            "id": "missing-assignee",
            "title": "缺少处理人编码：GZ00000087",
            "href": "/service/query?typeId=",
        })
        todos.append({
            "id": "open-releases",
            "title": "有待发布变更时到版本管理审阅",
            "href": "/studio/releases",
        })
        todos.append({
            "id": "open-model",
            "title": "打开本体模型核对草稿",
            "href": "/studio/model",
        })
        return {
            "draftCount": len(drafts),
            "draftDiffCount": draft_diff_count,
            "objectCount": counts.get("object_type", 0),
            "linkCount": counts.get("link_type", 0),
            "failedChecks": failed_checks,
            "checkStatus": check_status,
            "pendingCandidates": pending_candidates,
            "driftCount": drift_count,
            "blockingDrifts": blocking_drifts,
            "releaseSetId": str(pointer[0]) if pointer else None,
            "releaseTag": pointer[2] if pointer else None,
            "releaseHref": "/studio/releases",
            "pointerVersion": pointer[1] if pointer else 0,
            "environment": "sample",
            "todos": todos,
        }

    def actions(self, filters: dict[str, Any]) -> dict[str, Any]:
        self._require_auditor()
        return self._page("action_audit", filters, self._action_row)

    def governance(self, filters: dict[str, Any]) -> dict[str, Any]:
        self._require_auditor()
        return self._page("governance_audit", filters, self._governance_row)

    def evidence(self, filters: dict[str, Any]) -> dict[str, Any]:
        self._require_login()
        return self._page("verification_run", filters, self._evidence_row)

    def _page(self, table: str, filters: dict[str, Any], mapper) -> dict[str, Any]:
        limit = min(max(int(filters.get("limit") or 20), 1), MAX_LIMIT)
        cursor = int(filters.get("cursor") or 0)
        with _transaction(self.connect) as conn:
            if conn.execute("SELECT to_regclass(%s)", (f"public.{table}",)).fetchone()[0] is None:
                raise GovernanceProblem("dependency_unavailable", "尚未配置审计存储")
            clauses = ["id > %s"]
            values: list[Any] = [cursor]
            if filters.get("traceId"):
                clauses.append("trace_id = %s")
                values.append(str(filters["traceId"]))
            if filters.get("q"):
                keyword = f"%{filters['q']}%"
                if table == "action_audit":
                    clauses.append("""(trace_id ILIKE %s OR action_name ILIKE %s OR outcome ILIKE %s
                        OR user_id ILIKE %s OR scenario_key ILIKE %s OR phase ILIKE %s
                        OR release_set_id::text ILIKE %s OR created_at::text ILIKE %s)""")
                    values.extend([keyword] * 8)
                elif table == "governance_audit":
                    clauses.append("""(trace_id ILIKE %s OR event_type ILIKE %s OR outcome ILIKE %s
                        OR actor_id ILIKE %s OR created_at::text ILIKE %s OR detail::text ILIKE %s)""")
                    values.extend([keyword] * 6)
                else:
                    clauses.append("""(trace_id ILIKE %s OR capability ILIKE %s OR outcome ILIKE %s
                        OR actor_id ILIKE %s OR scenario_key ILIKE %s OR package_key ILIKE %s
                        OR release_set_id::text ILIKE %s OR created_at::text ILIKE %s)""")
                    values.extend([keyword] * 8)
            if table == "action_audit":
                if filters.get("action"):
                    clauses.append("action_name = %s")
                    values.append(str(filters["action"]))
                if filters.get("user"):
                    clauses.append("user_id = %s")
                    values.append(str(filters["user"]))
                if filters.get("outcome"):
                    clauses.append("outcome = %s")
                    values.append(str(filters["outcome"]))
                if filters.get("releaseSetId"):
                    clauses.append("release_set_id = %s")
                    values.append(str(filters["releaseSetId"]))
                if filters.get("scenarioKey"):
                    clauses.append("scenario_key = %s")
                    values.append(str(filters["scenarioKey"]))
            if table == "governance_audit":
                if filters.get("outcome"):
                    clauses.append("outcome = %s")
                    values.append(str(filters["outcome"]))
                if filters.get("releaseSetId"):
                    clauses.append("""(detail->>'releaseSetId' = %s OR
                        (event_type = 'release.activate' AND %s IN (detail->>'from', detail->>'to')))""")
                    release_set_id = str(filters["releaseSetId"])
                    values.extend([release_set_id, release_set_id])
            if table == "verification_run":
                if not ({"ont_engineer", "reviewer"} & self.principal.roles):
                    clauses.append("actor_id = %s")
                    values.append(self.principal.actor_id)
                if filters.get("releaseSetId"):
                    clauses.append("release_set_id = %s")
                    values.append(str(filters["releaseSetId"]))
                if filters.get("scenarioKey"):
                    clauses.append("scenario_key = %s")
                    values.append(str(filters["scenarioKey"]))
                if filters.get("outcome"):
                    clauses.append("outcome = %s")
                    values.append(str(filters["outcome"]))
            values.append(limit + 1)
            rows = conn.execute(
                f"SELECT * FROM {table} WHERE {' AND '.join(clauses)} ORDER BY id ASC LIMIT %s",
                values,
            ).fetchall()
            names = [item.name for item in conn.execute(f"SELECT * FROM {table} LIMIT 0").description]
            items = [mapper(dict(zip(names, row, strict=True))) for row in rows]
        more = len(items) > limit
        items = items[:limit]
        next_cursor = items[-1]["id"] if more and items else None
        return {"items": items, "nextCursor": next_cursor}

    def _action_row(self, row: dict[str, Any]) -> dict[str, Any]:
        detail = row.get("detail")
        reason = detail.get("code") if isinstance(detail, dict) else None
        return {
            "id": row["id"],
            "createdAt": row["created_at"].isoformat(),
            "traceId": row["trace_id"],
            "userId": row["user_id"],
            "action": row["action_name"],
            "phase": row["phase"],
            "outcome": row["outcome"],
            "reasonCode": reason if isinstance(reason, str) else None,
            "scenarioKey": row["scenario_key"],
            "releaseSetId": str(row["release_set_id"]),
            "paramsDigest": row["params_digest"],
            "clientKey": str(row["client_key"]) if row["client_key"] else None,
        }

    def _governance_row(self, row: dict[str, Any]) -> dict[str, Any]:
        detail = row.get("detail") or {}
        return {
            "id": row["id"],
            "createdAt": row["created_at"].isoformat(),
            "traceId": row["trace_id"],
            "actorId": row["actor_id"],
            "eventType": row["event_type"],
            "outcome": row["outcome"],
            "draftId": str(row["draft_id"]) if row["draft_id"] else None,
            "releaseSetId": detail.get("releaseSetId") or (detail.get("to") if row["event_type"] == "release.activate" else None),
            "previousReleaseSetId": detail.get("from") if row["event_type"] == "release.activate" else None,
        }

    def _evidence_row(self, row: dict[str, Any]) -> dict[str, Any]:
        detail = row.get("detail") or {}
        reason = detail.get("code")
        stops = detail.get("stopCodes")
        return {
            "id": row["id"],
            "createdAt": row["created_at"].isoformat(),
            "traceId": row["trace_id"],
            "evidenceId": row["evidence_id"],
            "actorId": row["actor_id"],
            "capability": row["capability"],
            "environment": row["environment"],
            "outcome": row["outcome"],
            "scenarioKey": row["scenario_key"],
            "packageKey": row["package_key"],
            "releaseSetId": str(row["release_set_id"]),
            "objectId": detail.get("objectId"),
            "channel": detail.get("channel") or "api",
            "reasonCode": reason if isinstance(reason, str) else None,
            "stopCodes": [code for code in stops if isinstance(code, str)] if isinstance(stops, list) else [],
        }

    def _require_login(self) -> None:
        if not self.principal.actor_id:
            raise GovernanceProblem("unauthenticated", "审计查询需要可信登录身份")

    def _require_auditor(self) -> None:
        self._require_login()
        if not ({"ont_engineer", "reviewer"} & self.principal.roles):
            raise GovernanceProblem("not_authorized", "当前主体没有审计查询权限")
