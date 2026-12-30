"""P1-07 publish gates. Missing required checks cannot pass."""

from app.release.gates import block_publish, normalize_item


def test_required_fail_or_skipped_blocks_publish() -> None:
    items = [
        normalize_item("core_b", "fail", "缺少 Customer", required=True, applicable=True),
        normalize_item("shacl", "skipped", "必检，前序失败未执行", required=True, applicable=True),
    ]
    assert block_publish(items) is True


def test_illegal_na_on_required_check_blocks_publish() -> None:
    item = normalize_item("core_b", "na", "", required=True, applicable=True)
    assert item["status"] == "fail"
    assert block_publish([item]) is True


def test_reasoned_na_and_warn_do_not_replace_required_pass() -> None:
    items = [
        normalize_item("reasoning", "na", "P1 默认不适用", required=False, applicable=False),
        normalize_item("deferred", "warn", "未承诺接入不对外暴露", required=False, applicable=True),
        normalize_item("core_b", "pass", "六类骨架存在", required=True, applicable=True),
    ]
    assert block_publish(items) is False
