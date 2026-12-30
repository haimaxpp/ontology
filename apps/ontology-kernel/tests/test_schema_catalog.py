from app.model.schema_catalog import compare_catalogs, drift_findings


BASELINE = {
    "itsm.ws_order_instance": {
        "assignment_to": {"dataType": "bigint", "nullable": True},
        "short_description": {"dataType": "varchar(200)", "nullable": True},
        "number": {"dataType": "varchar(32)", "nullable": False},
    }
}
DRIFT = {
    "itsm.ws_order_instance": {
        "assignment_user_id": {"dataType": "bigint", "nullable": True},
        "short_description": {"dataType": "varchar(300)", "nullable": True},
        "number": {"dataType": "varchar(32)", "nullable": False},
        "watch_list": {"dataType": "text", "nullable": True},
    }
}


def test_incomplete_collection_does_not_report_dropped_columns() -> None:
    changes = compare_catalogs(BASELINE, None, collection_status="incomplete")
    assert changes == []


def test_rename_is_only_a_manual_candidate() -> None:
    changes = compare_catalogs(BASELINE, DRIFT, collection_status="complete")
    kinds = {item["kind"] for item in changes}
    assert "column_missing" in kinds
    assert "rename_candidate" in kinds
    assert "length_expanded" in kinds
    assert "column_added" in kinds
    rename = next(item for item in changes if item["kind"] == "rename_candidate")
    assert rename["autoReplace"] is False


def test_bound_missing_column_blocks_publish_and_sql_not_api() -> None:
    findings = drift_findings(
        compare_catalogs(BASELINE, DRIFT, collection_status="complete"),
        bindings=[{
            "propertyId": "prop-assignee",
            "tableId": "itsm.ws_order_instance",
            "columnName": "assignment_to",
            "queryRoute": "api",
        }],
    )
    missing = next(item for item in findings if item["kind"] == "column_missing")
    assert missing["blockPublish"] is True
    assert missing["blockSqlRead"] is True
    assert missing["blockApiRead"] is False


def test_catalog_never_classifies_type_or_nullability_change_as_safe_widening() -> None:
    baseline = {"orders": {
        "summary": {"dataType": "varchar(200)", "nullable": False},
        "identifier": {"dataType": "varchar(200)", "nullable": False},
    }}
    changed = {"orders": {
        "summary": {"dataType": "varchar(300)", "nullable": True},
        "identifier": {"dataType": "char(300)", "nullable": False},
    }}

    findings = compare_catalogs(baseline, changed, collection_status="complete")

    assert {item["kind"] for item in findings} == {"type_changed"}
    assert all(item["blockSqlRead"] and not item["blockApiRead"] for item in findings)
