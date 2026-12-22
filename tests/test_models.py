"""数据模型测试。"""

from devclean.core.models import Category, Risk, ScanItem


def test_scan_item_key_is_stable():
    a = ScanItem(category=Category.SYSTEM, label="x", path="C:\\\\Temp")
    b = ScanItem(category=Category.SYSTEM, label="y", path="C:\\\\Temp")
    assert a.key == b.key


def test_scan_item_defaults():
    item = ScanItem(category=Category.DEV_DEPS, label="node_modules", path="D:\\\\a")
    assert item.size_bytes is None
    assert item.risk is Risk.SAFE
    assert item.default_selected is False
    assert item.meta == {}
