"""Project portable, non-instance definitions from one consistent model view."""

from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow

from app.model.draft_changes import GovernanceProblem
from app.persistence import draft_model
from app.release.history import frozen_interfaces, snapshot_for_release_set
from app.release.snapshot import load_member_snapshot


def export_visible(conn: Connection[TupleRow], visible: set[str], selected: dict) -> dict[str, Any]:
    set_id = selected.get("releaseSetId")
    if set_id:
        keys = conn.execute("""
            SELECT p.package_key FROM release_set_member m JOIN package p ON p.id = m.package_id
            WHERE m.release_set_id = %s AND p.package_key = ANY(%s) ORDER BY p.package_key
        """, (UUID(set_id), sorted(visible))).fetchall()
        snapshots = [snapshot_for_release_set(conn, UUID(set_id), key) for (key,) in keys]
    else:
        snapshots = [load_member_snapshot(conn, draft.id) for draft in draft_model.list_live_packages(conn)
                     if draft.package_key in visible]
    return {
        "schemaVersion": 1,
        **_fields(selected, "releaseSetId"),
        "packages": [export_document(conn, snapshot, visible) for snapshot in snapshots],
    }


def _fields(row: dict, *names: str) -> dict:
    return {name: row[name] for name in names if name in row and row[name] is not None}


def _execution_rows(conn: Connection[TupleRow], snapshot: dict) -> tuple[list[dict], list[dict], list[dict]]:
    ids = [UUID(item["revisionId"]) for item in snapshot["revisions"]
           if item["kind"] in {"function", "action", "business_rule"}]
    if not ids:
        return [], [], []
    rows = conn.execute("""
        SELECT e.local_name, r.label, f.adapter, f.param_schema, f.result_schema,
               f.roles, f.bind_type_ids, f.side_effect, f.timeout_ms
        FROM function_def f JOIN element_revision r ON r.id = f.revision_id
        JOIN element e ON e.id = r.element_id
        WHERE r.id = ANY(%s) ORDER BY e.local_name
    """, (ids,)).fetchall()
    functions = [{
        "localName": name, "label": label, "adapter": adapter, "paramSchema": params,
        "resultSchema": result, "roles": roles, "bindTypeIds": targets,
        "sideEffect": side_effect, "timeoutMs": timeout,
    } for name, label, adapter, params, result, roles, targets, side_effect, timeout in rows]
    rows = conn.execute("""
        SELECT e.local_name, r.label, a.adapter, a.param_schema, a.result_schema,
               a.roles, a.bind_type_ids, a.risk, a.rule_ids
        FROM action_def a JOIN element_revision r ON r.id = a.revision_id
        JOIN element e ON e.id = r.element_id
        WHERE r.id = ANY(%s) ORDER BY e.local_name
    """, (ids,)).fetchall()
    actions = [{
        "localName": name, "label": label, "adapter": adapter, "paramSchema": params,
        "resultSchema": result, "roles": roles, "bindTypeIds": targets,
        "risk": risk, "ruleIds": rules,
    } for name, label, adapter, params, result, roles, targets, risk, rules in rows]
    rows = conn.execute("""
        SELECT e.local_name, r.label, b.evaluator, b.input_map, b.reason_code, b.evidence_fields
        FROM business_rule b JOIN element_revision r ON r.id = b.revision_id
        JOIN element e ON e.id = r.element_id
        WHERE r.id = ANY(%s) ORDER BY e.local_name
    """, (ids,)).fetchall()
    rules = [{
        "localName": name, "label": label, "evaluator": evaluator, "inputMap": input_map,
        "reasonCode": reason, "evidenceFields": evidence,
    } for name, label, evaluator, input_map, reason, evidence in rows]
    return functions, actions, rules


def _referenced_ids(snapshot: dict, functions: list[dict], actions: list[dict]) -> set[UUID]:
    return {
        UUID(str(value))
        for group in (
            [value for row in snapshot["objectTypes"] for value in row.get("interfaces", [])],
            [row["ownerTypeId"] for row in snapshot["properties"]],
            [row[key] for row in snapshot["linkTypes"] for key in ("sourceTypeId", "targetTypeId", "inverseLinkId") if row.get(key)],
            [row["targetId"] for row in snapshot.get("constraints", [])],
            [value for row in functions + actions for value in row["bindTypeIds"]],
            [value for row in actions for value in row["ruleIds"]],
        )
        for value in group
    }


def _names(conn: Connection[TupleRow], ids: set[UUID], visible: set[str]) -> dict[str, str]:
    rows = conn.execute("""
        SELECT e.id, p.package_key, e.local_name, owner.local_name
        FROM element e JOIN package p ON p.id = e.package_id
        LEFT JOIN element owner ON owner.id = e.owner_type_id
        WHERE e.id = ANY(%s::uuid[]) AND p.package_key = ANY(%s)
    """, (list(ids), sorted(visible))).fetchall()
    if len(rows) != len(ids):
        raise GovernanceProblem("impact_blocked", "结构含不可见的引用，不能导出该定义")
    return {
        str(item): f"{package}:{owner}.{name}" if owner else f"{package}:{name}"
        for item, package, name, owner in rows
    }


def export_document(conn: Connection[TupleRow], snapshot: dict, visible: set[str]) -> dict[str, Any]:
    functions, actions, rules = _execution_rows(conn, snapshot)
    names = _names(conn, _referenced_ids(snapshot, functions, actions), visible)
    return {
        "schemaVersion": 1,
        "packageKey": snapshot["packageKey"],
        **_fields(snapshot, "releaseSetId"),
        "imports": snapshot.get("imports", []),
        "objectTypes": [{
            **_fields(row, "localName", "label", "primaryKey", "colorToken", "definition"),
            "interfaces": [names[ref] for ref in row.get("interfaces", [])],
        } for row in snapshot["objectTypes"]],
        "properties": [{
            **_fields(row, "localName", "label", "dataType", "required", "enumValues"),
            "ownerLocalName": names[row["ownerTypeId"]].split(":", 1)[1],
        } for row in snapshot["properties"]],
        "linkTypes": [ _export_link(row, names) for row in snapshot["linkTypes"] ],
        "interfaces": [_fields(row, "localName", "label", "requiredProps", "requiredLinks", "builtin")
                       for row in frozen_interfaces(conn, snapshot)],
        "constraints": [{
            **_fields(row, "localName", "label", "targetKind", "constraintKind", "payload"),
            "targetRef": names[row["targetId"]],
        } for row in snapshot.get("constraints", [])],
        "functions": [_export_capability(row, names) for row in functions],
        "actions": [_export_capability(row, names) for row in actions],
        "businessRules": rules,
    }


def _export_link(row: dict, names: dict[str, str]) -> dict:
    return {
        **_fields(row, "localName", "label", "cardinality", "directed", "temporal"),
        "sourceRef": names[row["sourceTypeId"]],
        "targetRef": names[row["targetTypeId"]],
        **({"inverseRef": names[row["inverseLinkId"]]} if row.get("inverseLinkId") else {}),
    }


def _export_capability(row: dict, names: dict[str, str]) -> dict:
    return {
        **_fields(row, "localName", "label", "adapter", "paramSchema", "resultSchema", "roles", "sideEffect", "timeoutMs", "risk"),
        "bindTypeRefs": [names[str(ref)] for ref in row["bindTypeIds"]],
        **({"ruleRefs": [names[str(ref)] for ref in row["ruleIds"]]} if "ruleIds" in row else {}),
    }
