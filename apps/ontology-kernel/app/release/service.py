"""Joint validate, publish, activate and rollback over immutable release sets."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from app.governance import ConnectionFactory, _transaction
from app.model.draft_changes import GovernancePrincipal, GovernanceProblem
from app.persistence.draft_model import find_working_draft
from app.persistence.schema_catalog import require_validated_catalog
from app.release.compiler import canonical_json, compile_package, sha256_bytes
from app.release.fork import fork_released_draft, reconnect_import
from app.release.gates import block_publish
from app.release.history import snapshot_for_release_set
from app.release.semantic_diff import compare_definitions
from app.release.snapshot import load_member_snapshot
from app.release.store import ArtifactStore
from app.release.validator import validate_members

POLICY_VERSION = "p1-07-2"
RELEASE_TAG = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
MEMBER_ORDER = ("core", "itsm")
BUCKET = "ontocore-releases"


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _member_prefix(package_key: str, version: str, release_id: UUID | str) -> str:
    return f"releases/{package_key}/{version}/{release_id}/"


def _registered_member_prefix(artifact_uri: str, package_key: str, version: str, release_id: UUID) -> str:
    current = _member_prefix(package_key, version, release_id)
    legacy = f"releases/{package_key}/{version}/"
    for candidate in (current, legacy):
        if artifact_uri == f"s3://{BUCKET}/{candidate}":
            return candidate
    raise GovernanceProblem("publish_blocked", "包制品定位与已登记成员不符，拒绝激活")


def _require_members(members: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(members, list) or len(members) != 2:
        raise GovernanceProblem("validation_error", "在线成员必须恰为 core 与 itsm")
    by_key = {}
    for item in members:
        if not isinstance(item, dict):
            raise GovernanceProblem("validation_error", "成员格式不正确")
        key = item.get("packageKey")
        try:
            draft_id = UUID(str(item.get("draftId")))
            etag = int(item.get("etag"))
        except (TypeError, ValueError) as exc:
            raise GovernanceProblem("validation_error", "成员草稿或 etag 不正确") from exc
        if key not in MEMBER_ORDER or key in by_key or etag < 1:
            raise GovernanceProblem("validation_error", "在线成员必须恰为 core 与 itsm")
        by_key[key] = {"packageKey": key, "draftId": draft_id, "etag": etag}
    if set(by_key) != set(MEMBER_ORDER):
        raise GovernanceProblem("validation_error", "在线成员必须恰为 core 与 itsm")
    return [by_key[key] for key in MEMBER_ORDER]


def _audit(conn, actor_id: str, event: str, outcome: str, detail: dict[str, Any]) -> None:
    conn.execute("""
        INSERT INTO governance_audit (actor_id, trace_id, event_type, outcome, detail)
        VALUES (%s, %s, %s, %s, %s)
    """, (actor_id, str(uuid4()), event, outcome, Jsonb(detail)))


@dataclass(frozen=True, slots=True)
class ReleaseSets:
    connect: ConnectionFactory
    principal: GovernancePrincipal
    store: ArtifactStore

    def _reader(self) -> None:
        self.principal.require_model_reader()

    def _publisher(self) -> None:
        if not self.principal.actor_id or "ont_engineer" not in self.principal.roles:
            raise GovernanceProblem("not_authorized", "当前主体没有运行切换权限")

    def validate(self, release_tag: str, members: list[dict[str, Any]]) -> dict[str, Any]:
        self._reader()
        if not RELEASE_TAG.fullmatch(release_tag or ""):
            raise GovernanceProblem("validation_error", "releaseTag 必须为 MAJOR.MINOR.PATCH")
        expected = _require_members(members)
        with _transaction(self.connect) as conn:
            locked = self._lock_members(conn, expected)
            snapshots = {
                item["packageKey"]: load_member_snapshot(conn, item["draftId"])
                for item in locked
            }
            items = validate_members(snapshots)
            try:
                for package_key, snapshot in snapshots.items():
                    require_validated_catalog(conn, package_key, snapshot)
            except GovernanceProblem:
                items.append({
                    "key": "schema_reference",
                    "status": "fail",
                    "message": "目录引用尚未修复",
                    "required": True,
                    "applicable": True,
                })
            blocked = block_publish(items)
            validation_id = uuid4()
            conn.execute("""
                INSERT INTO validation_run (id, release_tag, policy_version, block_publish, completed_at)
                VALUES (%s, %s, %s, %s, now())
            """, (validation_id, release_tag, POLICY_VERSION, blocked))
            for item in locked:
                snapshot = snapshots[item["packageKey"]]
                conn.execute("""
                    INSERT INTO validation_member (validation_id, package_id, draft_id, etag, snapshot_json)
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    validation_id, UUID(snapshot["packageId"]), item["draftId"], item["etag"],
                    Jsonb(snapshot),
                ))
                conn.execute(
                    "UPDATE draft SET status = %s WHERE id = %s",
                    ("editing" if blocked else "publishable", item["draftId"]),
                )
            for item in items:
                conn.execute("""
                    INSERT INTO validation_item (
                      validation_id, check_key, required, applicable, status, message
                    ) VALUES (%s, %s, %s, %s, %s, %s)
                """, (
                    validation_id, item["key"], item["required"], item["applicable"],
                    item["status"], item["message"],
                ))
            _audit(conn, self.principal.actor_id, "release.validate", "ok", {
                "validationId": str(validation_id), "releaseTag": release_tag, "blockPublish": blocked,
            })
            return {
                "validationId": str(validation_id),
                "releaseTag": release_tag,
                "items": [{"key": item["key"], "status": item["status"], "message": item["message"]} for item in items],
                "blockPublish": blocked,
            }

    def publish(
        self, release_tag: str, members: list[dict[str, Any]], validation_id: UUID, comment: str | None = None,
    ) -> dict[str, Any]:
        self._publisher()
        expected = _require_members(members)
        job = self._begin_publish(release_tag, expected, validation_id, comment)
        try:
            artifacts = self._upload_members(job)
            return self._register(job, artifacts)
        except GovernanceProblem:
            self._fail_job(job, "publish failed")
            raise
        except Exception as exc:
            self._fail_job(job, "publish failed")
            raise GovernanceProblem("publish_blocked", "发布失败，未登记集合") from exc

    def activate(self, release_set_id: UUID, expected_release_set_id: UUID | None, *, expected_provided: bool) -> dict[str, Any]:
        self._publisher()
        if not expected_provided:
            raise GovernanceProblem("validation_error", "必须显式提交 expectedReleaseSetId")
        self._preload(release_set_id)
        with _transaction(self.connect) as conn:
            current = conn.execute(
                "SELECT release_set_id, pointer_version FROM runtime_pointer WHERE label = 'current'",
            ).fetchone()
            current_id = current[0] if current else None
            if current_id != expected_release_set_id:
                raise GovernanceProblem("release_changed", "当前运行集合已变化，请刷新")
            if current_id == release_set_id:
                return {
                    "releaseSetId": str(release_set_id),
                    "pointerVersion": current[1],
                    "activated": True,
                }
            if current is None:
                if expected_release_set_id is not None:
                    raise GovernanceProblem("release_changed", "首次激活必须提交 expectedReleaseSetId=null")
                conn.execute("""
                    INSERT INTO runtime_pointer (label, release_set_id, pointer_version)
                    VALUES ('current', %s, 1)
                """, (release_set_id,))
                version = 1
            else:
                updated = conn.execute("""
                    UPDATE runtime_pointer
                    SET release_set_id = %s, pointer_version = pointer_version + 1
                    WHERE label = 'current' AND release_set_id = %s AND pointer_version = %s
                """, (release_set_id, current_id, current[1]))
                if updated.rowcount != 1:
                    raise GovernanceProblem("release_changed", "当前运行集合已变化，请刷新")
                version = current[1] + 1
            _audit(conn, self.principal.actor_id, "release.activate", "ok", {
                "from": str(current_id) if current_id else None,
                "to": str(release_set_id),
                "pointerVersion": version,
            })
            return {"releaseSetId": str(release_set_id), "pointerVersion": version, "activated": True}

    def current(self) -> dict[str, Any]:
        self._reader()
        with _transaction(self.connect) as conn:
            row = conn.execute(
                "SELECT release_set_id, pointer_version FROM runtime_pointer WHERE label = 'current'",
            ).fetchone()
            if row is None:
                return {"releaseSetId": None, "pointerVersion": 0}
            return {"releaseSetId": str(row[0]), "pointerVersion": row[1]}

    def restore_preview(self, release_set_id: UUID, members: list[dict[str, Any]]) -> dict[str, Any]:
        self.principal.require_engineer()
        from app.release.restore import preview_restore
        with _transaction(self.connect) as conn:
            return preview_restore(conn, self.principal, release_set_id, members)

    def restore_confirm(
        self, release_set_id: UUID, change_set_id: UUID, members: list[dict[str, Any]],
    ) -> dict[str, Any]:
        self.principal.require_engineer()
        from app.release.restore import confirm_restore
        with _transaction(self.connect) as conn:
            return confirm_restore(conn, self.principal, release_set_id, change_set_id, members)

    def restore_undo(
        self, release_set_id: UUID, change_set_id: UUID, members: list[dict[str, Any]],
    ) -> dict[str, Any]:
        self.principal.require_engineer()
        from app.release.restore import undo_restore
        with _transaction(self.connect) as conn:
            return undo_restore(conn, self.principal, release_set_id, change_set_id, members)

    def list_sets(self) -> dict[str, Any]:
        self._reader()
        with _transaction(self.connect) as conn:
            rows = conn.execute("""
                SELECT s.id, s.release_tag, s.validation_id, s.created_at, EXISTS (
                    SELECT 1 FROM governance_audit a
                    WHERE a.event_type = 'release.activate' AND a.outcome = 'ok' AND a.detail->>'to' = s.id::text
                )
                FROM release_set s ORDER BY s.created_at, s.id
            """).fetchall()
            return {"items": [
                {
                    "releaseSetId": str(row[0]), "releaseTag": row[1],
                    "validationId": str(row[2]), "createdAt": row[3].isoformat(), "previouslyActive": row[4],
                }
                for row in rows
            ]}

    def get_set(self, release_set_id: UUID) -> dict[str, Any]:
        self._reader()
        with _transaction(self.connect) as conn:
            row = conn.execute("""
                SELECT id, release_tag, validation_id, manifest_json, created_at
                FROM release_set WHERE id = %s
            """, (release_set_id,)).fetchone()
            if row is None:
                raise GovernanceProblem("not_found", "发布集合不存在")
            members = conn.execute("""
                SELECT p.package_key, m.release_id
                FROM release_set_member m JOIN package p ON p.id = m.package_id
                WHERE m.release_set_id = %s ORDER BY p.package_key
            """, (release_set_id,)).fetchall()
            return {
                "releaseSetId": str(row[0]),
                "releaseTag": row[1],
                "validationId": str(row[2]),
                "manifest": row[3],
                "members": [{"packageKey": key, "releaseId": str(release_id)} for key, release_id in members],
                "createdAt": row[4].isoformat(),
            }

    def list_releases(self) -> dict[str, Any]:
        self._reader()
        with _transaction(self.connect) as conn:
            rows = conn.execute("""
                SELECT r.id, p.package_key, r.version, r.draft_id, r.etag
                FROM release r JOIN package p ON p.id = r.package_id
                ORDER BY r.created_at, r.id
            """).fetchall()
            return {"items": [
                {
                    "releaseId": str(row[0]), "packageKey": row[1], "version": row[2],
                    "draftId": str(row[3]), "etag": row[4],
                }
                for row in rows
            ]}

    def get_release(self, release_id: UUID) -> dict[str, Any]:
        self._reader()
        with _transaction(self.connect) as conn:
            row = conn.execute("""
                SELECT r.id, p.package_key, r.version, r.draft_id, r.etag, r.manifest_json, r.report_json, r.registry_json
                FROM release r JOIN package p ON p.id = r.package_id WHERE r.id = %s
            """, (release_id,)).fetchone()
            if row is None:
                raise GovernanceProblem("not_found", "发布版本不存在")
            return {
                "releaseId": str(row[0]), "packageKey": row[1], "version": row[2],
                "draftId": str(row[3]), "etag": row[4],
                "manifest": row[5], "report": row[6], "registry": row[7],
            }

    def diff_candidates(self, members: list[dict[str, Any]]) -> dict[str, Any]:
        self._reader()
        expected = _require_members(members)
        with _transaction(self.connect) as conn:
            locked = self._lock_members(conn, expected)
            pointer = conn.execute("SELECT release_set_id FROM runtime_pointer WHERE label = 'current'").fetchone()
            active_id = pointer[0] if pointer else None
            packages = []
            for item in locked:
                key = item["packageKey"]
                snapshot = load_member_snapshot(conn, item["draftId"])
                base = _derived_snapshot(conn, snapshot)
                active = snapshot_for_release_set(conn, active_id, key) if active_id else None
                packages.append({
                    "packageKey": key, "baseReleaseId": snapshot.get("basedOnReleaseId"),
                    "baseReleaseSetId": _set_id_for_release(conn, snapshot.get("basedOnReleaseId")),
                    "draftId": str(item["draftId"]), "etag": item["etag"],
                    "items": _release_diff(conn, base, snapshot),
                    "activeItems": _release_diff(conn, active, snapshot) if active is not None else [],
                })
            return {"activeReleaseSetId": str(active_id) if active_id else None, "members": packages}

    def diff_set(self, release_set_id: UUID) -> dict[str, Any]:
        self._reader()
        with _transaction(self.connect) as conn:
            packages = []
            for key in MEMBER_ORDER:
                snapshot = snapshot_for_release_set(conn, release_set_id, key)
                packages.append({
                    "packageKey": key, "baseReleaseId": snapshot.get("basedOnReleaseId"),
                    "baseReleaseSetId": _set_id_for_release(conn, snapshot.get("basedOnReleaseId")),
                    "releaseId": snapshot["releaseId"],
                    "items": _release_diff(conn, _derived_snapshot(conn, snapshot), snapshot),
                })
            return {"releaseSetId": str(release_set_id), "members": packages}

    def _lock_members(self, conn, expected: list[dict[str, Any]]) -> list[dict[str, Any]]:
        locked = []
        for item in expected:
            working = find_working_draft(conn, item["packageKey"])
            row = conn.execute(
                "SELECT id, etag, status FROM draft WHERE id = %s FOR UPDATE", (item["draftId"],),
            ).fetchone()
            if row is None or working.id != item["draftId"]:
                raise GovernanceProblem("not_found", "该包内没有指定工作草稿")
            if row[1] != item["etag"]:
                raise GovernanceProblem("draft_conflict", "草稿已被更新，请刷新", etag=row[1])
            if row[2] in {"released", "publishing"}:
                raise GovernanceProblem("draft_conflict", "草稿当前不可校验或发布")
            locked.append(item)
        return locked

    def _begin_publish(
        self, release_tag: str, expected: list[dict[str, Any]], validation_id: UUID, comment: str | None,
    ) -> dict[str, Any]:
        with _transaction(self.connect) as conn:
            locked = self._lock_members(conn, expected)
            run = conn.execute("""
                SELECT release_tag, policy_version, block_publish, invalidated_at
                FROM validation_run WHERE id = %s
            """, (validation_id,)).fetchone()
            if run is None or run[0] != release_tag or run[1] != POLICY_VERSION:
                raise GovernanceProblem("publish_blocked", "联合校验报告不存在或已不匹配")
            if run[3] is not None or run[2]:
                raise GovernanceProblem("publish_blocked", "联合校验未通过或已失效")
            stored = conn.execute("""
                SELECT p.package_key, m.draft_id, m.etag, m.snapshot_json, m.package_id
                FROM validation_member m JOIN package p ON p.id = m.package_id
                WHERE m.validation_id = %s
            """, (validation_id,)).fetchall()
            stored_map = {row[0]: row for row in stored}
            if set(stored_map) != set(MEMBER_ORDER):
                raise GovernanceProblem("publish_blocked", "联合校验成员不完整")
            for item in locked:
                row = stored_map[item["packageKey"]]
                if row[1] != item["draftId"] or row[2] != item["etag"]:
                    raise GovernanceProblem("draft_conflict", "草稿已被更新，请刷新")
                require_validated_catalog(conn, item["packageKey"], row[3])
            existing = conn.execute(
                "SELECT 1 FROM release r JOIN validation_run v ON v.id = r.validation_id WHERE v.release_tag = %s",
                (release_tag,),
            ).fetchone()
            if existing:
                raise GovernanceProblem("publish_blocked", "该版本标签已经发布")
            snapshots = [row[3] for row in stored_map.values()]
            if not any(compare_definitions(conn, _derived_snapshot(conn, item), item) for item in snapshots):
                raise GovernanceProblem("publish_blocked", "当前联合草稿没有待发布的定义变更")
            release_set_id = uuid4()
            job_id = uuid4()
            releases = {key: uuid4() for key in MEMBER_ORDER}
            plan = {
                "releaseTag": release_tag,
                "validationId": str(validation_id),
                "releaseSetId": str(release_set_id),
                "comment": comment,
                "createdAt": _now(),
                "members": [
                    {
                        "packageKey": item["packageKey"],
                        "draftId": str(item["draftId"]),
                        "etag": item["etag"],
                        "packageId": str(stored_map[item["packageKey"]][4]),
                        "releaseId": str(releases[item["packageKey"]]),
                        "snapshot": stored_map[item["packageKey"]][3],
                    }
                    for item in locked
                ],
            }
            conn.execute("""
                INSERT INTO publish_job (id, validation_id, release_set_id, plan_json, status)
                VALUES (%s, %s, %s, %s, 'publishing')
            """, (job_id, validation_id, release_set_id, Jsonb(plan)))
            for item in locked:
                conn.execute("UPDATE draft SET status = 'publishing' WHERE id = %s", (item["draftId"],))
            return {"jobId": job_id, "plan": plan, "validationId": validation_id}

    def _upload_members(self, job: dict[str, Any]) -> dict[str, Any]:
        plan = job["plan"]
        report = {
            "validationId": plan["validationId"],
            "releaseTag": plan["releaseTag"],
            "policyVersion": POLICY_VERSION,
            "members": [
                {"packageKey": item["packageKey"], "draftId": item["draftId"], "etag": item["etag"]}
                for item in plan["members"]
            ],
            "environment": "sample",
        }
        with _transaction(self.connect) as conn:
            items = conn.execute("""
                SELECT check_key, required, applicable, status, message
                FROM validation_item WHERE validation_id = %s ORDER BY check_key
            """, (job["validationId"],)).fetchall()
        report["items"] = [
            {"key": key, "required": required, "applicable": applicable, "status": status, "message": message}
            for key, required, applicable, status, message in items
        ]
        report["blockPublish"] = False
        uploaded: dict[str, Any] = {"members": []}
        core_release_id = next(item["releaseId"] for item in plan["members"] if item["packageKey"] == "core")
        for item in plan["members"]:
            snapshot = item["snapshot"]
            depends = {}
            if item["packageKey"] == "itsm":
                depends = {"core": {"releaseId": core_release_id, "version": plan["releaseTag"]}}
            files = compile_package(
                package_key=item["packageKey"],
                namespace=snapshot["namespace"],
                snapshot=snapshot,
                report=report,
                release_id=UUID(item["releaseId"]),
                version=plan["releaseTag"],
                draft_id=UUID(item["draftId"]),
                etag=item["etag"],
                validation_id=job["validationId"],
                depends_on=depends,
                created_at=plan["createdAt"],
            )
            if snapshot.get("layout"):
                files["layout.json"] = canonical_json(snapshot["layout"])
                manifest = json.loads(files["manifest.json"])
                manifest["files"]["layout.json"] = {
                    "sha256": sha256_bytes(files["layout.json"]),
                    "bytes": len(files["layout.json"]),
                }
                files["manifest.json"] = canonical_json(manifest)
            prefix = _member_prefix(item["packageKey"], plan["releaseTag"], item["releaseId"])
            hashes = {}
            for name, payload in files.items():
                digest = self.store.put_if_absent(prefix + name, payload)
                if sha256_bytes(self.store.get(prefix + name)) != digest:
                    raise GovernanceProblem("publish_blocked", "制品回读摘要不符")
                hashes[name] = digest
            uploaded["members"].append({
                **item,
                "artifactUri": f"s3://{BUCKET}/{prefix}",
                "files": files,
                "hashes": hashes,
                "manifest": json.loads(files["manifest.json"]),
            })
        set_manifest = {
            "schemaVersion": 1,
            "releaseSetId": plan["releaseSetId"],
            "releaseTag": plan["releaseTag"],
            "validationId": plan["validationId"],
            "createdAt": plan["createdAt"],
            "members": [
                {
                    "packageKey": item["packageKey"],
                    "releaseId": item["releaseId"],
                    "version": plan["releaseTag"],
                    "manifestUri": item["artifactUri"] + "manifest.json",
                    "manifestSha256": item["hashes"]["manifest.json"],
                }
                for item in uploaded["members"]
            ],
        }
        payload = canonical_json(set_manifest)
        key = f"release-sets/{plan['releaseSetId']}/manifest.json"
        digest = self.store.put_if_absent(key, payload)
        uploaded["setManifest"] = set_manifest
        uploaded["setSha256"] = digest
        uploaded["report"] = report
        return uploaded

    def _register(self, job: dict[str, Any], artifacts: dict[str, Any]) -> dict[str, Any]:
        plan = job["plan"]
        with _transaction(self.connect) as conn:
            for member in plan["members"]:
                require_validated_catalog(conn, member["packageKey"], member["snapshot"])
            run = conn.execute(
                "SELECT block_publish, invalidated_at FROM validation_run WHERE id = %s",
                (job["validationId"],),
            ).fetchone()
            if run is None or run[0] or run[1] is not None:
                raise GovernanceProblem("publish_blocked", "联合校验未通过或已失效")
            created = {}
            for item in artifacts["members"]:
                snapshot = item["snapshot"]
                registry = json.loads(item["files"]["registry.json"])
                conn.execute("""
                    INSERT INTO release (
                      id, package_id, version, draft_id, etag, validation_id, artifact_uri,
                      report_json, registry_json, manifest_json, manifest_sha256
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    UUID(item["releaseId"]), UUID(item["packageId"]), plan["releaseTag"],
                    UUID(item["draftId"]), item["etag"], job["validationId"],
                    item["artifactUri"],
                    Jsonb(artifacts["report"]), Jsonb(registry), Jsonb(item["manifest"]),
                    item["hashes"]["manifest.json"],
                ))
                created[item["packageKey"]] = {
                    "releaseId": item["releaseId"],
                    "packageId": item["packageId"],
                    "draftId": item["draftId"],
                }
                conn.execute("UPDATE draft SET status = 'released' WHERE id = %s", (UUID(item["draftId"]),))
            conn.execute("""
                INSERT INTO release_set (
                  id, release_tag, validation_id, manifest_uri, manifest_sha256, manifest_json, comment
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (
                UUID(plan["releaseSetId"]), plan["releaseTag"], job["validationId"],
                f"s3://{BUCKET}/release-sets/{plan['releaseSetId']}/manifest.json",
                artifacts["setSha256"], Jsonb(artifacts["setManifest"]), plan.get("comment"),
            ))
            for key in MEMBER_ORDER:
                conn.execute("""
                    INSERT INTO release_set_member (release_set_id, validation_id, package_id, release_id)
                    VALUES (%s, %s, %s, %s)
                """, (
                    UUID(plan["releaseSetId"]), job["validationId"],
                    UUID(created[key]["packageId"]), UUID(created[key]["releaseId"]),
                ))
            core_draft = fork_released_draft(
                conn,
                package_id=UUID(created["core"]["packageId"]),
                source_draft_id=UUID(created["core"]["draftId"]),
                release_id=UUID(created["core"]["releaseId"]),
            )
            itsm_draft = fork_released_draft(
                conn,
                package_id=UUID(created["itsm"]["packageId"]),
                source_draft_id=UUID(created["itsm"]["draftId"]),
                release_id=UUID(created["itsm"]["releaseId"]),
            )
            reconnect_import(
                conn,
                draft_id=itsm_draft,
                imported_package_id=UUID(created["core"]["packageId"]),
                imported_draft_id=core_draft,
            )
            conn.execute(
                "UPDATE publish_job SET status = 'published', progress_json = %s WHERE id = %s",
                (Jsonb({"registered": True}), job["jobId"]),
            )
            _audit(conn, self.principal.actor_id, "release.publish", "ok", {
                "releaseSetId": plan["releaseSetId"], "releaseTag": plan["releaseTag"],
            })
            return {
                "releaseSetId": plan["releaseSetId"],
                "releaseTag": plan["releaseTag"],
                "members": [
                    {"packageKey": key, "releaseId": created[key]["releaseId"]}
                    for key in MEMBER_ORDER
                ],
            }

    def _fail_job(self, job: dict[str, Any], reason: str) -> None:
        try:
            with _transaction(self.connect) as conn:
                status = conn.execute(
                    "SELECT status FROM publish_job WHERE id = %s", (job["jobId"],),
                ).fetchone()
                if status and status[0] == "published":
                    return
                conn.execute(
                    "UPDATE publish_job SET status = 'failed', last_error = %s WHERE id = %s AND status = 'publishing'",
                    (reason, job["jobId"]),
                )
                run = conn.execute(
                    "SELECT invalidated_at, block_publish FROM validation_run WHERE id = %s",
                    (job["validationId"],),
                ).fetchone()
                next_status = "editing" if run is None or run[0] is not None or run[1] else "publishable"
                for item in job["plan"]["members"]:
                    conn.execute(
                        "UPDATE draft SET status = %s WHERE id = %s AND status = 'publishing'",
                        (next_status, UUID(item["draftId"])),
                    )
        except Exception:
            return

    def _preload(self, release_set_id: UUID) -> None:
        with _transaction(self.connect) as conn:
            row = conn.execute("""
                SELECT manifest_uri, manifest_sha256, manifest_json, validation_id
                FROM release_set WHERE id = %s
            """, (release_set_id,)).fetchone()
            if row is None:
                raise GovernanceProblem("not_found", "发布集合不存在")
            members = conn.execute("""
                SELECT r.artifact_uri, r.manifest_sha256, r.manifest_json, p.package_key, r.version, r.id
                FROM release_set_member m
                JOIN release r ON r.id = m.release_id
                JOIN package p ON p.id = m.package_id
                WHERE m.release_set_id = %s
            """, (release_set_id,)).fetchall()
        key = f"release-sets/{release_set_id}/manifest.json"
        payload = self.store.get(key)
        if sha256_bytes(payload) != row[1]:
            raise GovernanceProblem("publish_blocked", "集合清单摘要不符，拒绝激活")
        for artifact_uri, manifest_sha, manifest, package_key, version, release_id in members:
            prefix = _registered_member_prefix(artifact_uri, package_key, version, release_id)
            stored = self.store.get(prefix + "manifest.json")
            if sha256_bytes(stored) != manifest_sha:
                raise GovernanceProblem("publish_blocked", "包清单摘要不符，拒绝激活")
            files = manifest.get("files") or {}
            for name, meta in files.items():
                body = self.store.get(prefix + name)
                if sha256_bytes(body) != meta.get("sha256") or len(body) != meta.get("bytes"):
                    raise GovernanceProblem("publish_blocked", "制品缺失或摘要不符，拒绝激活")


def _derived_snapshot(conn, snapshot: dict[str, Any]) -> dict[str, Any]:
    release_id = snapshot.get("basedOnReleaseId")
    if not release_id:
        return {"revisions": []}
    row = conn.execute("""
        SELECT vm.snapshot_json FROM release r
        JOIN validation_member vm ON vm.validation_id = r.validation_id AND vm.package_id = r.package_id
        WHERE r.id = %s AND r.package_id = %s
    """, (UUID(release_id), UUID(snapshot["packageId"]))).fetchone()
    if row is None:
        raise GovernanceProblem("dependency_unavailable", "找不到草稿实际派生的发布快照")
    return row[0]


def _set_id_for_release(conn, release_id: str | None) -> str | None:
    if not release_id:
        return None
    row = conn.execute(
        "SELECT release_set_id FROM release_set_member WHERE release_id = %s",
        (UUID(str(release_id)),),
    ).fetchone()
    return str(row[0]) if row else None


def _release_diff(conn, base: dict[str, Any], target: dict[str, Any]) -> list[dict[str, Any]]:
    operation = {"restore": "added", "remove": "removed", "replace": "modified"}
    owners = {
        item["elementId"]: item.get("ownerTypeId")
        for snapshot in (base, target)
        for item in snapshot.get("properties") or []
        if item.get("ownerTypeId")
    }
    items = []
    for item in compare_definitions(conn, base, target):
        entry = {
            "elementId": item["elementId"], "kind": item["kind"], "operation": operation[item["change"]],
            "label": item["localName"], "localName": item["localName"], "fields": item.get("fields", []),
        }
        owner = owners.get(item["elementId"])
        if item["kind"] == "property" and owner:
            entry["ownerTypeId"] = owner
        items.append(entry)
    return items
