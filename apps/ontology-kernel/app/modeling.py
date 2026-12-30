"""Draft projections and layout writes for Studio modeling reads."""

from collections.abc import Callable
from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow

from app.governance import ConnectionFactory, _transaction
from app.model.draft_changes import GovernancePrincipal, GovernanceProblem
from app.adapters.sample.catalog import SAMPLE_CATALOG
from app.model.binding_contracts import NAME_JOIN_KEYS
from app.persistence import draft_model as store

_SAMPLE_REDACT = (NAME_JOIN_KEYS - {"label"}) | {"applicantName"}


def _capability_detail(conn: Connection[TupleRow], kind: str, revision_id: UUID) -> dict:
    if kind == "function":
        row = conn.execute("""
            SELECT side_effect, timeout_ms, adapter, bind_type_ids, param_schema, result_schema
            FROM function_def WHERE revision_id = %s
        """, (revision_id,)).fetchone()
        if not row:
            return {}
        return {
            "sideEffect": row[0], "timeoutMs": row[1], "adapter": row[2],
            "bindTypeIds": [str(value) for value in row[3] or []],
            "paramSchema": row[4], "resultSchema": row[5],
        }
    if kind == "action":
        row = conn.execute("""
            SELECT risk, adapter, bind_type_ids, rule_ids, param_schema, result_schema
            FROM action_def WHERE revision_id = %s
        """, (revision_id,)).fetchone()
        if not row:
            return {}
        return {
            "risk": row[0], "adapter": row[1],
            "bindTypeIds": [str(value) for value in row[2] or []],
            "ruleIds": [str(value) for value in row[3] or []],
            "paramSchema": row[4], "resultSchema": row[5],
        }
    if kind == "business_rule":
        row = conn.execute("""
            SELECT evaluator, input_map, reason_code, evidence_fields
            FROM business_rule WHERE revision_id = %s
        """, (revision_id,)).fetchone()
        if not row:
            return {}
        return {
            "evaluator": row[0], "inputMap": row[1], "reasonCode": row[2],
            "evidenceFields": list(row[3] or []),
        }
    return {}


def visible_model_packages(conn: Connection[TupleRow], principal: GovernancePrincipal) -> set[str]:
    packages = store.list_live_packages(conn)
    if "reviewer" in principal.roles:
        return {item.package_key for item in packages}
    visible = set(principal.writable_packages)
    for item in packages:
        if item.package_key in principal.writable_packages:
            visible.update(store.draft_imports(conn, item.id))
    return visible


def _active_members(conn: Connection[TupleRow], set_id: UUID, visible: set[str]) -> dict[str, dict]:
    rows = conn.execute("""
        SELECT p.package_key, r.id, r.version, COALESCE(scenarios.items, '[]'::jsonb)
        FROM release_set_member m JOIN package p ON p.id = m.package_id
        JOIN release r ON r.id = m.release_id
        JOIN validation_member v ON v.validation_id = m.validation_id AND v.package_id = m.package_id
        LEFT JOIN LATERAL (
          SELECT jsonb_agg(jsonb_build_object(
            'scenarioKey', s->>'scenarioKey', 'title', s->>'label', 'summary', sr.definition
          ) ORDER BY s->>'scenarioKey') AS items
          FROM jsonb_array_elements(COALESCE(v.snapshot_json->'scenarios', '[]'::jsonb)) AS s
          JOIN element_revision sr ON sr.id = (s->>'revisionId')::uuid
          WHERE s->>'scenarioKey' IS NOT NULL
        ) scenarios ON true
        WHERE m.release_set_id = %s AND p.package_key = ANY(%s)
    """, (set_id, sorted(visible))).fetchall()
    return {
        key: {"releaseId": str(revision), "releaseTag": tag, "activeScenarios": scenarios}
        for key, revision, tag, scenarios in rows
    }


