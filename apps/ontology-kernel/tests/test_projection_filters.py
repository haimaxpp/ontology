"""P1-09 default filters for closed incidents, knowledge and exact tickets."""

from app.projections.embedder import FixtureEmbedder, cosine
from app.projections.filters import (
    eligible_closed_incident, eligible_knowledge, incident_text, is_exact_ticket, redact,
)


def test_exact_ticket_never_counts_as_open_text() -> None:
    assert is_exact_ticket("INC-10086")
    assert is_exact_ticket("GZ00000086")
    assert not is_exact_ticket("  GZ-9A  ")
    assert not is_exact_ticket("VPN 断开")
    assert not is_exact_ticket("INC-10086 extra")
    assert not is_exact_ticket("000086")


def test_closed_incident_filter_excludes_open_cancel_and_empty_notes() -> None:
    assert eligible_closed_incident({"rawStatus": 5, "closeNotes": "重启后恢复"})
    assert eligible_closed_incident({"rawStatus": 4, "closeNotes": "已处理"})
    assert not eligible_closed_incident({"rawStatus": 5, "closeNotes": "  "})
    assert not eligible_closed_incident({"rawStatus": 6, "closeNotes": "取消"})
    assert not eligible_closed_incident({"rawStatus": 2, "closeNotes": "进行中"})
    assert not eligible_knowledge({"summary": "旧方案", "withdrawn": True})
    assert eligible_knowledge({"summary": "重启客户端", "withdrawn": False})


def test_redact_removes_contact_and_fixture_vectors_prefer_related_text() -> None:
    assert "13800001111" not in redact("联系 13800001111 确认")
    assert "13800001111" not in incident_text({
        "title": "VPN 证书过期",
        "description": "联系电话 13800001111",
        "closeNotes": "更新证书",
    })
    embedder = FixtureEmbedder()
    vpn, vpn_hit, mail = embedder.embed([
        "VPN 连上后立刻断开",
        "VPN 断开后重启客户端",
        "邮箱无法登录需要清理缓存",
    ])
    assert cosine(vpn, vpn_hit) > cosine(vpn, mail)
