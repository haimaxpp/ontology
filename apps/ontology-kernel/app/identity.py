"""Local password hashing, session tokens and trusted principals."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.model.draft_changes import GovernancePrincipal, GovernanceProblem

SESSION_TTL = timedelta(hours=8)
_HASH_SCHEME = "pbkdf2_sha256"
_HASH_ROUNDS = 210_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), _HASH_ROUNDS).hex()
    return f"{_HASH_SCHEME}${_HASH_ROUNDS}${salt}${digest}"


_DUMMY_PASSWORD_HASH = hash_password("ontocore-dummy-password")


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, rounds, salt, digest = stored.split("$", 3)
        expected = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), salt.encode(), int(rounds),
        ).hex()
    except (TypeError, ValueError):
        return False
    return scheme == _HASH_SCHEME and hmac.compare_digest(expected, digest)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def session_expiry(now: datetime | None = None) -> datetime:
    return (now or datetime.now(UTC)) + SESSION_TTL


def effective_roles(roles: list[str] | tuple[str, ...], employee_code: str | None) -> tuple[str, ...]:
    granted = [role for role in roles if role != "authenticated_employee"]
    if employee_code and employee_code.strip():
        granted.append("authenticated_employee")
    return tuple(dict.fromkeys(granted))


@dataclass(frozen=True, slots=True)
class IdentityPrincipal:
    actor_id: str
    display_name: str
    employee_code: str | None
    roles: frozenset[str]
    writable_packages: frozenset[str]

    def require_engineer(self) -> None:
        if not self.actor_id or "ont_engineer" not in self.roles:
            raise GovernanceProblem("not_authorized", "当前主体没有建模写权限")

    def require_package(self, package_key: str) -> None:
        self.require_engineer()
        if package_key not in self.writable_packages:
            raise GovernanceProblem("not_authorized", "当前主体没有该包的建模写权限")

    def require_reviewer(self) -> None:
        if not self.actor_id or not ({"ont_engineer", "reviewer"} & self.roles):
            raise GovernanceProblem("not_authorized", "当前主体没有发布审核权限")

    def require_runtime_switch(self) -> None:
        if not self.actor_id or "ont_engineer" not in self.roles:
            raise GovernanceProblem("not_authorized", "当前主体没有运行切换权限")

    def as_governance(self) -> GovernancePrincipal:
        return GovernancePrincipal(self.actor_id, self.roles, self.writable_packages)
