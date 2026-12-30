"""Compile a frozen snapshot into OWL, SHACL, registry and manifests."""

from __future__ import annotations

import hashlib
import json
from typing import Any
from uuid import UUID


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def canonical_json(payload: dict[str, Any] | list[Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def compile_package(
    *,
    package_key: str,
    namespace: str,
    snapshot: dict[str, Any],
    report: dict[str, Any],
    release_id: UUID,
    version: str,
    draft_id: UUID,
    etag: int,
    validation_id: UUID,
    depends_on: dict[str, Any],
    created_at: str,
) -> dict[str, bytes]:
    owl = _owl(namespace, snapshot)
    shapes = _shapes(namespace, snapshot)
    registry = canonical_json({
        "schemaVersion": 1,
        "packageKey": package_key,
        "releaseId": str(release_id),
        "objectTypes": snapshot.get("objectTypes", []),
        "properties": snapshot.get("properties", []),
        "linkTypes": snapshot.get("linkTypes", []),
        "functions": snapshot.get("functions", []),
        "actions": snapshot.get("actions", []),
        "scenarios": snapshot.get("scenarios", []),
        "resolvers": snapshot.get("resolvers", []),
        "bindings": snapshot.get("bindings", []),
        "dataBindings": snapshot.get("dataBindings", []),
        "queryRoutes": snapshot.get("queryRoutes", []),
    })
    report_bytes = canonical_json(report)
    files = {
        "model.owl": owl,
        "shapes.ttl": shapes,
        "registry.json": registry,
        "report.json": report_bytes,
    }
    manifest = {
        "schemaVersion": 1,
        "releaseId": str(release_id),
        "packageKey": package_key,
        "version": version,
        "draftId": str(draft_id),
        "etag": etag,
        "basedOnReleaseId": snapshot.get("basedOnReleaseId"),
        "revisions": snapshot.get("revisions", []),
        "validationId": str(validation_id),
        "createdAt": created_at,
        "files": {
            name: {"sha256": sha256_bytes(content), "bytes": len(content)}
            for name, content in files.items()
        },
        "dependsOn": depends_on,
    }
    files["manifest.json"] = canonical_json(manifest)
    return files


def _owl(namespace: str, snapshot: dict[str, Any]) -> bytes:
    lines = [
        "@prefix : <" + namespace + "> .",
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .",
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .",
        f"<{namespace[:-1]}> a owl:Ontology .",
    ]
    for item in snapshot.get("objectTypes", []):
        lines.append(f":{item['localName']} a owl:Class .")
    for item in snapshot.get("properties", []):
        lines.append(f":{item['localName']} a owl:DatatypeProperty .")
    for item in snapshot.get("linkTypes", []):
        lines.append(f":{item['localName']} a owl:ObjectProperty .")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _shapes(namespace: str, snapshot: dict[str, Any]) -> bytes:
    lines = [
        "@prefix : <" + namespace + "> .",
        "@prefix sh: <http://www.w3.org/ns/shacl#> .",
    ]
    for item in snapshot.get("objectTypes", []):
        pk = item.get("primaryKey") or "id"
        lines.extend([
            f":{item['localName']}Shape a sh:NodeShape ;",
            f"  sh:targetClass :{item['localName']} ;",
            f"  sh:property [ sh:path :{pk} ; sh:minCount 1 ; sh:datatype <http://www.w3.org/2001/XMLSchema#string> ] .",
        ])
    return ("\n".join(lines) + "\n").encode("utf-8")
