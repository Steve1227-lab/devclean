"""仪表盘应用的渲染回归测试。

覆盖两个曾经真实存在的 bug：
1. 模式切换（扫描 -> 勾选）没有让渲染缓存失效，右侧面板一直卡在扫描画面；
2. 勾选模式没有清掉扫描阶段留下的 right_lines，导致右侧条目树不显示。
"""

from devclean.cli.app import DashboardApp, drive_of, short_path
from devclean.cli.dashboard import DashboardState
from devclean.core.models import Category, Risk, ScanItem


def _item(name="node_modules", path="D:/p/a/node_modules", size=1024):
    return ScanItem(
        Category.DEV_DEPS,
        name,
        path,
        size,
        Risk.SAFE,
        True,
    )


def _app(state):
    """带 scan 回调的应用，初始模式是扫描阶段。"""
    return DashboardApp(state, scan=lambda progress: [], clean=lambda s: (0, 0, 0, []))


def test_drive_of():
    assert drive_of("D:\\projects\\a") == "D:\\"
    assert drive_of("C:/Users/me") == "C:\\"
    assert drive_of("/home/me") == "/"
    assert drive_of("") == ""


def test_short_path_keeps_tail():
    long_path = "C:\\Users\\me\\AppData\\Local\\Temp\\" + "x" * 100
    out = short_path(long_path, 30)
    assert out.startswith("…")
    assert len(out) == 30
    assert short_path("C:\\short", 30) == "C:\\short"


def test_set_mode_bumps_version():
    """模式切换必须让渲染缓存失效。"""
    state = DashboardState()
    app = _app(state)
    before = state.version
    app._set_mode("select")
    assert state.version > before
    app._set_mode("select")
    assert state.version > before


def test_select_mode_restores_item_tree():
    """切到勾选模式后，右侧要恢复成分组树，而不是残留扫描画面。"""
    state = DashboardState()
    app = _app(state)
    state.items = [_item()]
    state.checked = [True]
    app._set_mode("select")
    app._render()
    assert state.right_lines is None


def test_scan_lines_show_drive_and_current():
    """扫描阶段要显示当前盘符与当前文件。"""
    state = DashboardState()
    app = _app(state)
    state.drive = "D:\\"
    state.scanning = "D:\\projects\\a\\node_modules"
    lines = app._scan_lines(60)
    text = "\n".join(line.plain for line in lines)
    assert "D:\\" in text
    assert "node_modules" in text


def test_render_changes_after_progress():
    """扫描进度变化后，重新渲染必须拿到新的路径。"""
    state = DashboardState()
    app = _app(state)
    app._set(drive="D:\\", scanning="D:\\a\\one.tmp")
    first = app._render()
    app._set(drive="D:\\", scanning="D:\\a\\two.tmp")
    second = app._render()
    assert first != second
    assert "two.tmp" in second
