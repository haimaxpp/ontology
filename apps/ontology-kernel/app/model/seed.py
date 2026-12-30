"""内存种子：S0/S1 联调前可替换为 PG + owlready2。"""

SEED_SPACES = [
    {
        "space": "core",
        "packageKey": "core",
        "namespace": "https://omp.local/ontology/core#",
        "imports": [],
        "draftId": "draft-core-1",
        "releaseId": "0.3.2",
        "counts": {"objectTypes": 7, "linkTypes": 10, "functions": 0, "actions": 0},
    },
    {
        "space": "domain",
        "packageKey": "itsm",
        "namespace": "https://omp.local/ontology/itsm#",
        "imports": ["core"],
        "draftId": "draft-itsm-1",
        "releaseId": "0.3.2",
        "counts": {"objectTypes": 1, "linkTypes": 2, "functions": 4, "actions": 2},
    },
]

_CORE_NODES = [
    {
        "id": "ot-org",
        "localName": "Organization",
        "label": "组织",
        "space": "core",
        "packageKey": "core",
        "primaryKey": "orgCode",
        "propertiesPreview": [
            {"name": "orgCode", "dataType": "string", "required": True},
            {"name": "name", "dataType": "string", "required": True},
        ],
        "propertyCount": 4,
        "instanceCount": 342,
        "mappingRatio": 1.0,
        "colorToken": "core.blue",
        "position": {"x": 80, "y": 70},
    },
    {
        "id": "ot-emp",
        "localName": "Employee",
        "label": "员工",
        "space": "core",
        "packageKey": "core",
        "primaryKey": "employeeId",
        "propertiesPreview": [
            {"name": "employeeId", "dataType": "string", "required": True},
            {"name": "name", "dataType": "string", "required": True},
        ],
        "propertyCount": 4,
        "instanceCount": 1280,
        "mappingRatio": 0.75,
        "colorToken": "core.purple",
        "position": {"x": 80, "y": 360},
    },
]

_CORE_EDGES = [
    {
        "id": "lk-worksin",
        "localName": "worksIn",
        "label": "任职于",
        "sourceTypeId": "ot-emp",
        "targetTypeId": "ot-org",
        "cardinality": "N:1",
    }
]

_ITSM_NODES = [
    {
        "id": "ot-inc",
        "localName": "Incident",
        "label": "故障单",
        "space": "domain",
        "packageKey": "itsm",
        "primaryKey": "ticketNo",
        "propertiesPreview": [
            {"name": "ticketNo", "dataType": "string", "required": True},
            {"name": "title", "dataType": "string", "required": True},
        ],
        "propertyCount": 4,
        "instanceCount": None,
        "mappingRatio": 0.8,
        "colorToken": "domain.slate",
        "position": {"x": 420, "y": 200},
    }
]

_ITSM_EDGES = [
    {
        "id": "lk-reported",
        "localName": "reportedBy",
        "label": "报告人",
        "sourceTypeId": "ot-inc",
        "targetTypeId": "ot-emp",
        "cardinality": "N:1",
    }
]


def canvas_for_package(package_key: str, mode: str = "draft") -> dict:
    if package_key == "itsm":
        nodes = _CORE_NODES + _ITSM_NODES
        edges = _CORE_EDGES + _ITSM_EDGES
    elif package_key == "all":
        nodes = _CORE_NODES + _ITSM_NODES
        edges = _CORE_EDGES + _ITSM_EDGES
    else:
        nodes = list(_CORE_NODES)
        edges = list(_CORE_EDGES)
    return {"packageKey": package_key, "mode": mode, "nodes": nodes, "edges": edges}