class DraftModels:
    def __init__(self, connect: ConnectionFactory, principal: GovernancePrincipal) -> None:
        self.connect = connect
        self.principal = principal

    def _read(self, loader: Callable[[Connection[TupleRow]], dict]) -> dict:
        self.principal.require_model_reader()
        with _transaction(self.connect) as conn:
            return loader(conn)

    def _visible_keys(self, conn: Connection[TupleRow]) -> set[str]:
        return visible_model_packages(conn, self.principal)

    def spaces(self) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            visible = self._visible_keys(conn)
            items = []
            live = {}
            release_set_id = release_tag = None
            if conn.execute("SELECT to_regclass('public.runtime_pointer')").fetchone()[0]:
                pointer = conn.execute("""
                    SELECT s.id, s.release_tag FROM runtime_pointer p
                    JOIN release_set s ON s.id = p.release_set_id WHERE p.label = 'current'
                """).fetchone()
                if pointer:
                    set_id, release_tag = pointer
                    release_set_id = str(set_id)
                    live = _active_members(conn, set_id, visible)
            for draft in store.list_live_packages(conn):
                if draft.package_key not in visible:
                    continue
                item = {
                    "space": draft.space,
                    "packageKey": draft.package_key,
                    "label": draft.label,
                    "maintainerKey": draft.maintainer_key,
                    "namespace": draft.namespace,
                    "imports": store.draft_imports(conn, draft.id),
                    "draftId": str(draft.id),
                    "releaseId": None,
                    "releaseTag": None,
                    "activeScenarios": [],
                    "counts": store.count_kinds(conn, draft.id),
                    **live.get(draft.package_key, {}),
                }
                if draft.scope:
                    item["scope"] = draft.scope
                items.append(item)
            return {"releaseSetId": release_set_id, "releaseTag": release_tag, "items": items}

        return self._read(load)

    def _history_for_element(
        self, conn: Connection[TupleRow], element_id: UUID, kind: str, release_set_id: UUID | None,
    ) -> dict:
        from app.release.history import published_snapshot

        row = conn.execute("""
            SELECT p.package_key FROM element e JOIN package p ON p.id = e.package_id
            WHERE e.id = %s AND e.kind = %s AND p.deleted_at IS NULL
        """, (element_id, kind)).fetchone()
        if row is None:
            raise GovernanceProblem("not_found", "定义不存在")
        if row[0] not in self._visible_keys(conn):
            raise GovernanceProblem("not_authorized", "当前主体看不到该定义所属包")
        snapshot = published_snapshot(conn, row[0], release_set_id)
        if not any(item["elementId"] == str(element_id) for item in snapshot.get("revisions", [])):
            raise GovernanceProblem("not_found", "此发布版本不包含该定义")
        return snapshot

    def working_copy(self, package_key: str, mode: str, release_set_id: UUID | None = None) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            if mode == "release":
                if package_key not in self._visible_keys(conn):
                    raise GovernanceProblem("not_authorized", "当前主体看不到该包")
                from app.release.history import frozen_interfaces, published_snapshot, working_copy_from_snapshot

                snapshot = published_snapshot(conn, package_key, release_set_id)
                return working_copy_from_snapshot({**snapshot, "interfaces": frozen_interfaces(conn, snapshot)})
            draft = self._require_visible_draft(conn, package_key, mode)
            return {
                "packageKey": draft.package_key,
                "mode": "draft",
                "draftId": str(draft.id),
                "etag": draft.etag,
                "status": draft.status,
                "imports": store.draft_imports(conn, draft.id),
                "objectTypes": store.load_object_types(conn, [draft.id]),
                "properties": store.load_properties(conn, draft.id),
                "linkTypes": store.load_link_types(conn, [draft.id]),
                "interfaces": store.load_interfaces(conn, [draft.id]),
                "constraints": store.load_constraints(conn, draft.id),
                "layout": draft.layout,
            }

        return self._read(load)

    def canvas(self, package_key: str, mode: str, release_set_id: UUID | None = None) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            if mode == "release":
                if package_key not in self._visible_keys(conn):
                    raise GovernanceProblem("not_authorized", "当前主体看不到该包")
                from app.release.history import published_snapshot
                snapshot = published_snapshot(conn, package_key, release_set_id)
                imported = []
                visible = self._visible_keys(conn)
                for imported_key in snapshot.get("imports") or []:
                    if imported_key not in visible:
                        continue
                    imported_snapshot = published_snapshot(conn, imported_key, UUID(snapshot["releaseSetId"]))
                    imported.extend(imported_snapshot.get("objectTypes") or [])
                return _canvas_from_snapshot(snapshot, imported)
            draft = self._require_visible_draft(conn, package_key, mode)
            return _canvas_payload(conn, draft)

        return self._read(load)

    def interfaces(self, package_key: str, mode: str, release_set_id: UUID | None = None) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            if mode == "release":
                visible = self._visible_keys(conn)
                if package_key not in visible:
                    raise GovernanceProblem("not_authorized", "当前主体看不到该包")
                from app.release.history import frozen_interfaces, published_snapshot

                snapshot = published_snapshot(conn, package_key, release_set_id)
                items = list(frozen_interfaces(conn, snapshot))
                for imported_key in snapshot.get("imports") or []:
                    if imported_key in visible:
                        imported = published_snapshot(conn, imported_key, UUID(snapshot["releaseSetId"]))
                        items.extend(frozen_interfaces(conn, imported))
                return {
                    "packageKey": snapshot.get("packageKey"),
                    "mode": "release",
                    "draftId": snapshot.get("draftId"),
                    "etag": snapshot.get("etag"),
                    "releaseSetId": snapshot["releaseSetId"],
                    "items": items,
                }
            draft = self._require_visible_draft(conn, package_key, mode)
            return {
                "packageKey": draft.package_key,
                "mode": "draft",
                "draftId": str(draft.id),
                "etag": draft.etag,
                "items": store.load_interfaces(conn, store.visible_draft_ids(conn, draft.id)),
            }

        return self._read(load)

    def object_bindings(self, element_id: UUID, mode: str, release_set_id: UUID | None = None) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            if mode == "release":
                snapshot = self._history_for_element(conn, element_id, "object_type", release_set_id)
                properties = [
                    item for item in snapshot.get("properties") or []
                    if item.get("ownerTypeId") == str(element_id)
                ]
                targets = {item["elementId"] for item in properties} | {str(element_id)}
                bindings = [
                    item for item in snapshot.get("dataBindings") or []
                    if item.get("ownerTypeId") == str(element_id) or item.get("targetId") in targets
                ]
                return {
                    "objectTypeId": str(element_id),
                    "mode": "release",
                    "draftId": snapshot.get("draftId"),
                    "etag": snapshot.get("etag"),
                    "properties": properties,
                    "items": bindings,
                    "releaseSetId": snapshot["releaseSetId"],
                    "releaseId": snapshot["releaseId"],
                }
            draft, found = store.find_object_draft(conn, element_id)
            if found["packageKey"] not in self._visible_keys(conn) and draft.package_key not in self._visible_keys(conn):
                raise GovernanceProblem("not_authorized", "当前主体看不到该对象所属草稿")
            if mode != "draft":
                raise GovernanceProblem("validation_error", "mode 只接受 draft 或 release")
            from app.persistence.query_routes import load_data_bindings
            properties = [
                item for item in store.load_properties(conn, draft.id)
                if item["ownerTypeId"] == str(element_id)
            ]
            owned = {item["elementId"] for item in properties}
            bindings = [
                item for item in load_data_bindings(conn, draft.id)
                if item.get("ownerTypeId") == str(element_id) or item.get("targetId") in owned
            ]
            return {
                "objectTypeId": str(element_id),
                "mode": "draft",
                "draftId": str(draft.id),
                "etag": draft.etag,
                "properties": properties,
                "items": bindings,
            }

        return self._read(load)

    def object_resolver(self, element_id: UUID, mode: str, release_set_id: UUID | None = None) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            if mode == "release":
                from app.release.history import resolver_from_snapshot

                snapshot = self._history_for_element(conn, element_id, "object_type", release_set_id)
                return resolver_from_snapshot(conn, snapshot, element_id)
            draft, found = store.find_object_draft(conn, element_id)
            if draft.package_key not in self._visible_keys(conn) and found["packageKey"] not in self._visible_keys(conn):
                raise GovernanceProblem("not_authorized", "当前主体看不到该对象所属草稿")
            from app.persistence import binding_views

            resolver = binding_views.object_resolver(conn, element_id, UUID(found["revisionId"]))
            return {
                "objectTypeId": str(element_id),
                "revisionId": found["revisionId"],
                "draftId": found["draftId"],
                "mode": "draft",
                "resolver": resolver,
                "readiness": "bound" if resolver else "defined",
                "environment": None,
            }

        return self._read(load)

    def link_binding(self, element_id: UUID, mode: str, release_set_id: UUID | None = None) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            if mode == "release":
                from app.release.history import binding_from_snapshot

                snapshot = self._history_for_element(conn, element_id, "link_type", release_set_id)
                return binding_from_snapshot(conn, snapshot, element_id)
            draft = store.find_link_draft(conn, element_id)
            if draft.package_key not in self._visible_keys(conn):
                visible = self._visible_keys(conn)
                imported = any(draft.package_key in store.draft_imports(conn, item.id) for item in store.list_live_packages(conn) if item.package_key in visible)
                if not imported:
                    raise GovernanceProblem("not_authorized", "当前主体看不到该关系所属草稿")
            from app.persistence import binding_views

            head = conn.execute("""
                SELECT r.id FROM draft_element h JOIN element_revision r ON r.id = h.revision_id
                WHERE h.element_id = %s AND h.draft_id = %s AND r.deleted_at IS NULL
            """, (element_id, draft.id)).fetchone()
            binding = binding_views.relationship_binding(conn, element_id, head[0]) if head else None
            return {
                "linkTypeId": str(element_id),
                "mode": "draft",
                "binding": binding,
                "readiness": "bound" if binding else "defined",
            }

        return self._read(load)

    def list_kind(self, package_key: str, kind: str, mode: str, release_set_id: UUID | None = None) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            if mode == "release":
                if package_key not in self._visible_keys(conn):
                    raise GovernanceProblem("not_authorized", "当前主体看不到该包")
                from app.release.history import published_snapshot
                snapshot = published_snapshot(conn, package_key, release_set_id)
                if kind == "business_rule":
                    items = []
                    for revision in snapshot.get("revisions") or []:
                        if revision.get("kind") != "business_rule":
                            continue
                        revision_id = UUID(str(revision["revisionId"]))
                        label_row = conn.execute(
                            "SELECT label, definition FROM element_revision WHERE id = %s",
                            (revision_id,),
                        ).fetchone()
                        item = {
                            "elementId": revision["elementId"],
                            "revisionId": revision["revisionId"],
                            "localName": revision["localName"],
                            "label": label_row[0] if label_row else revision["localName"],
                            "definition": label_row[1] if label_row else None,
                        }
                        item.update(_capability_detail(conn, kind, revision_id))
                        items.append(item)
                else:
                    items = {
                        "function": snapshot.get("functions") or [],
                        "action": snapshot.get("actions") or [],
                        "scenario": snapshot.get("scenarios") or [],
                    }.get(kind)
                    if items is None:
                        raise GovernanceProblem("validation_error", "不支持的定义种类")
                    items = [
                        {**item, **_capability_detail(conn, kind, UUID(str(item["revisionId"])))}
                        if item.get("revisionId") and kind in {"function", "action"}
                        else item
                        for item in items
                    ]
                return {
                    "packageKey": snapshot.get("packageKey"),
                    "mode": "release",
                    "draftId": snapshot.get("draftId"),
                    "etag": snapshot.get("etag"),
                    "items": items,
                }
            draft = self._require_visible_draft(conn, package_key, mode)
            table = {
                "function": "function_def", "action": "action_def",
                "business_rule": "business_rule", "scenario": "scenario",
            }[kind]
            items: list[dict] = []
            if conn.execute("SELECT to_regclass(%s)", (f"public.{table}",)).fetchone()[0]:
                rows = conn.execute("""
                    SELECT e.id, e.local_name, r.id, r.label, r.definition
                    FROM draft_element h
                    JOIN element e ON e.id = h.element_id
                    JOIN element_revision r ON r.id = h.revision_id
                    WHERE h.draft_id = %s AND e.kind = %s AND r.deleted_at IS NULL
                    ORDER BY e.local_name
                """, (draft.id, kind)).fetchall()
                for element_id, local_name, revision_id, label, definition in rows:
                    item = {
                        "elementId": str(element_id), "revisionId": str(revision_id),
                        "localName": local_name, "label": label, "definition": definition,
                    }
                    if kind == "scenario":
                        payload = conn.execute("""
                            SELECT roles, include_type_ids, include_link_ids, relation_paths, evidence_requirements
                            FROM scenario WHERE revision_id = %s
                        """, (revision_id,)).fetchone()
                        item.update({
                            "scenarioKey": local_name,
                            "title": label,
                            "summary": definition,
                            "roles": payload[0],
                            "includeTypeIds": [str(value) for value in payload[1]],
                            "includeLinkIds": [str(value) for value in payload[2]],
                            "relationPaths": payload[3],
                            "evidenceRequirements": payload[4],
                        })
                    else:
                        item.update(_capability_detail(conn, kind, revision_id))
                    items.append(item)
            return {
                "packageKey": draft.package_key, "mode": "draft", "draftId": str(draft.id),
                "etag": draft.etag, "items": items,
            }

        return self._read(load)

    def samples(self, element_id: UUID, draft_id: UUID) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            draft, found = store.find_object_draft(conn, element_id)
            if str(draft.id) != str(draft_id) and found["draftId"] != str(draft_id):
                raise GovernanceProblem("not_found", "样例只读取指定草稿")
            records = SAMPLE_CATALOG.records.get(found["localName"], {})
            items = []
            hops = []
            for key, value in records.items():
                fields = {name: field for name, field in value.items() if name not in _SAMPLE_REDACT}
                items.append({"key": key, "fields": fields, "environment": "sample"})
                if found["localName"] == "Incident":
                    if fields.get("assigneeCode"):
                        hops.append({
                            "key": key, "status": "ready",
                            "message": "处理人编码可继续核对员工与组织",
                        })
                    else:
                        hops.append({
                            "key": key, "status": "stopped",
                            "message": "缺少稳定处理人编码，停止跳转",
                        })
            return {
                "objectTypeId": str(element_id),
                "draftId": str(draft_id),
                "environment": "sample",
                "items": items,
                "hops": hops,
                "reason": None if records else "当前类型没有隔离样例",
            }

        return self._read(load)

    def availability(self, element_id: UUID, mode: str, release_set_id: UUID | None = None) -> dict:
        resolver = self.object_resolver(element_id, mode, release_set_id)
        items = []
        if resolver["resolver"] and resolver["resolver"].get("exactFunctionId"):
            items.append({
                "kind": "exact", "elementId": str(element_id),
                "readiness": resolver["readiness"], "environment": "sample",
                "reason": "样例解析器已绑定，现场未验收",
            })
        return {"objectTypeId": str(element_id), "items": items}

    def neighborhood(self, element_id: UUID, hops: int) -> dict:
        if hops != 1:
            raise GovernanceProblem("validation_error", "邻域查询目前只支持 hops=1")

        def load(conn: Connection[TupleRow]) -> dict:
            draft, _ = store.find_object_draft(conn, element_id)
            if draft.package_key not in self._visible_keys(conn):
                raise GovernanceProblem("not_authorized", "当前主体看不到该对象所属草稿")
            canvas = _canvas_payload(conn, draft)
            related = {str(element_id)}
            edges = []
            for edge in canvas["edges"]:
                if edge["sourceTypeId"] == str(element_id) or edge["targetTypeId"] == str(element_id):
                    edges.append(edge)
                    related.add(edge["sourceTypeId"])
                    related.add(edge["targetTypeId"])
            return {
                "objectTypeId": str(element_id),
                "hops": 1,
                "nodes": [node for node in canvas["nodes"] if node["id"] in related],
                "edges": edges,
            }

        return self._read(load)

    def patch_layout(
        self, package_key: str, etag: int, nodes: list[dict], viewport: dict | None = None,
    ) -> dict:
        self.principal.require_package(package_key)
        with _transaction(self.connect) as conn:
            draft = store.find_working_draft(conn, package_key)
            layout = store.save_layout(conn, draft, etag, nodes, viewport)
            from app.release.invalidate import invalidate_for_draft
            invalidate_for_draft(conn, draft.id)
            return {"packageKey": package_key, "draftId": str(draft.id), "etag": draft.etag, "layout": layout}

    def collect_catalog(self, package_key: str, profile: str) -> dict:
        self.principal.require_package(package_key)
        from app.persistence.schema_catalog import collect_sample
        with _transaction(self.connect) as conn:
            return collect_sample(conn, package_key, profile)

    def catalog_tables(self, package_key: str) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            if package_key not in self._visible_keys(conn):
                raise GovernanceProblem("not_authorized", "当前主体看不到该包")
            from app.persistence.schema_catalog import list_tables
            return list_tables(conn, package_key)
        return self._read(load)

    def catalog_table(self, table_id: str, snapshot_id: UUID) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            from app.persistence.schema_catalog import get_table
            payload = get_table(conn, table_id, snapshot_id)
            package_key = table_id.split(".", 1)[0]
            if package_key not in self._visible_keys(conn):
                raise GovernanceProblem("not_authorized", "当前主体看不到该包")
            return payload
        return self._read(load)

    def catalog_drifts(self, package_key: str) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            if package_key not in self._visible_keys(conn):
                raise GovernanceProblem("not_authorized", "当前主体看不到该包")
            from app.persistence.schema_catalog import list_drifts
            return list_drifts(conn, package_key)
        return self._read(load)

    def mapping_inventory(self, package_key: str | None, query: str, route: str | None) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            visible = self._visible_keys(conn)
            if package_key and package_key not in visible:
                raise GovernanceProblem("not_authorized", "当前主体看不到该包")
            from app.model.data_mappings import inventory
            return inventory(conn, package_key, query, route, visible_packages=visible)
        return self._read(load)

    def mapping_preview(self, body: dict) -> dict:
        def load(conn: Connection[TupleRow]) -> dict:
            from app.model.data_mappings import preview_request
            return preview_request(conn, body, visible_packages=self._visible_keys(conn))
        return self._read(load)

    def mapping_connections(self) -> dict:
        from app.model.data_mappings import connections
        self.principal.require_model_reader()
        return connections()

    def _require_visible_draft(self, conn: Connection[TupleRow], package_key: str, mode: str) -> store.WorkingDraft:
        if mode == "release":
            raise GovernanceProblem("not_found", "发布快照尚未提供")
        if mode != "draft":
            raise GovernanceProblem("validation_error", "mode 只接受 draft 或 release")
        if package_key not in self._visible_keys(conn):
            raise GovernanceProblem("not_authorized", "当前主体看不到该包")
        return store.find_working_draft(conn, package_key)


