"""Local login routes. Production identity storage is not connected by default."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import get_identity_connection
from app.api.governance import GovernanceRoute
from app.governance import ConnectionFactory
from uuid import UUID

from app.identity import (
    SESSION_TTL, _DUMMY_PASSWORD_HASH, hash_password, new_session_token,
    session_expiry, verify_password,
)
from app.model.draft_changes import GovernanceProblem
from app.persistence import local_identity as store

router = APIRouter(prefix="/api/v1", tags=["local-identity"], route_class=GovernanceRoute)


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise GovernanceProblem("unauthenticated", "需要登录后才能继续")
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise GovernanceProblem("unauthenticated", "需要登录后才能继续")
    return token


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


def _principal_payload(principal, token: str | None = None) -> dict[str, object]:
    payload = {
        "userId": principal.actor_id,
        "displayName": principal.display_name,
        "roles": sorted(principal.roles),
        "employeeCode": principal.employee_code,
    }
    if token is not None:
        payload.update({"token": token, "expiresIn": int(SESSION_TTL.total_seconds())})
    return payload


@router.post("/auth/login")
def login(
    body: LoginBody,
    factory: Annotated[ConnectionFactory, Depends(get_identity_connection)],
) -> dict[str, object]:
    with factory() as conn:
        with conn.transaction():
            user = store.find_user_by_username(conn, body.username.strip())
            password_ok = verify_password(
                body.password, user[2] if user is not None else _DUMMY_PASSWORD_HASH,
            )
            if user is None or not password_ok:
                raise GovernanceProblem("unauthenticated", "用户名或口令不正确")
            token = new_session_token()
            store.insert_session(conn, user[0], token, session_expiry())
            principal = store.load_principal(conn, token)
    return _principal_payload(principal, token)


@router.get("/auth/me")
def me(
    factory: Annotated[ConnectionFactory, Depends(get_identity_connection)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, object]:
    token = _bearer(authorization)
    with factory() as conn:
        return _principal_payload(store.load_principal(conn, token))


@router.post("/auth/logout")
def logout(
    factory: Annotated[ConnectionFactory, Depends(get_identity_connection)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    token = _bearer(authorization)
    with factory() as conn:
        with conn.transaction():
            store.load_principal(conn, token)
            store.delete_session(conn, token)
    return {"status": "ok"}


class CreateUserBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)
    display_name: str = Field(alias="displayName", min_length=1, max_length=64)
    roles: list[str] = Field(default_factory=list)
    employee_code: str | None = Field(default=None, alias="employeeCode")
    packages: list[str] = Field(default_factory=list)


class UpdateUserBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    roles: list[str] | None = None
    employee_code: str | None = Field(default=None, alias="employeeCode")
    packages: list[str] | None = None


def _require_admin(request: Request, factory: ConnectionFactory):
    principal = principal_from_request(request, factory)
    principal.require_engineer()
    return principal


@router.post("/admin/users")
def create_user(
    body: CreateUserBody, request: Request,
    factory: Annotated[ConnectionFactory, Depends(get_identity_connection)],
) -> dict[str, object]:
    _require_admin(request, factory)
    with factory() as conn:
        with conn.transaction():
            return store.create_user(
                conn, username=body.username.strip(), password_hash=hash_password(body.password),
                display_name=body.display_name.strip(), roles=body.roles,
                employee_code=body.employee_code, packages=body.packages,
            )


@router.patch("/admin/users/{userId}")
def update_user(
    user_id: Annotated[UUID, Path(alias="userId")], body: UpdateUserBody, request: Request,
    factory: Annotated[ConnectionFactory, Depends(get_identity_connection)],
) -> dict[str, object]:
    _require_admin(request, factory)
    with factory() as conn:
        with conn.transaction():
            return store.update_user(
                conn, user_id, roles=body.roles, employee_code=body.employee_code,
                packages=body.packages, employee_code_set="employee_code" in body.model_fields_set,
            )


def principal_from_request(request: Request, factory: ConnectionFactory):
    token = _bearer(request.headers.get("Authorization"))
    with factory() as conn:
        return store.load_principal(conn, token)
