"""渲染层测试。"""

from rich.console import Console

from devclean.cli.render import group_tree, render_results
from devclean.cli.theme import DEV_CLEAN_THEME, human_size
from devclean.core.models import Category, Risk, ScanItem

ITEMS = [
    ScanItem(Category.SYSTEM, "用户临时文件", r"C:\Temp", 456 * 1024 ** 2, Risk.SAFE, True),
    ScanItem(Category.SYSTEM, "组件存储", "DISM", None, Risk.DANGER, False),
    ScanItem(Category.DEV_DEPS, "node_modules", r"D:\a\node_modules", 2 * 1024 ** 3, Risk.ACTIVE, False),
]


def _console():
    return Console(
        theme=DEV_CLEAN_THEME,
        width=120,
        force_terminal=False,
        no_color=True,
        legacy_windows=False,
    )


def test_group_tree_contains_all_items():
    lines = group_tree(ITEMS)
    text = "\n".join(line.plain for line in lines)
    assert "用户临时文件" in text
    assert "node_modules" in text
    assert "组件存储" in text


def test_group_tree_marks_checked_and_unchecked():
    text = "\n".join(line.plain for line in group_tree(ITEMS))
    assert "[✓] 用户临时文件" in text
    assert "[ ] 组件存储" in text


def test_risk_labels_present():
    text = "\n".join(line.plain for line in group_tree(ITEMS))
    assert "需注意" not in text  # ACTIVE 走「活跃项目」
    assert "活跃项目" in text
    assert "危险" in text


def test_render_results_empty():
    con = _console()
    with con.capture() as cap:
        render_results(con, [])
    assert "未发现可清理项" in cap.get()


def test_human_size_rounding():
    assert human_size(1024 * 1024 * 3 // 2) == "1.5 MB"