def _canvas_payload(conn: Connection[TupleRow], draft: store.WorkingDraft) -> dict:
    visible = store.visible_draft_ids(conn, draft.id)
    objects = store.load_object_types(conn, visible)
    own_links = store.load_link_types(conn, [draft.id])
    needed = {item["elementId"] for item in store.load_object_types(conn, [draft.id])}
    for edge in own_links:
        needed.add(edge["sourceTypeId"])
        needed.add(edge["targetTypeId"])
    nodes = []
    for item in objects:
        if item["elementId"] not in needed:
            continue
        nodes.append({
            "id": item["elementId"],
            "elementId": item["elementId"],
            "revisionId": item["revisionId"],
            "localName": item["localName"],
            "label": item["label"],
            "space": item["space"],
            "packageKey": item["packageKey"],
            "primaryKey": item["primaryKey"],
            "propertiesPreview": item["properties"],
            "propertyCount": item["propertyCount"],
            "instanceCount": None,
            "colorToken": item["colorToken"],
            "position": store.node_position(draft.layout, item["elementId"]),
        })
    edges = [{
        "id": item["elementId"],
        "localName": item["localName"],
        "label": item["label"],
        "sourceTypeId": item["sourceTypeId"],
        "targetTypeId": item["targetTypeId"],
        "cardinality": item["cardinality"],
        "directed": item["directed"],
    } for item in own_links]
    return {
        "packageKey": draft.package_key,
        "mode": "draft",
        "draftId": str(draft.id),
        "etag": draft.etag,
        "nodes": nodes,
        "edges": edges,
    }


