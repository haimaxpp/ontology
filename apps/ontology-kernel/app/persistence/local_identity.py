"""PostgreSQL access for local users and hashed login sessions."""

from datetime import datetime
from uuid import UUID

from psycopg import Connection, IntegrityError
from psycopg.rows import TupleRow

from app.identity import IdentityPrincipal, effective_roles, hash_token
from app.model.draft_changes import GovernanceProblem


def find_user_by_username(conn: Connection[TupleRow], username: str) -> tuple | None:
    return conn.execute(
        """
        SELECT id, username, password_hash, display_name, roles, employee_code
        FROM local_user WHERE username = %s
        """,
        (username,),
    ).fetchone()


def package_grants(conn: Connection[TupleRow], user_id: UUID) -> frozenset[str]:
    rows = conn.execute(
        "SELECT package_key FROM local_user_package WHERE user_id = %s", (user_id,),
    ).fetchall()
    return frozenset(row[0] for row in rows)


def insert_session(
    conn: Connection[TupleRow], user_id: UUID, token: str, expires_at: datetime,
) -> None:
    conn.execute(
        "INSERT INTO local_session (user_id, token_hash, expires_at) VALUES (%s, %s, %s)",
        (user_id, hash_token(token), expires_at),
    )


def delete_session(conn: Connection[TupleRow], token: str) -> None:
    conn.execute("DELETE FROM local_session WHERE token_hash = %s", (hash_token(token),))


def _normalized_roles(roles: list[str]) -> list[str]:
    cleaned = [role.strip() for role in roles if role and role.strip()]
    if "authenticated_employee" in cleaned:
        raise GovernanceProblem("validation_error", "不能手工赋予 authenticated_employee")
    return list(dict.fromkeys(cleaned))


def _user_payload(conn: Connection[TupleRow], user_id: UUID) -> dict[str, object]:
    row = conn.execute(
        "SELECT id, username, display_name, roles, employee_code FROM local_user WHERE id = %s",
        (user_id,),
    ).fetchone()
    if row is None:
        raise GovernanceProblem("not_found", "用户不存在")
    grants = sorted(package_grants(conn, user_id))
    return {
        "userId": str(row[0]), "username": row[1], "displayName": row[2],
        "roles": sorted(effective_roles(row[3], row[4])), "employeeCode": row[4],
        "packages": grants,
    }


def create_user(
    conn: Connection[TupleRow], *, username: str, password_hash: str, display_name: str,
    roles: list[str], employee_code: str | None, packages: list[str],
) -> dict[str, object]:
    try:
        user_id = conn.execute(
            """
            INSERT INTO local_user (username, password_hash, display_name, roles, employee_code)
            VALUES (%s, %s, %s, %s, %s) RETURNING id
            """,
            (username, password_hash, display_name, _normalized_roles(roles), employee_code),
        ).fetchone()[0]
        _replace_packages(conn, user_id, packages)
    except IntegrityError as error:
        raise GovernanceProblem("validation_error", "用户名或包授权不符合约束") from error
    return _user_payload(conn, user_id)


def update_user(
    conn: Connection[TupleRow], user_id: UUID, *,
    roles: list[str] | None, employee_code: str | None, packages: list[str] | None,
    employee_code_set: bool,
) -> dict[str, object]:
    current = conn.execute("SELECT id FROM local_user WHERE id = %s", (user_id,)).fetchone()
    if current is None:
        raise GovernanceProblem("not_found", "用户不存在")
    if roles is not None:
        conn.execute("UPDATE local_user SET roles = %s WHERE id = %s", (_normalized_roles(roles), user_id))
    if employee_code_set:
        conn.execute("UPDATE local_user SET employee_code = %s WHERE id = %s", (employee_code, user_id))
    if packages is not None:
        try:
            _replace_packages(conn, user_id, packages)
        except IntegrityError as error:
            raise GovernanceProblem("validation_error", "用户名或包授权不符合约束") from error
    return _user_payload(conn, user_id)


def _replace_packages(conn: Connection[TupleRow], user_id: UUID, packages: list[str]) -> None:
    conn.execute("DELETE FROM local_user_package WHERE user_id = %s", (user_id,))
    for package_key in dict.fromkeys(packages):
        conn.execute(
            "INSERT INTO local_user_package (user_id, package_key) VALUES (%s, %s)",
            (user_id, package_key),
        )


def load_principal(conn: Connection[TupleRow], token: str) -> IdentityPrincipal:
    row = conn.execute(
        """
        SELECT u.id, u.display_name, u.employee_code, u.roles
        FROM local_session s JOIN local_user u ON u.id = s.user_id
        WHERE s.token_hash = %s AND s.expires_at > now()
        """,
        (hash_token(token),),
    ).fetchone()
    if row is None:
        raise GovernanceProblem("unauthenticated", "登录已失效，请重新登录")
    user_id, display_name, employee_code, roles = row
    return IdentityPrincipal(
        str(user_id), display_name, employee_code,
        frozenset(effective_roles(roles, employee_code)),
        package_grants(conn, user_id),
    )
