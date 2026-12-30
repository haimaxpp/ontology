"""Walk declared sample paths. Missing keys stop; names are never guessed."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.adapters.sample.catalog import SampleCatalog
from app.model.binding_contracts import ContractRejected, resolve_relation_hop
from app.model.binding_contracts import RelationBinding
from uuid import UUID

_ZERO = UUID("00000000-0000-4000-8000-000000000000")


def walk_declared_path(
    catalog: SampleCatalog,
    *,
    start_type: str,
    start_key: str,
    path: tuple[tuple[str, str], ...],
    environment: str,
    caller_roles: tuple[str, ...],
) -> dict[str, Any]:
    if environment not in {"sample", "live"}:
        raise ContractRejected("validation_error", "environment 必须是 sample 或 live")
    if environment == "live":
        raise ContractRejected("validation_error", "样例遍历不能记为 live")
    if "itsm_ops" not in caller_roles and "itsm_user" not in caller_roles:
        raise ContractRejected("not_authorized", "当前主体无权读取该跳目标")
    current_type = start_type
    current_key = start_key
    hops: list[dict[str, Any]] = []
    trace_id = str(uuid4())
    collected = datetime.now(UTC).isoformat()
    for link_name, direction in path:
        binding_spec = catalog.bindings.get(link_name)
        if binding_spec is None:
            return {
                "status": "unresolved",
                "code": "validation_error",
                "readiness": "defined",
                "environment": environment,
                "hops": hops,
                "traceId": trace_id,
            }
        if direction != "forward":
            return {
                "status": "unresolved",
                "code": "validation_error",
                "readiness": "bound",
                "environment": environment,
                "hops": hops,
                "traceId": trace_id,
            }
        record = catalog.records.get(current_type, {}).get(current_key)
        if record is None:
            return {
                "status": "unresolved",
                "code": "validation_error",
                "readiness": "bound",
                "environment": environment,
                "hops": hops,
                "traceId": trace_id,
            }
        binding = RelationBinding(
            link_type_id=_ZERO,
            direction="forward",
            source_type_id=_ZERO,
            target_type_id=_ZERO,
            source_key_id=_ZERO,
            target_key_id=_ZERO,
            resolver_kind="key",
            source_property=binding_spec["sourceProperty"],
            target_primary_key=binding_spec["targetPrimaryKey"],
        )
        try:
            resolved = resolve_relation_hop(binding, record, authorized=True)
        except ContractRejected as problem:
            return {
                "status": "unresolved",
                "code": problem.code,
                "readiness": "bound",
                "environment": environment,
                "hops": hops,
                "traceId": trace_id,
                "availableKeys": problem.details.get("availableKeys", sorted(record)),
                "sourceProperty": binding.source_property,
            }
        target_key = str(resolved["sourceKey"])
        target_type = binding_spec["targetType"]
        target = catalog.records.get(target_type, {}).get(target_key)
        if target is None:
            return {
                "status": "unresolved",
                "code": "validation_error",
                "readiness": "bound",
                "environment": environment,
                "hops": hops,
                "traceId": trace_id,
            }
        hops.append({
            "link": link_name,
            "direction": direction,
            "sourceKey": target_key,
            "targetKey": target.get(binding_spec["targetPrimaryKey"]),
            "source": record.get("source"),
            "collectedAt": collected,
            "evidenceId": f"ev-sample-{link_name}-{current_key}",
            "traceId": trace_id,
            "environment": environment,
            "resolverKind": "key",
        })
        current_type = target_type
        current_key = target_key
    return {
        "status": "resolved",
        "readiness": "verified",
        "environment": environment,
        "hops": hops,
        "traceId": trace_id,
    }
