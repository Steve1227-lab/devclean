"""v0.6.1 回归：光标可见性、视图滚动、长路径处理。"""

from devclean.cli.app import DashboardApp
from devclean.cli.dashboard import DashboardState, visible_item_indices
from devclean.core.models import Category, Risk, ScanItem
from devclean.core.paths import long_path, path_exists, strip_long_prefix


def _items(n=100):
    return [
        ScanItem(
            Category.DEV_DEPS,
            "node_modules",
            "D:/projects/proj-%03d/node_modules" % i,
            1024,
            Risk.SAFE,
            True,
        )
        for i in range(n)
    ]


def test_cursor_never_leaves_visible_items():
    """折叠状态下，光标只能在显示出来的那几条里移动。"""
    state = DashboardState()
    state.items = _items()
    state.checked = [True] * len(state.items)
    app = DashboardApp(state)

    assert len(app._visible_indices()) == state.group_limit

    for _ in range(50):
        app._move(1)
        assert state.cursor in app._visible_indices()


def test_expand_group_reveals_more_items():
    state = DashboardState()
    state.items = _items()
    state.checked = [True] * len(state.items)
    app = DashboardApp(state)
    app._toggle_group()
    assert len(app._visible_indices()) == len(state.items)


def test_toggle_filter_keeps_cursor_visible():
    state = DashboardState()
    state.items = _items(10)
    state.checked = [True] * 5 + [False] * 5
    app = DashboardApp(state)
    app._move(8)
    app._toggle_filter()
    assert state.cursor in app._visible_indices()


def test_visible_item_indices_respects_order():
    state = DashboardState()
    state.items = [
        ScanItem(Category.SYSTEM, "temp", "C:/Temp", 1, Risk.SAFE, True),
        ScanItem(Category.DEV_DEPS, "nm", "D:/nm", 1, Risk.SAFE, True),
    ]
    state.checked = [True, True]
    assert visible_item_indices(state) == [0, 1]


def test_long_path_roundtrip():
    """长路径前缀加上还能去掉。"""
    text = str(long_path("/tmp/x"))
    # Windows 上分隔符是 \，统一成 / 再比较
    assert strip_long_prefix(text).replace("\\", "/").endswith("/tmp/x")


def test_path_exists_on_normal_path(tmp_path):
    target = tmp_path / "a.txt"
    target.write_text("x")
    assert path_exists(target)
    assert not path_exists(tmp_path / "missing.txt")
