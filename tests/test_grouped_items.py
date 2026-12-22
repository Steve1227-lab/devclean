"""聚合条目的安全校验要落到具体文件上。"""

from devclean.cli.commands.flow import _check_item
from devclean.core.models import Category, Risk, ScanItem
from devclean.core.safety import SafetyValidator


def test_grouped_item_validates_each_file(tmp_path):
    explorer = tmp_path / "Explorer"
    explorer.mkdir()
    good = explorer / "thumbcache_128.db"
    good.write_bytes(b"x" * 10)
    bad = explorer / "important.db"
    bad.write_bytes(b"y" * 10)

    item = ScanItem(
        Category.SYSTEM,
        "缩略图缓存（2 个文件）",
        str(explorer),
        20,
        Risk.SAFE,
        True,
        meta={"files": [str(good), str(bad)]},
    )
    decision = _check_item(SafetyValidator(), item)
    assert not decision.allowed
    assert decision.code == "NOT_ALLOWLISTED"


def test_grouped_item_allowed_when_all_files_allowed(tmp_path):
    explorer = tmp_path / "Explorer"
    explorer.mkdir()
    good = explorer / "thumbcache_128.db"
    good.write_bytes(b"x" * 10)

    item = ScanItem(
        Category.SYSTEM,
        "缩略图缓存（1 个文件）",
        str(explorer),
        10,
        Risk.SAFE,
        True,
        meta={"files": [str(good)]},
    )
    assert _check_item(SafetyValidator(), item).allowed
