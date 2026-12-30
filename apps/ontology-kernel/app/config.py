from pydantic import BaseModel


class Settings(BaseModel):
    app_name: str = "ontology-kernel"
    release_id: str = "0.3.2"
    mcp_tools: tuple[str, ...] = (
        "query_object",
        "traverse_graph",
        "semantic_search",
        "execute_action",
        "get_evidence",
    )


settings = Settings()
