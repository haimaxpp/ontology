"""Isolated package registration, structure export/import and AI candidates."""

from __future__ import annotations

import re
from typing import Any, Protocol
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from pydantic import ValidationError

from app.governance import ConnectionFactory, DraftChanges, _transaction
from app.model.candidate_operations import candidate_operations
from app.model.draft_changes import GovernancePrincipal, GovernanceProblem
from app.model.incident_fields import ASSIGNEE_KEYS, REPORTER_KEYS
from app.model.local_material import LocalMaterialGenerator
from app.model.structure_import import MAX_DEFINITIONS, StructureBundle, StructureDocument
from app.modeling import visible_model_packages
from app.persistence import candidate_review
from app.persistence import draft_model as store
from app.persistence.draft_change_scope import find_draft, lock_draft_scope
from app.persistence.schema_catalog import current_complete_id, get_table, list_tables
from app.release.compiler import compile_package
from app.release.history import published_snapshot
from app.release.snapshot import load_member_snapshot
from app.structure_export import export_document, export_visible

PACKAGE_KEY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
RESERVED = {"owl", "rdfs", "sh", "core", "itsm"}
MAX_TEXT = 8000
MAX_SOURCES = 8
MAX_SOURCE_QUOTE = 240
TABLE_OBJECTS = {
    "ws_order_instance": {
        "localName": "Incident",
        "label": "故障单",
        "primaryKey": "ticketNo",
        "columns": {
            "number": ("ticketNo",),
            "short_description": ("summary", "title", "shortDescription"),
            "assignment_to": (*reversed(ASSIGNEE_KEYS), "assignmentTo"),
            "reporter_by": (*reversed(REPORTER_KEYS), "reporterBy"),
        },
        "sourceOnlyColumns": frozenset({"type", "assignment_user_id"}),
        "dataTypes": {"assignment_to": "string", "reporter_by": "string"},
    },
    "sc_catalog": {
        "localName": "ServiceCatalog",
        "label": "服务目录",
        "primaryKey": "catalogId",
        "columns": {"sys_id": ("catalogId",), "name": ("name",)},
    },
    "ws_incident": {
        "localName": "Incident",
        "label": "故障单",
        "primaryKey": "ticketNo",
        "columns": {"number": ("ticketNo",), "category": ("category",)},
    },
}


class CandidateGenerator(Protocol):
    def generate(self, text: str, goal: str | None) -> list[dict[str, Any]]:
        ...


