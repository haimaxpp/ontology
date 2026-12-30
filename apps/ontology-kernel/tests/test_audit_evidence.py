from datetime import UTC, datetime

import pytest

from app.audit import AuditReader
from app.identity import IdentityPrincipal


@pytest.mark.parametrize(
    "detail, reason_code, stop_codes",
    [
        ({"channel": "api", "code": "adapter_error"}, "adapter_error", []),
        ({"channel": "sql", "code": "not_found"}, "not_found", []),
        ({"channel": "api", "stopCodes": ["missing_key", "schema_drift"]}, None, ["missing_key", "schema_drift"]),
        ({"channel": "api"}, None, []),
    ],
)
def test_read_evidence_projects_reason_codes_without_raw_details(
    detail: dict, reason_code: str | None, stop_codes: list[str],
) -> None:
    def unexpected_connection() -> None:
        pytest.fail("Evidence row projection must not use the database")

    principal = IdentityPrincipal("sample-reader", "Reader", None, frozenset(), frozenset())
    reader = AuditReader(unexpected_connection, principal)
    row = {
        "id": 1, "created_at": datetime(2026, 12, 28, tzinfo=UTC), "trace_id": "sample-trace",
        "evidence_id": "sample-evidence", "actor_id": principal.actor_id, "capability": "get_incident",
        "environment": "sample", "outcome": "failed", "scenario_key": "sample-scenario",
        "package_key": "itsm", "release_set_id": "sample-release",
        "detail": {**detail, "message": "Internal upstream response", "record": {"marker": "sample-source"}},
    }

    projected = reader._evidence_row(row)

    assert projected["traceId"] == row["trace_id"]
    assert projected["channel"] == detail["channel"]
    assert projected["reasonCode"] == reason_code
    assert projected["stopCodes"] == stop_codes
    assert not {"detail", "message", "record"}.intersection(projected)
