"""Sample runtime keyset cursors bound to the trusted request context."""

import hashlib
import hmac
import json
import secrets

from app.model.draft_changes import GovernanceProblem
from app.projections.filters import is_exact_ticket
from app.runtime.context import RequestContext

# In-process sample service only. Restart invalidates cursors, not published records.
_CURSOR_KEY = secrets.token_bytes(32)


def _signature(ctx: RequestContext, payload: str, type_id: str, scope: str) -> str:
    context = json.dumps([
        str(ctx.principal.actor_id), ctx.principal.employee_code, sorted(ctx.roles),
        ctx.package_key, ctx.scenario_key, type_id, scope, payload,
    ], separators=(",", ":"))
    return hmac.new(_CURSOR_KEY, context.encode(), hashlib.sha256).hexdigest()


def make_cursor(ctx: RequestContext, type_id: str, scope: str, ticket: str) -> str:
    payload = f"{ctx.release_set_id}:{ctx.pointer_version}:{ticket}"
    return f"{payload}:{_signature(ctx, payload, type_id, scope)}"


def read_cursor(ctx: RequestContext, type_id: str, scope: str, cursor: object) -> str | None:
    if cursor in (None, ""):
        return None
    invalid = GovernanceProblem("validation_error", "列表游标无效，请从第一页重新查询")
    if not isinstance(cursor, str) or len(cursor) > 150 or not cursor.isascii():
        raise invalid
    parts = cursor.split(":")
    if len(parts) != 4 or not is_exact_ticket(parts[2]):
        raise invalid
    release_id, version, ticket, signature = parts
    if not hmac.compare_digest(signature, _signature(ctx, ":".join(parts[:3]), type_id, scope)):
        raise invalid
    if release_id != str(ctx.release_set_id) or version != str(ctx.pointer_version):
        raise GovernanceProblem("release_changed", "列表游标与当前运行集合不一致")
    return ticket