def _canvas_from_snapshot(snapshot: dict, imported: list[dict] | None = None) -> dict:
    objects = list(snapshot.get("objectTypes") or [])
    seen = {item["elementId"] for item in objects}
    for item in imported or []:
        if item.get("elementId") not in seen:
            objects.append(item)
            seen.add(item["elementId"])
    links = snapshot.get("linkTypes") or []
    layout = snapshot.get("layout") or {}
    needed = {item["elementId"] for item in snapshot.get("objectTypes") or []}
    for edge in links:
        needed.add(edge["sourceTypeId"])
        needed.add(edge["targetTypeId"])
    nodes = []
    for item in objects:
        if item["elementId"] not in needed:
            continue
        nodes.append({
            "id": item["elementId"],
            "elementId": item["elementId"],
            "revisionId": item.get("revisionId"),
            "localName": item["localName"],
            "label": item["label"],
            "space": item.get("space"),
            "packageKey": item["packageKey"],
            "primaryKey": item.get("primaryKey"),
            "propertiesPreview": item.get("properties") or [],
            "propertyCount": item.get("propertyCount"),
            "instanceCount": None,
            "colorToken": item.get("colorToken"),
            "position": store.node_position(layout, item["elementId"]),
        })
    edges = [{
        "id": item["elementId"],
        "localName": item["localName"],
        "label": item["label"],
        "sourceTypeId": item["sourceTypeId"],
        "targetTypeId": item["targetTypeId"],
        "cardinality": item["cardinality"],
        "directed": item.get("directed", True),
    } for item in links]
    return {
        "packageKey": snapshot.get("packageKey"),
        "mode": "release",
        "releaseSetId": snapshot.get("releaseSetId"),
        "releaseId": snapshot.get("releaseId"),
        "draftId": snapshot.get("draftId"),
        "etag": snapshot.get("etag"),
        "nodes": nodes,
        "edges": edges,
    }
