"""Compile the registered ITSM Incident SELECT from draft or frozen physical bindings."""

from dataclasses import dataclass
from typing import Any

from psycopg import sql

from app.model.draft_changes import GovernanceProblem
from app.model.incident_fields import ASSIGNEE_KEYS, REPORTER_KEYS
from app.persistence.query_routes import sql_bindings_ready

MAIN = "itsm.ws_order_instance"
EXTENSION = "itsm.ws_incident"
_TABLE_ALIASES = {MAIN: "o", EXTENSION: "i"}


@dataclass(frozen=True, slots=True)
class BoundColumn:
    table: str
    name: str
    field: str

    def identifier(self) -> sql.Identifier:
        return sql.Identifier(_TABLE_ALIASES[self.table], self.name)


@dataclass(frozen=True, slots=True)
class IncidentReadPlan:
    columns: tuple[BoundColumn, ...]

    def statement(
        self, *, mode: str, mine: bool = False, by_assignee: bool = False, by_reporter: bool = False,
        after: bool = False,
    ) -> str:
        selections = sql.SQL(", ").join(
            sql.SQL("{} AS {}").format(col.identifier(), sql.Identifier(col.field))
            for col in self.columns
        )
        source = sql.SQL("ws_order_instance o")
        if any(col.table == EXTENSION for col in self.columns):
            source += sql.SQL(" LEFT JOIN ws_incident i ON i.number = o.number")
        predicates: list[sql.Composable] = [sql.SQL("o.type = %(type)s")]
        if mode == "exact":
            predicates.append(sql.SQL("o.number = %(ticket)s"))
        elif after:
            predicates.append(sql.SQL("o.number > %(after)s"))
        if mine:
            predicates.append(sql.SQL("{} = %(reporter)s").format(self._reporter_column(for_scope=True).identifier()))
        if by_assignee:
            predicates.append(sql.SQL("{} = %(assignee)s").format(self._assignee_column().identifier()))
        if by_reporter:
            predicates.append(sql.SQL("{} = %(related_reporter)s").format(self._reporter_column().identifier()))
        ordered = sql.SQL(" ORDER BY o.number") if mode == "list" else sql.SQL("")
        return sql.SQL("SELECT {} FROM {} WHERE {}{} LIMIT %(limit)s").format(
            selections, source, sql.SQL(" AND ").join(predicates), ordered,
        ).as_string()

    @property
    def reporter_column(self) -> BoundColumn | None:
        return next((
            col for col in self.columns
            if col.table == MAIN and col.name == "reporter_by" and col.field in REPORTER_KEYS
        ), None)

    def _reporter_column(self, *, for_scope: bool = False) -> BoundColumn:
        if column := self.reporter_column:
            return column
        if for_scope:
            raise GovernanceProblem("not_authorized", "缺少已发布的报告人绑定，无法下推本人范围")
        raise GovernanceProblem("missing_key", "SQL 路由缺少已发布的报告人筛选绑定")

    def _assignee_column(self) -> BoundColumn:
        for col in self.columns:
            if col.table == MAIN and col.name in {"assignment_to", "assignment_user_id"} and col.field in ASSIGNEE_KEYS:
                return col
        raise GovernanceProblem("missing_key", "SQL 路由缺少已发布的处理人筛选绑定")


def compile_incident_plan(snapshot: dict[str, Any], item: dict[str, Any]) -> IncidentReadPlan:
    if (item.get("packageKey"), item.get("localName")) != ("itsm", "Incident"):
        raise GovernanceProblem("adapter_not_ready", "该对象尚未登记中台只读映射")
    type_id = item["elementId"]
    if not item.get("primaryKey") or not sql_bindings_ready(snapshot, type_id):
        raise GovernanceProblem("missing_key", "SQL 路由缺少已发布或草稿业务键绑定")
    fields = {
        prop["elementId"]: prop["localName"] for prop in snapshot.get("properties") or []
        if prop.get("ownerTypeId") == type_id
    }
    fields[item["primaryKeyPropertyId"]] = item["primaryKey"]
    columns: dict[str, BoundColumn] = {}
    for binding in snapshot["dataBindings"]:
        if binding.get("ownerTypeId") != type_id or binding.get("targetKind") != "property":
            continue
        if not any(binding.get(key) for key in ("tableId", "columnName", "columnId", "snapshotId")):
            continue  # A legacy logical binding is not a physical mapping.
        table, name = binding.get("tableId"), binding.get("columnName")
        field = fields.get(binding.get("targetId"))
        if not (table in _TABLE_ALIASES and name and field and binding.get("columnId") and binding.get("snapshotId")):
            raise GovernanceProblem("catalog_stale", "SQL 映射引用了未登记或无法验证的表列")
        if field in columns:
            raise GovernanceProblem("catalog_stale", "同一属性存在多个物理绑定，停止生成 SQL")
        columns[field] = BoundColumn(table, name, field)
    ordered = sorted(columns.values(), key=lambda col: (col.field != item["primaryKey"], col.field))
    return IncidentReadPlan(tuple(ordered))
