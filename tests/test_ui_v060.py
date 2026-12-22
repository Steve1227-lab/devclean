"""v0.6.0 的回归测试：聚合条目、路径截断、分组折叠与过滤。"""

from devclean.cli.app import DashboardApp
from devclean.cli.dashboard import DashboardState, mid_short_path
from devclean.core.models import Category, Risk, ScanItem
from devclean.core.scanner import system as system_mod


def _item(index=0, category=Category.DEV_DEPS, checked=True):
    return ScanItem(
        category,
        "node_modules",
        "D:/projects/proj-%03d/node_modules" % index,
        1024,
        Risk.SAFE,
        checked,
    )


def test_glob_matches_are_grouped(tmp_path, monkeypatch):
    """同一目录下的一堆小文件要聚合成一条，不能一条一条刷屏。"""
    local = tmp_path / "LocalAppData"
    local.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    explorer = local / "Microsoft" / "Windows" / "Explorer"
    explorer.mkdir(parents=True)
    for i in range(5):
        (explorer / ("thumbcache_%d.db" % i)).write_bytes(b"x" * 10)

    items = system_mod.scan_system_junk()
    thumb = [i for i in items if "缩略图" in i.label]
    assert len(thumb) == 1
    item = thumb[0]
    assert item.meta["file_count"] == 5
    assert len(item.meta["files"]) == 5
    assert item.size_bytes == 50


def test_single_glob_match_keeps_file_path(tmp_path, monkeypatch):
    local = tmp_path / "LocalAppData"
    local.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    explorer = local / "Microsoft" / "Windows" / "Explorer"
    explorer.mkdir(parents=True)
    (explorer / "thumbcache_1.db").write_bytes(b"x" * 10)

    items = system_mod.scan_system_junk()
    thumb = [i for i in items if "缩略图" in i.label]
    assert len(thumb) == 1
    assert thumb[0].path.endswith("thumbcache_1.db")
    assert "files" not in thumb[0].meta


def test_mid_short_path_keeps_head_and_tail():
    path = "C:/Users/Administrator/AppData/Local/Microsoft/Windows/Explorer/x.db"
    out = mid_short_path(path, 30)
    assert len(out) <= 30
    assert out.startswith("C:/Users")
    assert "…" in out
    assert mid_short_path("short", 30) == "short"


def test_visible_indices_respects_filter():
    state = DashboardState()
    state.items = [_item(0), _item(1, checked=False), _item(2)]
    state.checked = [True, False, True]
    app = DashboardApp(state)
    assert app._visible_indices() == [0, 1, 2]
    state.filter_checked = True
    assert app._visible_indices() == [0, 2]


def test_toggle_group_expands_and_collapses():
    state = DashboardState()
    state.items = [_item(0), _item(1)]
    state.checked = [True, True]
    app = DashboardApp(state)
    app._toggle_group()
    assert "dev_deps" in state.expanded
    app._toggle_group()
    assert "dev_deps" not in state.expanded


def test_move_follows_visible_list():
    state = DashboardState()
    state.items = [_item(0), _item(1, checked=False), _item(2)]
    state.checked = [True, False, True]
    app = DashboardApp(state)
    state.filter_checked = True
    app._move(1)
    assert state.cursor == 2
