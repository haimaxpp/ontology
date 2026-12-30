"""Synthetic Core/ITSM instances for P1-06 rehearsal. Never loaded as live."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import islice
from typing import Any

from app.model.binding_contracts import ContractRejected
from app.model.draft_changes import GovernanceProblem


class SampleApiState:
    fail = False

    def list_employees_by_org(self, org_code: str, *, limit: int) -> list[str]:
        if self.fail:
            raise GovernanceProblem("adapter_error", "业务 API 读取失败，未改走其他渠道")
        keys = (
            key for key, record in sorted(SAMPLE_CATALOG.records["Employee"].items())
            if record.get("orgCode") == org_code
        )
        return list(islice(keys, limit))


SAMPLE_API = SampleApiState()


@dataclass(frozen=True, slots=True)
class SampleCatalog:
    records: dict[str, dict[str, dict[str, Any]]]
    bindings: dict[str, dict[str, Any]]
    projections: dict[str, dict[str, Any]]

    def without_binding(self, link_name: str) -> SampleCatalog:
        bindings = deepcopy(self.bindings)
        bindings.pop(link_name, None)
        return SampleCatalog(deepcopy(self.records), bindings, deepcopy(self.projections))

    def projection_batch(self, spec_key: str) -> dict[str, Any]:
        batch = self.projections.get(spec_key)
        if batch is None:
            raise ContractRejected("validation_error", "未登记投影测试批次")
        return dict(batch)

    def require_fresh_projection(
        self, batch: dict[str, Any], *, collected_at: datetime, now: datetime,
    ) -> None:
        if collected_at.utcoffset() is None or now.utcoffset() is None:
            raise ContractRejected("stale_evidence", "投影采集与核验时间必须包含时区")
        age = (now.astimezone(UTC) - collected_at.astimezone(UTC)).total_seconds()
        if not 0 <= age <= int(batch["maxAgeSeconds"]):
            raise ContractRejected("stale_evidence", "投影批次已过期或采集时间在未来")


SAMPLE_CATALOG = SampleCatalog(
    records={
        "Incident": {
            "GZ00000086": {
                "ticketNo": "GZ00000086",
                "reporterCode": "10001",
                "assigneeCode": "10002",
                "assigneeName": "李四",
                "ciId": "CI-01",
                "status": "处理中",
                "rawStatus": 2,
                "summary": "VPN 连上后立刻断开",
                "source": "itsm.sample",
            },
            "GZ00000087": {
                "ticketNo": "GZ00000087",
                "reporterCode": "10001",
                "assigneeName": "王五",
                "status": "处理中",
                "rawStatus": 2,
                "summary": "邮箱无法登录",
                "source": "itsm.sample",
            },
            "GZ00000021": {
                "ticketNo": "GZ00000021",
                "reporterCode": "10002",
                "assigneeCode": "10002",
                "assigneeName": "李四",
                "status": "关闭",
                "rawStatus": 5,
                "summary": "VPN 频繁掉线",
                "closeNotes": "重启 VPN 客户端后重连，并清理本地证书缓存。",
                "source": "itsm.sample",
            },
        },
        "Employee": {
            "10001": {
                "employeeCode": "10001",
                "orgCode": "ORG-01",
                "source": "core.sample",
            },
            "10002": {
                "employeeCode": "10002",
                "orgCode": "ORG-02",
                "source": "core.sample",
            },
        },
        "Organization": {
            "ORG-01": {
                "orgCode": "ORG-01",
                "label": "研发部",
                "source": "core.sample",
            },
            "ORG-02": {
                "orgCode": "ORG-02",
                "label": "信息化部",
                "source": "core.sample",
            },
        },
        "LeaveRequest": {
            "OA-001": {
                "leaveNo": "OA-001",
                "applicantCode": "10001",
                "applicantName": "张三",
                "status": "submitted",
                "source": "oa.sample",
            },
            "OA-002": {
                "leaveNo": "OA-002",
                "applicantName": "张三",
                "status": "submitted",
                "source": "oa.sample",
            },
        },
        "ConfigurationItem": {
            "CI-01": {
                "ciId": "CI-01",
                "label": "VPN 网关",
                "source": "itsm.sample",
            },
        },
        "SupportGroup": {
            "SG-01": {
                "groupId": "SG-01",
                "label": "一线处理组",
                "source": "itsm.sample",
            },
        },
    },
    bindings={
        "assignedTo": {
            "sourceType": "Incident",
            "targetType": "Employee",
            "sourceProperty": "assigneeCode",
            "targetPrimaryKey": "employeeCode",
            "readiness": "bound",
        },
        "worksIn": {
            "sourceType": "Employee",
            "targetType": "Organization",
            "sourceProperty": "orgCode",
            "targetPrimaryKey": "orgCode",
            "readiness": "bound",
        },
        "applicant": {
            "sourceType": "LeaveRequest",
            "targetType": "Employee",
            "sourceProperty": "applicantCode",
            "targetPrimaryKey": "employeeCode",
            "readiness": "bound",
        },
        "affectsCi": {
            "sourceType": "Incident",
            "targetType": "ConfigurationItem",
            "sourceProperty": "ciId",
            "targetPrimaryKey": "ciId",
            "readiness": "bound",
        },
    },
    projections={
        "incident-close-summary": {
            "specKey": "incident-close-summary",
            "environment": "sample",
            "compatible": True,
            "maxAgeSeconds": 600,
            "collectedAt": datetime.now(UTC).isoformat(),
        },
    },
)


def sample_incident_rows(
    *, limit: int, reporter_code: str | None = None, assignee_code: str | None = None,
    after: str | None = None, prefix: str = "",
) -> list[dict[str, Any]]:
    """Synthetic list adapter: constrain the candidate set before applying the row limit."""
    rows = (
        record for key, record in sorted(SAMPLE_CATALOG.records["Incident"].items())
        if key.startswith(prefix) and (after is None or key > after)
        and (reporter_code is None or record.get("reporterCode") == reporter_code)
        and (assignee_code is None or record.get("assigneeCode") == assignee_code)
    )
    return [dict(record) for record in islice(rows, limit)]
