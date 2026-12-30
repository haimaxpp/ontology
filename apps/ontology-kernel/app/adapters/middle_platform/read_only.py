"""Synthetic middle-platform adapter. Executes the plan over fixtures, never a live database."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.adapters.middle_platform.read_plan import EXTENSION, MAIN, IncidentReadPlan
from app.adapters.sample.catalog import SAMPLE_CATALOG, sample_incident_rows
from app.model.draft_changes import GovernanceProblem

MAX_ROWS = 100
# One lookahead row is internal to the adapter, never part of the page response.
MAX_PAGE_FETCH = MAX_ROWS + 1
FORBIDDEN = frozenset({"sql", "table", "tableName", "channel", "queryRoute", "statement"})
_SYNTHETIC_COLUMNS = {
    (MAIN, "number"): "ticketNo",
    (MAIN, "short_description"): "summary",
    (MAIN, "status"): "status",
    (MAIN, "assignment_to"): "assigneeCode",
    (MAIN, "assignment_user_id"): "assigneeCode",
    (MAIN, "reporter_by"): "reporterCode",
    (MAIN, "watch_list"): "watchList",
    (EXTENSION, "category"): "category",
    (EXTENSION, "number"): "ticketNo",
}


class ReadOnlySqlAdapter:
    def __init__(self, ready: bool = True) -> None:
        self.ready = ready
        self.fail = False

    def _require_available(self, request: dict[str, Any]) -> None:
        if FORBIDDEN.intersection(request):
            raise GovernanceProblem("validation_error", "只读 SQL 不接受客户端语句、表名或渠选择")
        if not self.ready:
            raise GovernanceProblem("adapter_not_ready", "中台只读 SQL 连接未启用")
        if self.fail:
            raise GovernanceProblem("adapter_error", "中台只读 SQL 读取失败")

    def _reporter(self, request: dict[str, Any]) -> str | None:
        identity = request.get("identity") or {}
        roles = set(identity.get("roles") or [])
        is_ops = "itsm_ops" in roles
        if is_ops and request.get("scope") != "mine":
            return None
        employee = identity.get("employeeCode")
        if not employee or not (is_ops or "itsm_user" in roles):
            raise GovernanceProblem("not_authorized", "身份条件不能下推到只读 SQL")
        return employee

    def execute(self, request: dict[str, Any], *, plan: IncidentReadPlan | None = None) -> dict[str, Any]:
        self._require_available(request)
        ticket = str(request.get("ticketNo") or "")
        if request.get("objectType") != "Incident" or not ticket or request.get("typeCode") != "GZ":
            raise GovernanceProblem("validation_error", "精确 SQL 读必须提供已登记对象、完整单号和类型")
        if plan is None:
            raise GovernanceProblem("missing_key", "精确 SQL 查询缺少已发布映射")
        reporter = self._reporter(request)
        statement = plan.statement(mode="exact", mine=reporter is not None)
        params = {"ticket": ticket, "type": "GZ", "limit": 2, **({"reporter": reporter} if reporter else {})}
        record = SAMPLE_CATALOG.records.get("Incident", {}).get(ticket) if ticket.startswith("GZ") else None
        if record is not None and reporter is not None and record.get("reporterCode") != reporter:
            raise GovernanceProblem("not_authorized", "当前主体看不到该故障单")
        timing = {"channel": "sql", "asOf": datetime.now(UTC).isoformat()}
        if record is None:
            return {"found": False, **timing}
        return {
            **_project(plan, record), **timing, "found": True, "source": "middle_platform.sample",
            "statement": statement, "params": params,
        }

    def list_incidents(self, request: dict[str, Any], *, plan: IncidentReadPlan) -> list[dict[str, Any]]:
        self._require_available(request)
        reporter = self._reporter(request)
        limit = request.get("limit", 20)
        if type(limit) is not int or not 1 <= limit <= MAX_PAGE_FETCH:
            raise GovernanceProblem("validation_error", "列表行数超出上限")
        assignee = request.get("assigneeKey")
        related_reporter = request.get("reporterKey")
        after = request.get("afterKey")
        plan.statement(
            mode="list", mine=reporter is not None, by_assignee=assignee is not None,
            by_reporter=related_reporter is not None, after=after is not None,
        )
        if reporter is not None and related_reporter is not None and reporter != related_reporter:
            return []
        records = sample_incident_rows(
            limit=limit, reporter_code=reporter or related_reporter,
            assignee_code=assignee, after=after, prefix="GZ",
        )
        return [_project(plan, record) for record in records]


def _project(plan: IncidentReadPlan, record: dict[str, Any]) -> dict[str, Any]:
    return {col.field: record.get(_SYNTHETIC_COLUMNS.get((col.table, col.name))) for col in plan.columns}


SAMPLE_SQL = ReadOnlySqlAdapter(ready=True)
