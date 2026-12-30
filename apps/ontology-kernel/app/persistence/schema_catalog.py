"""Persist and read immutable catalog snapshots."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg.types.json import Jsonb

from app.adapters.sample.schema_catalog import sample_catalog
from app.model.draft_changes import GovernanceProblem
from app.model.schema_catalog import column_shape_compatible, compare_catalogs


def _ready(conn: Connection[TupleRow]) -> bool:
    return conn.execute("SELECT to_regclass('public.catalog_snapshot')").fetchone()[0] is not None


def collect_sample(conn: Connection[TupleRow], package_key: str, profile: str) -> dict[str, Any]:
    if not _ready(conn):
        raise GovernanceProblem("dependency_unavailable", "目录快照尚未迁移")
    try:
        status, tables, note = sample_catalog(profile)
    except ValueError as error:
        raise GovernanceProblem("validation_error", str(error)) from error
    previous = conn.execute(
        "SELECT complete_snapshot_id FROM catalog_cursor WHERE package_key = %s",
        (package_key,),
    ).fetchone()
    previous_id = previous[0] if previous else None
    snapshot_id = uuid4()
    conn.execute(
        """
        INSERT INTO catalog_snapshot (
          id, package_key, collection_status, profile, previous_complete_id, note
        ) VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (snapshot_id, package_key, status, profile, previous_id, note),
    )
    if status == "complete" and tables is not None:
        for table in tables:
            conn.execute(
                "INSERT INTO catalog_table (snapshot_id, table_id, name, comment) VALUES (%s, %s, %s, %s)",
                (snapshot_id, table["tableId"], table["name"], table.get("comment")),
            )
            for column in table["columns"]:
                conn.execute(
                    """
                    INSERT INTO catalog_column (
                      snapshot_id, table_id, column_id, name, data_type, nullable, comment, ordinal
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        snapshot_id, table["tableId"], column["columnId"], column["name"],
                        column["dataType"], column["nullable"], column.get("comment"), column["ordinal"],
                    ),
                )
        conn.execute(
            """
            INSERT INTO catalog_cursor (package_key, complete_snapshot_id, last_observation_id)
            VALUES (%s, %s, %s)
            ON CONFLICT (package_key) DO UPDATE
              SET complete_snapshot_id = EXCLUDED.complete_snapshot_id,
                  last_observation_id = EXCLUDED.last_observation_id
            """,
            (package_key, snapshot_id, snapshot_id),
        )
        current_id = snapshot_id
    else:
        conn.execute(
            """
            INSERT INTO catalog_cursor (package_key, complete_snapshot_id, last_observation_id)
            VALUES (%s, %s, %s)
            ON CONFLICT (package_key) DO UPDATE
              SET last_observation_id = EXCLUDED.last_observation_id
            """,
            (package_key, previous_id, snapshot_id),
        )
        current_id = previous_id
    _invalidate_incompatible_reports(conn, package_key)
    return {
        "packageKey": package_key,
        "observationId": str(snapshot_id),
        "snapshotId": str(current_id) if current_id else None,
        "collectionStatus": status,
        "note": note,
        "environment": "sample",
    }


def current_complete_id(conn: Connection[TupleRow], package_key: str) -> UUID | None:
    if not _ready(conn):
        return None
    row = conn.execute(
        "SELECT complete_snapshot_id FROM catalog_cursor WHERE package_key = %s",
        (package_key,),
    ).fetchone()
    return row[0] if row else None


def list_tables(conn: Connection[TupleRow], package_key: str) -> dict[str, Any]:
    snapshot_id = current_complete_id(conn, package_key)
    last = None
    if _ready(conn):
        last = conn.execute(
            """
            SELECT s.collection_status, s.observed_at
            FROM catalog_cursor c
            JOIN catalog_snapshot s ON s.id = c.last_observation_id
            WHERE c.package_key = %s
            """,
            (package_key,),
        ).fetchone()
    items = []
    observed = None
    if snapshot_id:
        observed = conn.execute(
            "SELECT observed_at FROM catalog_snapshot WHERE id = %s", (snapshot_id,),
        ).fetchone()
        items = [
            {"tableId": table_id, "name": name, "comment": comment, "snapshotId": str(snapshot_id)}
            for table_id, name, comment in conn.execute(
                "SELECT table_id, name, comment FROM catalog_table WHERE snapshot_id = %s ORDER BY name",
                (snapshot_id,),
            )
        ]
    return {
        "packageKey": package_key,
        "snapshotId": str(snapshot_id) if snapshot_id else None,
        "observedAt": observed[0].isoformat() if observed else None,
        "collectionStatus": last[0] if last else "uncollected",
        "items": items,
        "nextCursor": None,
        "environment": "sample",
    }


def get_table(conn: Connection[TupleRow], table_id: str, snapshot_id: UUID) -> dict[str, Any]:
    table = conn.execute(
        "SELECT table_id, name, comment FROM catalog_table WHERE snapshot_id = %s AND table_id = %s",
        (snapshot_id, table_id),
    ).fetchone()
    if table is None:
        raise GovernanceProblem("not_found", "目录快照中没有这张表")
    columns = [
        {
            "columnId": column_id,
            "name": name,
            "dataType": data_type,
            "nullable": nullable,
            "comment": comment,
            "tableId": table_id,
        }
        for column_id, name, data_type, nullable, comment in conn.execute(
            """
            SELECT column_id, name, data_type, nullable, comment
            FROM catalog_column WHERE snapshot_id = %s AND table_id = %s
            ORDER BY ordinal
            """,
            (snapshot_id, table_id),
        )
    ]
    observed = conn.execute(
        "SELECT observed_at, collection_status FROM catalog_snapshot WHERE id = %s",
        (snapshot_id,),
    ).fetchone()
    return {
        "tableId": table[0],
        "name": table[1],
        "comment": table[2],
        "snapshotId": str(snapshot_id),
        "observedAt": observed[0].isoformat() if observed else None,
        "collectionStatus": observed[1] if observed else None,
        "columns": columns,
    }


def _table_map(conn: Connection[TupleRow], snapshot_id: UUID) -> dict[str, dict[str, dict[str, Any]]]:
    tables: dict[str, dict[str, dict[str, Any]]] = {}
    for table_id, name, data_type, nullable in conn.execute(
        "SELECT table_id, name, data_type, nullable FROM catalog_column WHERE snapshot_id = %s",
        (snapshot_id,),
    ):
        tables.setdefault(table_id, {})[name] = {"dataType": data_type, "nullable": nullable}
    return tables


def require_current_column(
    conn: Connection[TupleRow], package_key: str, table_id: str, snapshot_id: str, column_id: str,
) -> dict[str, Any]:
    current = current_complete_id(conn, package_key)
    last = conn.execute(
        """
        SELECT s.collection_status FROM catalog_cursor c
        JOIN catalog_snapshot s ON s.id = c.last_observation_id
        WHERE c.package_key = %s
        """,
        (package_key,),
    ).fetchone()
    if current is None or last is None or last[0] != "complete" or str(current) != str(snapshot_id):
        raise GovernanceProblem("catalog_stale", "目录快照已过期或采集未完成")
    row = conn.execute(
        """
        SELECT name, data_type FROM catalog_column
        WHERE snapshot_id = %s AND table_id = %s AND column_id = %s
        """,
        (current, table_id, column_id),
    ).fetchone()
    if row is None:
        raise GovernanceProblem("catalog_stale", "当前完整快照中没有该列")
    return {"columnName": row[0], "dataType": row[1]}


def require_compatible_published_columns(
    conn: Connection[TupleRow], package_key: str, bindings: list[dict[str, Any]],
) -> None:
    """Check frozen refs against one current observation; no working-copy data is used."""
    rows = conn.execute(
        """
        SELECT old.data_type, old.nullable, current.data_type, current.nullable
        FROM catalog_cursor c
        JOIN catalog_snapshot last ON last.id = c.last_observation_id
          AND last.package_key = c.package_key AND last.collection_status = 'complete'
          AND last.id = c.complete_snapshot_id
        CROSS JOIN jsonb_to_recordset(%s) AS ref(
          "snapshotId" uuid, "tableId" text, "columnId" text, "columnName" text
        )
        JOIN catalog_snapshot frozen ON frozen.id = ref."snapshotId"
          AND frozen.package_key = c.package_key AND frozen.collection_status = 'complete'
        JOIN catalog_column old ON old.snapshot_id = frozen.id
          AND old.table_id = ref."tableId" AND old.column_id = ref."columnId"
          AND old.name = ref."columnName"
        JOIN catalog_column current ON current.snapshot_id = last.id
          AND current.table_id = old.table_id AND current.column_id = old.column_id
          AND current.name = old.name
        WHERE c.package_key = %s
        """,
        (Jsonb(bindings), package_key),
    ).fetchall()
    if not bindings or len(rows) != len(bindings) or any(
        not column_shape_compatible(*row) for row in rows
    ):
        raise GovernanceProblem("catalog_stale", "最新目录未确认已上线的中台 SQL 映射，已停止此路读取")


def _physical_refs(snapshot: dict) -> list[dict]:
    return [item for item in snapshot.get("dataBindings", []) if item.get("tableId")]


def _invalidate_incompatible_reports(conn: Connection[TupleRow], package_key: str) -> None:
    rows = conn.execute("""
        SELECT v.id, m.snapshot_json FROM validation_run v
        JOIN validation_member m ON m.validation_id = v.id
        JOIN package p ON p.id = m.package_id
        JOIN draft d ON d.id = m.draft_id AND d.etag = m.etag
        WHERE v.invalidated_at IS NULL AND NOT v.block_publish
          AND p.package_key = %s AND d.status <> 'released'
    """, (package_key,)).fetchall()
    for run_id, snapshot in rows:
        bindings = _physical_refs(snapshot)
        if not bindings:
            continue
        try:
            require_compatible_published_columns(conn, package_key, bindings)
        except GovernanceProblem as problem:
            if problem.code != "catalog_stale":
                raise
            conn.execute("UPDATE validation_run SET invalidated_at = now() WHERE id = %s", (run_id,))


def require_validated_catalog(conn: Connection[TupleRow], package_key: str, snapshot: dict) -> None:
    bindings = _physical_refs(snapshot)
    if not bindings:
        return
    try:
        # Hold the observation steady until the publication transaction commits.
        conn.execute("SELECT 1 FROM catalog_cursor WHERE package_key = %s FOR SHARE", (package_key,)).fetchone()
        require_compatible_published_columns(conn, package_key, bindings)
    except GovernanceProblem as problem:
        raise GovernanceProblem("publish_blocked", "目录引用已变化或无法确认，请重新检查后发布") from problem


def list_bindings(conn: Connection[TupleRow], package_key: str) -> list[dict[str, Any]]:
    if conn.execute("SELECT to_regclass('public.data_binding')").fetchone()[0] is None:
        return []
    if conn.execute(
        "SELECT 1 FROM information_schema.columns WHERE table_name = 'data_binding' AND column_name = 'table_id'"
    ).fetchone() is None:
        return []
    from app.persistence.draft_model import find_working_draft
    from app.persistence.query_routes import load_query_routes
    from app.runtime.read_routing import resolve_query_route

    try:
        draft = find_working_draft(conn, package_key)
    except GovernanceProblem as problem:
        if problem.code != "not_found":
            raise
        return []
    rows = conn.execute(
        """
        SELECT b.target_id, b.table_id, b.column_name, b.column_id, b.snapshot_id, owner.owner_type_id,
               owner.local_name, type_el.local_name
        FROM draft_element h
        JOIN element_revision r ON r.id = h.revision_id AND r.deleted_at IS NULL
        JOIN data_binding b ON b.revision_id = r.id
        LEFT JOIN element owner ON owner.id = b.target_id
        LEFT JOIN element type_el ON type_el.id = owner.owner_type_id
        WHERE h.draft_id = %s AND b.table_id IS NOT NULL
        """,
        (draft.id,),
    ).fetchall()
    routes = {"queryRoutes": [
        {**item, "packageKey": package_key} for item in load_query_routes(conn, draft.id)
    ]}
    return [
        {"propertyId": str(target_id), "propertyName": property_name, "objectTypeId": str(owner_type_id),
         "objectLocalName": type_name, "tableId": table_id, "columnName": column_name, "columnId": column_id,
         "snapshotId": str(snapshot_id) if snapshot_id else None,
         "draftChannel": resolve_query_route(routes, str(owner_type_id), package_key)}
        for target_id, table_id, column_name, column_id, snapshot_id, owner_type_id, property_name, type_name in rows
    ]


def _active_bindings(conn: Connection[TupleRow], package_key: str) -> tuple[dict | None, list[dict]]:
    from app.runtime.read_routing import resolve_query_route
    from app.runtime.registry import load_active_registry

    try:
        registry = load_active_registry(conn)
    except GovernanceProblem as problem:
        if problem.code not in {"not_found", "dependency_unavailable", "release_changed"}:
            raise
        return None, []
    bindings = []
    for binding in registry.get("dataBindings", []):
        if binding.get("packageKey") != package_key or not binding.get("tableId"):
            continue
        type_id, target_id = binding.get("ownerTypeId"), binding.get("targetId")
        if type_id not in registry["types"] or resolve_query_route(registry, type_id, package_key) != "sql":
            continue
        bindings.append({
            **binding, "propertyId": target_id, "objectTypeId": type_id,
            "propertyName": registry["properties"].get(target_id, {}).get("localName"),
            "objectLocalName": registry["types"][type_id]["localName"],
        })
    return registry, bindings


def _reference_changes(
    conn: Connection[TupleRow], current: dict, draft_bindings: list[dict], active_bindings: list[dict],
) -> list[dict]:
    deltas: dict[str | None, list[dict]] = {}
    findings: dict[tuple, dict] = {}
    for bindings, scope in ((draft_bindings, "draft"), (active_bindings, "live")):
        for binding in bindings:
            ref = binding.get("snapshotId")
            if ref not in deltas:
                frozen = _table_map(conn, UUID(ref)) if ref else None
                deltas[ref] = compare_catalogs(frozen, current, collection_status="complete")
            for delta in deltas[ref]:
                if delta["tableId"] != binding["tableId"] or (
                    delta["kind"] != "table_unseen" and delta.get("columnName") != binding["columnName"]
                ):
                    continue
                if delta["kind"] == "table_unseen":
                    delta = {**delta, "columnName": binding["columnName"]}
                key = (delta["kind"], delta["tableId"], delta["columnName"], binding["propertyId"])
                finding = findings.setdefault(key, {
                    **delta, **{k: binding.get(k) for k in ("propertyId", "propertyName", "objectTypeId", "objectLocalName")},
                    "blockPublish": False, "blockSqlRead": False, "blockApiRead": False,
                })
                if delta["kind"] in {"table_unseen", "column_missing", "rename_candidate", "type_changed"}:
                    finding["blockPublish" if scope == "draft" else "blockSqlRead"] = True
    return list(findings.values())


def list_drifts(conn: Connection[TupleRow], package_key: str) -> dict[str, Any]:
    snapshot_id = current_complete_id(conn, package_key)
    last = None
    previous_id = None
    if snapshot_id:
        row = conn.execute(
            "SELECT previous_complete_id, collection_status FROM catalog_snapshot WHERE id = %s",
            (snapshot_id,),
        ).fetchone()
        previous_id = row[0] if row else None
        last = conn.execute(
            """
            SELECT s.collection_status FROM catalog_cursor c
            JOIN catalog_snapshot s ON s.id = c.last_observation_id
            WHERE c.package_key = %s
            """,
            (package_key,),
        ).fetchone()
    status = last[0] if last else "uncollected"
    previous = _table_map(conn, previous_id) if previous_id else None
    current = _table_map(conn, snapshot_id) if snapshot_id else None
    # Complete observations are the sole structural comparison source.
    draft_bindings = list_bindings(conn, package_key)
    live, active_bindings = _active_bindings(conn, package_key)
    findings = _reference_changes(conn, current, draft_bindings, active_bindings) if current is not None else []
    from app.runtime.read_routing import resolve_query_route

    draft_channels = {item["objectTypeId"]: item["draftChannel"] for item in draft_bindings}
    for item in findings:
        type_id = item["objectTypeId"]
        item["draftChannel"] = draft_channels.get(type_id, "api")
        item["liveChannel"] = (
            resolve_query_route(live, type_id, package_key) if live and type_id in live["types"] else "unpublished"
        )
    keys = {(item["kind"], item["tableId"], item["columnName"]) for item in findings}
    findings.extend(
        {**item, "blockPublish": False, "blockSqlRead": False, "blockApiRead": False}
        for item in compare_catalogs(previous, current, collection_status="complete")
        if (item["kind"], item["tableId"], item.get("columnName")) not in keys
    )
    if status not in {"complete", "uncollected"}:
        findings.append({
            "kind": "collection_incomplete",
            "blockPublish": bool(draft_bindings),
            "blockSqlRead": bool(active_bindings),
            "blockApiRead": False,
            "autoReplace": False,
        })
    return {
        "packageKey": package_key,
        "snapshotId": str(snapshot_id) if snapshot_id else None,
        "collectionStatus": status,
        "items": findings,
        "nextCursor": None,
    }


def blocking_publish(conn: Connection[TupleRow], package_key: str) -> list[dict[str, Any]]:
    return [item for item in list_drifts(conn, package_key)["items"] if item.get("blockPublish")]
