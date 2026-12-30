"""Turn a reviewed selection into ordinary draft operations, never runtime registrations."""

from collections import defaultdict
from typing import Any
from uuid import UUID

from app.model.draft_changes import GovernanceProblem

CandidateRow = tuple[UUID, str, dict[str, Any], str, list[UUID] | None, str | None]


def _object(payload: dict) -> dict:
    name = payload["localName"]
    primary_key = payload.get("primaryKey") or "id"
    return {
        "kind": "create_object_type", "localName": name, "label": payload.get("label") or name,
        "primaryKey": primary_key, "primaryKeyLabel": payload.get("primaryKeyLabel") or primary_key,
    }


def _qualify(package_key: str, reference: str) -> str:
    return reference if ":" in reference else f"{package_key}:{reference}"


def _relationship(package_key: str, payload: dict) -> dict:
    return {
        "kind": "create_link_type", "localName": payload["localName"], "label": payload.get("label"),
        "sourceRef": f"{package_key}:{payload['ownerLocalName']}",
        "targetRef": _qualify(package_key, payload["targetRef"]), "cardinality": payload["cardinality"],
    }


def _property(payload: dict) -> dict:
    return {
        "kind": "create_property", "localName": payload["localName"], "label": payload.get("label") or payload["localName"],
        "dataType": payload.get("dataType") or "string", "ownerLocalName": payload["ownerLocalName"],
        "ownerTypeId": payload.get("ownerTypeId"),
    }


def _binding(payload: dict, plan: dict, field: dict) -> dict:
    return {
        "kind": "create_data_binding", "targetKind": "property", "ownerLocalName": payload["ownerLocalName"],
        "propertyLocalName": payload["localName"], "ownerTypeId": payload.get("ownerTypeId"),
        "targetId": payload.get("elementId"), "system": "itsm-middle", "path": field.get("columnName"),
        "columnName": field.get("columnName"), "mode": "virtual", "freshness": {"kind": "live"},
        "tableId": plan.get("tableId"), "snapshotId": plan.get("snapshotId"), "columnId": field.get("columnId"),
    }


def _merge_aliases(creates: dict[str, dict], existing: dict[str, dict], aliases: dict[str, list[str]]) -> list[dict]:
    updates = []
    for owner, names in aliases.items():
        if owner in creates:
            creates[owner] = {**creates[owner], "synonyms": list(dict.fromkeys(names))}
            continue
        target = existing.get(owner)
        if target is None:
            raise GovernanceProblem("impact_blocked", "同义词只能用于本包已有或同时选中的对象")
        synonyms = target.get("synonyms") or []
        combined = list(dict.fromkeys([*synonyms, *names]))
        if combined != synonyms:
            updates.append({
                "kind": "update_object_type", "elementId": target["elementId"],
                "baseRevisionId": target["revisionId"], "synonyms": combined,
            })
    return updates


def candidate_operations(
    package_key: str, rows: list[CandidateRow], selected: set[UUID],
    objects: dict[str, dict], properties: dict[tuple[str, str], dict],
) -> list[dict]:
    creates: dict[str, dict] = {}
    props: dict[tuple[str, str], dict] = {}
    aliases: dict[str, list[str]] = defaultdict(list)
    relations = []
    bindings = {}
    for _, kind, payload, status, dependencies, _ in rows:
        if status != "pending":
            raise GovernanceProblem("validation_error", "只能采纳待审候选")
        if set(dependencies or []) - selected:
            raise GovernanceProblem("impact_blocked", "所选候选缺少依赖")
        if kind == "object_type":
            _add_object(creates, objects, payload)
    for _, kind, payload, *_ in rows:
        if kind == "property":
            key = (payload["ownerLocalName"], payload["localName"])
            plan = payload.get("bindingPlan")
            owner = creates.get(key[0]) or objects.get(key[0])
            # A catalog key candidate binds the existing/implicit semantic key; it does not rename it.
            if not (plan and payload.get("primaryKeyProperty") and owner and owner["primaryKey"] == key[1]):
                _add_property(props, creates, properties, key, payload)
            if plan:
                for field in plan.get("fields") or []:
                    bindings[(key, plan["tableId"], field["columnId"])] = _binding(payload, plan, field)
        elif kind == "link_type":
            relations.append(_relationship(package_key, payload))
        elif kind == "alias":
            aliases[payload["ownerLocalName"]].append(payload["label"])
    updates = _merge_aliases(creates, objects, aliases)
    operations = [*creates.values(), *props.values(), *relations, *updates, *bindings.values()]
    if not operations:
        raise GovernanceProblem("validation_error", "没有可写入的候选差异")
    return operations


def _add_object(creates: dict[str, dict], existing: dict[str, dict], payload: dict) -> None:
    operation = _object(payload)
    name = payload["localName"]
    prior = existing.get(name) or creates.get(name)
    if prior and any(prior[field] != operation[field] for field in ("primaryKey", "label")):
        raise GovernanceProblem("impact_blocked", "同名对象的标签或业务主键冲突")
    if name in creates and creates[name]["primaryKeyLabel"] != operation["primaryKeyLabel"]:
        raise GovernanceProblem("impact_blocked", "同名对象的业务主键标签冲突")
    if not prior:
        creates[name] = operation


def _add_property(
    props: dict[tuple[str, str], dict], creates: dict[str, dict], properties: dict[tuple[str, str], dict],
    key: tuple[str, str], payload: dict,
) -> None:
    operation = _property(payload)
    owner, name = key
    prior = properties.get(key) or props.get(key)
    if prior:
        if any(prior[field] != operation[field] for field in ("dataType", "label")):
            raise GovernanceProblem("impact_blocked", "同名属性的类型或标签冲突")
        return
    created_owner = creates.get(owner)
    if created_owner and created_owner["primaryKey"] == name:
        if operation["dataType"] != "string" or operation["label"] != created_owner["primaryKeyLabel"]:
            raise GovernanceProblem("impact_blocked", "主键属性须与对象定义中的字符串主键及标签一致")
        return
    props[key] = operation