class ExchangeService:
    def __init__(
        self,
        connect: ConnectionFactory,
        principal: GovernancePrincipal,
        changes: DraftChanges,
        generator: CandidateGenerator | None = None,
    ) -> None:
        self.connect = connect
        self.principal = principal
        self.changes = changes
        self.generator = generator if generator is not None else LocalMaterialGenerator()

    def create_package(self, body: dict[str, Any]) -> dict[str, Any]:
        self.principal.require_engineer()
        package_key = str(body.get("packageKey") or "")
        label = str(body.get("label") or "").strip()
        maintainer = str(body.get("maintainerKey") or "").strip()
        scope = str(body.get("scope") or "").strip() or None
        try:
            core_draft_id = UUID(str(body.get("coreDraftId")))
        except (TypeError, ValueError) as exc:
            raise GovernanceProblem("validation_error", "必须提供可引用的 Core 草稿") from exc
        if not PACKAGE_KEY.fullmatch(package_key) or package_key in RESERVED:
            raise GovernanceProblem("validation_error", "包键不合法或为保留键")
        if not label or not maintainer:
            raise GovernanceProblem("validation_error", "必须提供显示名和维护方")
        if scope and len(scope) > 120:
            raise GovernanceProblem("validation_error", "业务范围过长")
        with _transaction(self.connect) as conn:
            if conn.execute("SELECT 1 FROM package WHERE package_key = %s", (package_key,)).fetchone():
                raise GovernanceProblem("package_conflict", "包键已占用")
            core = conn.execute("""
                SELECT d.id, p.package_key FROM draft d JOIN package p ON p.id = d.package_id
                WHERE d.id = %s AND p.package_key = 'core' AND d.status <> 'released'
            """, (core_draft_id,)).fetchone()
            if core is None:
                raise GovernanceProblem("validation_error", "必须引用当前 Core 草稿")
            package_id = uuid4()
            draft_id = uuid4()
            conn.execute(
                """
                INSERT INTO package (id, space, package_key, namespace, label, maintainer_key, scope)
                VALUES (%s, 'domain', %s, %s, %s, %s, %s)
                """,
                (package_id, package_key, f"https://omp.local/ontology/{package_key}#", label, maintainer, scope),
            )
            conn.execute(
                "INSERT INTO draft (id, package_id, status, etag) VALUES (%s, %s, 'editing', 1)",
                (draft_id, package_id),
            )
            conn.execute(
                """
                INSERT INTO draft_import (draft_id, imported_package_id, imported_draft_id)
                SELECT %s, p.id, %s FROM package p WHERE p.package_key = 'core'
                """,
                (draft_id, core_draft_id),
            )
            conn.execute(
                """
                INSERT INTO local_user_package (user_id, package_key)
                VALUES (%s, %s)
                ON CONFLICT DO NOTHING
                """,
                (UUID(self.principal.actor_id), package_key),
            )
            conn.execute(
                """
                INSERT INTO governance_audit (actor_id, trace_id, event_type, draft_id, outcome, detail)
                VALUES (%s, %s, 'package_created', %s, 'success', %s)
                """,
                (self.principal.actor_id, str(uuid4()), draft_id, Jsonb({"packageKey": package_key})),
            )
        return {"packageKey": package_key, "draftId": str(draft_id), "etag": 1, "imports": ["core"]}

    def export_package(
        self, package_key: str, fmt: str, mode: str = "draft", release_set_id: UUID | None = None,
        *, scope: str = "package",
    ) -> dict[str, Any] | bytes:
        self.principal.require_model_reader()
        if fmt not in {"model", "owl", "shacl"} or scope not in {"package", "visible"}:
            raise GovernanceProblem("validation_error", "不支持的导出格式或范围")
        if scope == "visible" and fmt != "model":
            raise GovernanceProblem("validation_error", "OWL 和 SHACL 派生文件按包导出")
        if mode not in {"draft", "release"} or (release_set_id and mode != "release"):
            raise GovernanceProblem("validation_error", "集合只能用于发布快照导出")
        with _transaction(self.connect) as conn:
            visible = visible_model_packages(conn, self.principal)
            if package_key not in visible:
                raise GovernanceProblem("not_authorized", "当前主体看不到该包")
            if mode == "release":
                snapshot = published_snapshot(conn, package_key, release_set_id)
            else:
                snapshot = load_member_snapshot(conn, store.find_working_draft(conn, package_key).id)
            if scope == "visible":
                return export_visible(conn, visible, snapshot)
            if fmt == "model":
                return export_document(conn, snapshot, visible)
        draft_id = UUID(snapshot["draftId"])
        files = compile_package(
            package_key=package_key,
            namespace=snapshot["namespace"],
            snapshot=snapshot,
            report={"items": []},
            release_id=UUID(snapshot.get("releaseId") or snapshot["draftId"]),
            version=mode,
            draft_id=draft_id,
            etag=snapshot["etag"],
            validation_id=draft_id,
            depends_on={},
            created_at="",
        )
        return files["model.owl"] if fmt == "owl" else files["shapes.ttl"]

    def import_model(
        self, package_key: str, payload: dict[str, Any], etag: int | None = None,
    ) -> dict[str, Any]:
        self.principal.require_package(package_key)
        try:
            if "packages" in payload:
                bundle = StructureBundle.model_validate(payload)
                matching = [item for item in bundle.packages if item.get("packageKey") == package_key]
                if len(matching) != 1:
                    raise GovernanceProblem("validation_error", "导出集合中须有且只有一个目标包结构")
                payload = matching[0]
            document = StructureDocument.model_validate(payload)
            operations = document.operations()
        except ValidationError as exc:
            field = ".".join(str(part) for part in exc.errors(include_input=False)[0]["loc"])[:120]
            raise GovernanceProblem("validation_error", f"结构 JSON 字段不正确：{field}") from exc
        if document.packageKey != package_key:
            raise GovernanceProblem("validation_error", "结构 JSON 包键与目标草稿不匹配")
        if not 1 <= len(operations) <= MAX_DEFINITIONS:
            raise GovernanceProblem("validation_error", f"每次必须导入 1 至 {MAX_DEFINITIONS} 条定义")
        with _transaction(self.connect) as conn:
            draft = store.find_working_draft(conn, package_key)
        return self.changes.preview_model_batch(
            package_key, draft.id, operations, source="import", expected_etag=etag,
        )

    def generate_candidates(self, body: dict[str, Any], etag: int) -> dict[str, Any]:
        package_key = str(body.get("packageKey") or "")
        self.principal.require_package(package_key)
        try:
            draft_id = UUID(str(body.get("draftId")))
        except (TypeError, ValueError) as exc:
            raise GovernanceProblem("validation_error", "必须提供 draftId") from exc
        has_source = "source" in body and body.get("source") is not None
        has_sources = "sources" in body and body.get("sources") is not None
        if has_source and has_sources:
            raise GovernanceProblem("validation_error", "source 与 sources 必须二选一")
        if not has_source and not has_sources:
            raise GovernanceProblem("validation_error", "必须提供材料来源")
        goal = str(body.get("goal") or "").strip() or None
        if goal and len(goal) > 160:
            raise GovernanceProblem("validation_error", "目标说明过长")
        task_kind = str(body.get("taskKind") or "create")
        if task_kind not in {"create", "update"}:
            raise GovernanceProblem("validation_error", "taskKind 只允许 create 或 update")
        with _transaction(self.connect) as conn:
            if conn.execute("SELECT to_regclass('public.ai_candidate_batch')").fetchone()[0] is None:
                raise GovernanceProblem("dependency_unavailable", "尚未配置候选存储")
            draft = store.find_working_draft(conn, package_key)
            if draft.id != draft_id or draft.etag != etag:
                raise GovernanceProblem("draft_conflict", "草稿已变化", etag=draft.etag)
            generated, source_ref, signature = _build_generation(
                conn, self.generator, package_key, draft, body, has_source, has_sources, goal, task_kind,
                self.principal.actor_id,
            )
            batch_id = uuid4()
            if _has_signature_column(conn):
                conn.execute(
                    """
                    INSERT INTO ai_candidate_batch (
                      id, draft_id, base_etag, import_snapshot, actor_id, source_ref, goal, status, signature
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'ready', %s)
                    """,
                    (
                        batch_id, draft_id, etag, Jsonb({"imports": store.draft_imports(conn, draft_id)}),
                        self.principal.actor_id, Jsonb(source_ref), goal, Jsonb(signature),
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO ai_candidate_batch (
                      id, draft_id, base_etag, import_snapshot, actor_id, source_ref, goal, status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'ready')
                    """,
                    (
                        batch_id, draft_id, etag, Jsonb({"imports": store.draft_imports(conn, draft_id)}),
                        self.principal.actor_id, Jsonb(source_ref), goal,
                    ),
                )
            assigned = []
            id_map: dict[str, str] = {}
            for item in generated:
                candidate_id = str(uuid4())
                id_map[item["tempId"]] = candidate_id
                assigned.append((candidate_id, item))
            candidates = []
            for candidate_id, item in assigned:
                depends = [id_map[dep] for dep in item.get("dependsOn") or [] if dep in id_map]
                payload = dict(item.get("payload") or {})
                plan = payload.get("bindingPlan")
                if isinstance(plan, dict):
                    fields = []
                    for field in plan.get("fields") or []:
                        ref = str(field.get("propertyRef") or "")
                        fields.append({**field, "propertyRef": id_map.get(ref, ref)})
                    payload["bindingPlan"] = {**plan, "fields": fields}
                conn.execute(
                    """
                    INSERT INTO ai_candidate (
                      id, batch_id, kind, qualified_name, payload, source_span, depends_on_candidate_ids, status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending')
                    """,
                    (
                        UUID(candidate_id), batch_id, item["kind"], item.get("qualifiedName"),
                        Jsonb(payload), Jsonb(item.get("sourceSpan") or {}),
                        [UUID(dep) for dep in depends],
                    ),
                )
                candidates.append({
                    "candidateId": candidate_id,
                    "kind": item["kind"],
                    "qualifiedName": item.get("qualifiedName"),
                    "payload": payload,
                    "sourceSpan": item.get("sourceSpan") or {},
                    "dependsOnCandidateIds": depends,
                    "status": "pending",
                    "acceptability": item.get("acceptability") or "ready",
                })
        return {
            "batchId": str(batch_id),
            "packageKey": package_key,
            "draftId": str(draft_id),
            "baseEtag": etag,
            "status": "ready",
            "goal": goal,
            "taskKind": task_kind,
            "candidates": candidates,
        }

    def list_batches(self, package_key: str | None = None) -> dict[str, Any]:
        visible = self.principal.writable_packages
        packages = visible if package_key is None else visible & {package_key}
        with _transaction(self.connect) as conn:
            return {"items": candidate_review.batch_summaries(conn, self.principal.actor_id, packages)}

    def get_batch(self, batch_id: UUID) -> dict[str, Any]:
        with _transaction(self.connect) as conn:
            batches = candidate_review.batch_summaries(
                conn, self.principal.actor_id, self.principal.writable_packages, batch_id=batch_id,
            )
            if not batches:
                raise GovernanceProblem("not_found", "候选批次不存在")
            batch = batches[0]
            rows = conn.execute(
                """
                SELECT id, kind, payload, status, source_span, depends_on_candidate_ids, qualified_name
                FROM ai_candidate WHERE batch_id = %s ORDER BY kind, qualified_name
                """,
                (batch_id,),
            ).fetchall()
        states = candidate_review.review_states((row[0], row[3], row[5]) for row in rows)
        return {
            **batch,
            "candidates": [{
                "candidateId": str(row[0]),
                "kind": row[1],
                "payload": row[2],
                "status": row[3],
                "sourceSpan": row[4],
                "dependsOnCandidateIds": [str(item) for item in (row[5] or [])],
                "qualifiedName": row[6],
                "acceptability": "stale" if row[3] == "pending" and batch["status"] == "stale" else states[str(row[0])],
            } for row in rows],
        }

    def reject_candidate(self, batch_id: UUID, candidate_id: UUID, etag: int | None) -> dict[str, Any]:
        self.principal.require_engineer()
        with _transaction(self.connect) as conn:
            batch = conn.execute("""
                SELECT draft_id FROM ai_candidate_batch WHERE id = %s AND actor_id = %s
            """, (batch_id, self.principal.actor_id)).fetchone()
            if batch is None:
                raise GovernanceProblem("not_found", "候选批次不存在")
            draft = find_draft(conn, batch[0])
            self.principal.require_package(draft.package_key)
            scope = lock_draft_scope(conn, draft.id)
            if (scope.target.status not in {"editing", "publishable"}
                or store.find_working_draft(conn, draft.package_key).id != draft.id
                or (etag is not None and etag != scope.target.etag)):
                raise GovernanceProblem("draft_conflict", "候选草稿已变化，请重新打开任务", etag=scope.target.etag)
            candidate_review.check_selection(
                conn, candidate_review.CandidateSelection(batch_id, (candidate_id,)), draft_id=draft.id,
                package_key=draft.package_key, etag=scope.target.etag, actor_id=self.principal.actor_id,
            )
            conn.execute("""
                UPDATE ai_candidate SET status = 'rejected' WHERE id = %s AND batch_id = %s AND status = 'pending'
            """, (candidate_id, batch_id))
        return {"candidateId": str(candidate_id), "status": "rejected"}

    def accept_candidates(self, batch_id: UUID, candidate_ids: list[UUID], etag: int) -> dict[str, Any]:
        if not candidate_ids:
            raise GovernanceProblem("validation_error", "必须选择候选")
        unique_ids = list(dict.fromkeys(candidate_ids))
        if len(unique_ids) != len(candidate_ids):
            raise GovernanceProblem("validation_error", "候选 ID 必须去重")
        with _transaction(self.connect) as conn:
            batch = conn.execute(
                "SELECT draft_id, base_etag, actor_id, status, source_ref FROM ai_candidate_batch WHERE id = %s",
                (batch_id,),
            ).fetchone()
            if batch is None or batch[3] != "ready":
                raise GovernanceProblem("not_found", "候选批次不存在")
            if batch[2] != self.principal.actor_id:
                raise GovernanceProblem("not_authorized", "只能采纳自己的候选批次")
            draft = find_draft(conn, batch[0])
            self.principal.require_package(draft.package_key)
            if draft.etag != etag or batch[1] != etag:
                raise GovernanceProblem("draft_conflict", "草稿已变化", etag=draft.etag)
            candidate_review.require_same_imports(conn, draft.id, batch[4] or {})
            _revalidate_batch_sources(conn, draft.package_key, batch[4] or {})
            rows = conn.execute(
                """
                SELECT id, kind, payload, status, depends_on_candidate_ids, qualified_name
                FROM ai_candidate
                WHERE batch_id = %s AND id = ANY(%s)
                """,
                (batch_id, unique_ids),
            ).fetchall()
            if len(rows) != len(unique_ids):
                raise GovernanceProblem("validation_error", "候选不属于该批次")
            selected = {row[0] for row in rows}
            accepted = conn.execute("SELECT id FROM ai_candidate WHERE batch_id = %s AND status = 'accepted'", (batch_id,)).fetchall()
            states = candidate_review.review_states([*(
                (row[0], row[3], row[4]) for row in rows
            ), *((item, "accepted", []) for (item,) in accepted)])
            if any(state == "blocked_dependency" for state in states.values()):
                raise GovernanceProblem("impact_blocked", "所选候选缺少依赖或依赖成环")
            operations = candidate_operations(
                draft.package_key, rows, selected | {row[0] for row in accepted},
                _existing_objects(conn, draft.id), _existing_properties(conn, draft.id),
            )
        preview = self.changes.preview_model_batch(
            draft.package_key, draft.id, operations, source="ai",
            selection=candidate_review.CandidateSelection(batch_id, tuple(unique_ids)), expected_etag=etag,
        )
        preview["batchId"] = str(batch_id)
        preview["candidateIds"] = [str(item) for item in unique_ids]
        return preview


def _has_signature_column(conn) -> bool:
    return conn.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'ai_candidate_batch' AND column_name = 'signature'
        """,
    ).fetchone() is not None


def _catalog_status(conn, package_key: str) -> tuple[UUID | None, str | None]:
    current = current_complete_id(conn, package_key)
    last = conn.execute(
        """
        SELECT s.collection_status FROM catalog_cursor c
        JOIN catalog_snapshot s ON s.id = c.last_observation_id
        WHERE c.package_key = %s
        """,
        (package_key,),
    ).fetchone()
    return current, None if last is None else last[0]


def _require_fresh_snapshot(conn, package_key: str, snapshot_id: str) -> UUID:
    current, status = _catalog_status(conn, package_key)
    if current is None or status != "complete" or str(current) != str(snapshot_id):
        raise GovernanceProblem("catalog_stale", "目录快照已过期或采集未完成")
    return current


def _revalidate_batch_sources(conn, package_key: str, source_ref: dict) -> None:
    for snapshot_id in source_ref.get("snapshotIds") or []:
        _require_fresh_snapshot(conn, package_key, str(snapshot_id))


def _camel(name: str) -> str:
    parts = [part for part in re.split(r"[^A-Za-z0-9]+", name) if part]
    if not parts:
        raise GovernanceProblem("validation_error", "无法从列名生成属性标识")
    local = parts[0][0].lower() + parts[0][1:] + "".join(part[:1].upper() + part[1:] for part in parts[1:])
    if not re.fullmatch(r"^[A-Za-z][A-Za-z0-9_-]*$", local):
        raise GovernanceProblem("validation_error", "列名不能映射为合法属性标识")
    return local


def _data_type(raw: str) -> str:
    lowered = raw.lower()
    if "bool" in lowered:
        return "boolean"
    if "int" in lowered:
        return "integer"
    if "numeric" in lowered or "decimal" in lowered:
        return "decimal"
    if "timestamp" in lowered or "datetime" in lowered:
        return "dateTime"
    if lowered.startswith("date"):
        return "date"
    return "string"


def _pascal(name: str) -> str:
    parts = [part for part in re.split(r"[^A-Za-z0-9]+", name) if part]
    local = "".join(part[:1].upper() + part[1:] for part in parts)
    if not re.fullmatch(r"^[A-Za-z][A-Za-z0-9_-]*$", local):
        raise GovernanceProblem("validation_error", "表名不能映射为合法对象标识")
    return local


def _existing_objects(conn, draft_id: UUID) -> dict[str, dict]:
    return {item["localName"]: item for item in store.load_object_types(conn, [draft_id])}


def _existing_properties(conn, draft_id: UUID) -> dict[tuple[str, str], dict]:
    objects = {item["elementId"]: item["localName"] for item in store.load_object_types(conn, [draft_id])}
    found = {}
    for item in store.load_properties(conn, draft_id):
        owner = objects.get(item["ownerTypeId"])
        if owner:
            found[(owner, item["localName"])] = item
    return found


def _text_span(text: str, span: Any, source_id: str) -> dict[str, Any]:
    identity = {"sourceId": source_id, "sourceKind": "text"}
    if not isinstance(span, dict):
        return identity
    start, end = span.get("start"), span.get("end")
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text):
        return identity
    end = min(end, start + MAX_SOURCE_QUOTE)
    return {**identity, "start": start, "end": end, "quote": text[start:end]}


def _text_candidates(generator: CandidateGenerator, text: str, goal: str | None, source_id: str) -> list[dict]:
    items = []
    for index, item in enumerate(generator.generate(text, goal)):
        payload = {key: value for key, value in (item.get("payload") or {}).items() if key != "bindingPlan"}
        items.append({
            "tempId": f"{source_id}:{index}",
            "kind": item["kind"],
            "qualifiedName": item.get("qualifiedName"),
            "payload": payload,
            "sourceSpan": _text_span(text, item.get("sourceSpan"), source_id),
            "dependsOn": [],
            "acceptability": "ready",
        })
    return items


def _table_candidates(conn, package_key: str, draft_id: UUID, source: dict, source_id: str) -> list[dict]:
    table_id = str(source.get("tableId") or "")
    snapshot_id = str(source.get("snapshotId") or "")
    if not table_id or not snapshot_id:
        raise GovernanceProblem("validation_error", "目录表必须提供 tableId 与 snapshotId")
    _require_fresh_snapshot(conn, package_key, snapshot_id)
    table = get_table(conn, table_id, UUID(snapshot_id))
    spec = TABLE_OBJECTS.get(table["name"], {
        "localName": _pascal(table["name"]),
        "label": table.get("comment") or table["name"],
        "primaryKey": _camel(table["columns"][0]["name"]) if table["columns"] else "id",
        "columns": {},
    })
    objects = _existing_objects(conn, draft_id)
    properties = _existing_properties(conn, draft_id)
    local_name = spec["localName"]
    existing = objects.get(local_name)
    directory_span = {
        "sourceId": source_id, "sourceKind": "catalog_table", "tableId": table_id, "tableName": table["name"],
    }
    object_temp = f"{source_id}:object"
    items = [{
        "tempId": object_temp,
        "kind": "object_type",
        "qualifiedName": f"{package_key}:{local_name}",
        "payload": {
            "localName": local_name,
            "label": existing["label"] if existing else spec["label"],
            "primaryKey": existing["primaryKey"] if existing else spec["primaryKey"],
            "elementId": existing["elementId"] if existing else None,
            "bindingPlan": {
                "tableId": table_id,
                "snapshotId": snapshot_id,
                "fields": [],
            },
        },
        "sourceSpan": {**directory_span, "quote": table["name"]},
        "dependsOn": [],
        "acceptability": "existing" if existing else "ready",
    }]
    fields = []
    for column in table["columns"]:
        column_name = column["name"]
        # Keep physical discriminator and suspected renames out of automatic binding.
        if column_name in spec.get("sourceOnlyColumns", ()):
            continue
        names = spec["columns"].get(column_name, (_camel(column_name),))
        property_name = next((name for name in names if (local_name, name) in properties), names[0])
        found = properties.get((local_name, property_name))
        data_type = found["dataType"] if found else spec.get("dataTypes", {}).get(column_name, _data_type(column["dataType"]))
        temp_id = f"{source_id}:prop:{property_name}"
        items.append({
            "tempId": temp_id,
            "kind": "property",
            "qualifiedName": f"{package_key}:{local_name}.{property_name}",
            "payload": {
                "localName": property_name,
                "label": found["label"] if found else column.get("comment") or property_name,
                "dataType": data_type,
                "ownerLocalName": local_name,
                "ownerTypeId": existing["elementId"] if existing else None,
                "elementId": found["elementId"] if found else None,
                "primaryKeyProperty": property_name == (existing["primaryKey"] if existing else spec["primaryKey"]),
                "bindingPlan": {
                    "tableId": table_id,
                    "snapshotId": snapshot_id,
                    "fields": [{
                        "propertyRef": found["elementId"] if found else temp_id,
                        "columnId": column["columnId"],
                        "columnName": column["name"],
                    }],
                },
            },
            "sourceSpan": {**directory_span, "columnId": column["columnId"], "quote": column_name},
            "dependsOn": [] if existing else [object_temp],
            "acceptability": "existing" if found else "ready",
        })
        fields.append({
            "propertyRef": found["elementId"] if found else temp_id,
            "columnId": column["columnId"],
            "columnName": column["name"],
        })
    items[0]["payload"]["bindingPlan"]["fields"] = fields
    return items


def _build_generation(conn, generator, package_key, draft, body, has_source, has_sources, goal, task_kind, actor_id):
    sources = []
    if has_source:
        source = body.get("source") if isinstance(body.get("source"), dict) else {}
        if source.get("kind") != "text":
            raise GovernanceProblem("validation_error", "当前仅接受文本材料")
        sources = [{"kind": "text", "text": source.get("text"), "filename": source.get("filename")}]
    else:
        raw = body.get("sources")
        if not isinstance(raw, list) or not raw:
            raise GovernanceProblem("validation_error", "sources 必须是非空数组")
        if len(raw) > MAX_SOURCES:
            raise GovernanceProblem("validation_error", "材料数量超过上限")
        sources = raw
    generated = []
    snapshot_ids = []
    kinds = []
    total_text = 0
    seen_tables = set()
    listed = {item["tableId"]: item for item in list_tables(conn, package_key).get("items") or []}
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            raise GovernanceProblem("validation_error", "材料项格式不正确")
        kind = source.get("kind")
        kinds.append(kind)
        source_id = f"s{index}"
        if kind == "text":
            text = str(source.get("text") or "")
            if not text.strip() or len(text) > MAX_TEXT:
                raise GovernanceProblem("validation_error", "材料为空或超过长度上限")
            total_text += len(text)
            if total_text > MAX_TEXT:
                raise GovernanceProblem("validation_error", "材料总长度超过上限")
            generated.extend(_text_candidates(generator, text, goal, source_id))
        elif kind == "catalog_table":
            table_id = str(source.get("tableId") or "")
            if table_id in seen_tables:
                raise GovernanceProblem("validation_error", "同一批次不能重复选择同一张表")
            seen_tables.add(table_id)
            if table_id not in listed:
                raise GovernanceProblem("validation_error", "只能选择当前包已登记的目录表")
            generated.extend(_table_candidates(conn, package_key, draft.id, source, source_id))
            snapshot_ids.append(str(source.get("snapshotId")))
        else:
            raise GovernanceProblem("validation_error", "材料种类只允许 catalog_table 或 text")
    imported = candidate_review.import_revisions(conn, draft.id)
    source_ref = {
        "kind": "sources" if has_sources else "text",
        "importRevisions": imported,
        "taskKind": task_kind,
        "kinds": kinds,
        "snapshotIds": snapshot_ids,
        "tableIds": sorted(seen_tables),
        "textLength": total_text,
    }
    signature = {
        "actorId": actor_id,
        "packageKey": package_key,
        "draftId": str(draft.id),
        "etag": draft.etag,
        "importRevisions": imported,
        "snapshotIds": snapshot_ids,
        "taskKind": task_kind,
        "goal": goal,
    }
    return _attach_text_dependencies(generated, _existing_objects(conn, draft.id), package_key), source_ref, signature


def _attach_text_dependencies(items: list[dict], existing: dict[str, dict], package_key: str) -> list[dict]:
    definitions: dict[str, str] = {}
    for item in items:
        if item["kind"] == "object_type":
            definitions.setdefault(item["payload"]["localName"], item["tempId"])
    return [_with_text_dependencies(item, definitions, existing, package_key) for item in items]


def _with_text_dependencies(item: dict, definitions: dict, existing: dict, package_key: str) -> dict:
    if item["sourceSpan"]["sourceKind"] != "text":
        return item
    payload = item["payload"]
    owner = payload.get("ownerLocalName")
    names = [owner] if owner else []
    if item["kind"] == "link_type":
        target = payload["targetRef"]
        prefix, colon, name = target.partition(":")
        if not colon or prefix == package_key:
            names.append(name if colon else prefix)
    dependencies = list(dict.fromkeys(definitions[name] for name in names if name in definitions and name not in existing))
    local_name = payload.get("localName") or payload.get("label")
    qualified_name = f"{owner}.{local_name}" if owner else local_name
    return {**item, "dependsOn": dependencies, "qualifiedName": f"{package_key}:{qualified_name}"}
