"""Trusted runtime request context. Client role fields are never accepted."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID, uuid4

from app.identity import IdentityPrincipal
from app.model.draft_changes import GovernanceProblem


FORBIDDEN_CLIENT_FIELDS = frozenset({
    "role", "roles", "operatorId", "employeeCode", "userId", "releaseId",
    "sql", "table", "tableName", "channel", "queryRoute", "statement",
})


@dataclass(frozen=True, slots=True)
class RequestContext:
    principal: IdentityPrincipal
    release_set_id: UUID
    pointer_version: int
    scenario_key: str
    package_key: str
    trace_id: str

    @property
    def roles(self) -> frozenset[str]:
        return self.principal.roles


def reject_forged_fields(body: dict) -> None:
    forged = sorted(FORBIDDEN_CLIENT_FIELDS.intersection(body))
    if forged:
        raise GovernanceProblem("validation_error", "运行时不接受客户端自报身份或版本字段")
    params = body.get("params")
    if isinstance(params, dict):
        nested = sorted(FORBIDDEN_CLIENT_FIELDS.intersection(params))
        if nested:
            raise GovernanceProblem("validation_error", "运行时不接受客户端自报身份或版本字段")


def require_runtime_reader(principal: IdentityPrincipal) -> None:
    if not principal.actor_id:
        raise GovernanceProblem("unauthenticated", "运行时需要可信登录身份")


def new_trace_id() -> str:
    return str(uuid4())
