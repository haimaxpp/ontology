"""A local graph may show prefixes, but may not invent a longer path."""

from app.runtime.graph_paths import DirectedLink, Neighbors, Visit, build_graph


def test_graph_only_follows_prefixes_of_declared_paths() -> None:
    registry = {"properties": {}, "links": {
        "assigned": {"localName": "assignedTo", "sourceTypeId": "incident", "targetTypeId": "employee"},
        "organization": {"localName": "worksIn", "sourceTypeId": "employee", "targetTypeId": "org"},
    }}
    assign = {"linkTypeId": "assigned", "direction": "forward"}
    works = {"linkTypeId": "organization", "direction": "forward"}
    scenario = {"includeLinkIds": ["assigned", "organization"], "relationPaths": [[assign], [works]]}
    root = Visit({"elementId": "incident"}, "ticket", {}, "api")

    def neighbors(origin: Visit, hop: DirectedLink) -> Neighbors:
        return Neighbors((Visit({"elementId": hop.target}, hop.target, {}, "api"),))

    separate = build_graph(registry, scenario, root, 2, neighbors)
    chained = build_graph(registry, {**scenario, "relationPaths": [[assign, works]]}, root, 2, neighbors)

    assert [node["id"] for node in separate["nodes"]] == ["ticket", "employee"]
    assert [node["id"] for node in chained["nodes"]] == ["ticket", "employee", "org"]
