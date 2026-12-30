"""Synthetic ITSM catalog definitions. No business rows."""

from __future__ import annotations

from app.model.schema_catalog import column_id


def _col(table_id: str, name: str, data_type: str, nullable: bool, comment: str, ordinal: int) -> dict:
    return {
        "columnId": column_id(table_id, name),
        "name": name,
        "dataType": data_type,
        "nullable": nullable,
        "comment": comment,
        "ordinal": ordinal,
        "tableId": table_id,
    }


def _table(table_id: str, name: str, comment: str, columns: list[dict]) -> dict:
    return {"tableId": table_id, "name": name, "comment": comment, "columns": columns}


BASELINE_TABLES = [
    _table("itsm.ws_order_instance", "ws_order_instance", "工单主表", [
        _col("itsm.ws_order_instance", "number", "varchar(32)", False, "业务单号", 1),
        _col("itsm.ws_order_instance", "short_description", "varchar(200)", True, "标题", 2),
        _col("itsm.ws_order_instance", "status", "integer", False, "状态", 3),
        _col("itsm.ws_order_instance", "assignment_to", "bigint", True, "处理人", 4),
        _col("itsm.ws_order_instance", "type", "varchar(8)", False, "工单类型", 5),
        _col("itsm.ws_order_instance", "reporter_by", "bigint", True, "报告人编码", 7),
    ]),
    _table("itsm.ws_incident", "ws_incident", "故障扩展表", [
        _col("itsm.ws_incident", "number", "varchar(32)", False, "业务单号", 1),
        _col("itsm.ws_incident", "category", "varchar(64)", True, "分类", 2),
    ]),
    _table("itsm.sc_catalog", "sc_catalog", "服务目录", [
        _col("itsm.sc_catalog", "sys_id", "varchar(32)", False, "目录标识", 1),
        _col("itsm.sc_catalog", "name", "varchar(128)", False, "目录名", 2),
    ]),
]

DRIFT_TABLES = [
    _table("itsm.ws_order_instance", "ws_order_instance", "工单主表", [
        _col("itsm.ws_order_instance", "number", "varchar(32)", False, "业务单号", 1),
        _col("itsm.ws_order_instance", "short_description", "varchar(300)", True, "标题", 2),
        _col("itsm.ws_order_instance", "status", "integer", False, "状态", 3),
        _col("itsm.ws_order_instance", "assignment_user_id", "bigint", True, "处理人", 4),
        _col("itsm.ws_order_instance", "type", "varchar(8)", False, "工单类型", 5),
        _col("itsm.ws_order_instance", "reporter_by", "bigint", True, "报告人编码", 7),
        _col("itsm.ws_order_instance", "watch_list", "text", True, "关注列表", 6),
    ]),
    BASELINE_TABLES[1],
    BASELINE_TABLES[2],
]


def sample_catalog(profile: str) -> tuple[str, list[dict] | None, str | None]:
    if profile == "baseline":
        return "complete", BASELINE_TABLES, None
    if profile == "drift":
        return "complete", DRIFT_TABLES, None
    if profile == "incomplete":
        return "incomplete", None, "采集结果不完整，保留上次完整快照"
    if profile == "failed":
        return "failed", None, "目录采集失败，保留上次完整快照"
    raise ValueError("未知的合成目录剖面")
