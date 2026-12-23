"""v0.7.0 回归：清理卡死、清理进度、光标与滚动。

覆盖用户实机反馈的两个问题：
  1) 清理时界面一直停在「准备中…」，磁盘看着完全没动静；
  2) 光标和滚动还是不对，滚轮怎么滚都弹回去。
"""

import threading

import pytest

from devclean.cli.app import DashboardApp
from devclean.cli.dashboard import (
    DashboardState,
    available_rows,
    build_plan,
    render_plan,
)
from devclean.core.cleaner import Cleaner
from devclean.core.models import Category, Risk, ScanItem


def _items(n=200):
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


def _ready_app(n=200):
    state = DashboardState()
    state.items = _items(n)
    state.checked = [True] * n
    app = DashboardApp(state)
    app.items = list(state.items)
    app._render()  # 触发一次渲染，建立 plan / 行高缓存
    return app, state


# --- 滚动与光标 ---------------------------------------------------------


def test_wheel_scroll_actually_scrolls():
    """滚轮往下滚，视图必须真的动，不能被光标拽回去。"""
    app, state = _ready_app()
    before = state.scroll
    app._scroll_view(5)
    assert state.scroll > before


def test_wheel_scroll_pulls_cursor_into_view():
    """滚完之后光标必须还在屏幕上（否则就是「光标不见了」）。"""
    app, state = _ready_app()
    app._scroll_view(30)
    row = app._row_of_item[state.cursor]
    assert state.scroll <= row < state.scroll + app._available


def test_scrolling_back_returns_to_top():
    app, state = _ready_app()
    app._scroll_view(40)
    app._scroll_view(-100)
    assert state.scroll == 0


def test_move_cursor_follows_view():
    """上下键移动光标时，视图跟着走，光标不会跑出屏幕。"""
    app, state = _ready_app()
    for _ in range(30):
        app._move(1)
        row = app._row_of_item[state.cursor]
        assert state.scroll <= row < state.scroll + app._available


def test_move_past_end_scrolls_view():
    """已经到最后一条还按下，应该变成滚动，而不是卡住。"""
    app, state = _ready_app(30)
    for _ in range(200):
        app._move(1)
    assert state.scroll > 0


# --- 渲染性能 -----------------------------------------------------------


def test_plan_is_cached_and_only_window_is_rendered():
    """几千个条目时不能每帧全量构造文本。"""
    app, state = _ready_app(200)
    plan = app._plan
    assert plan is not None
    # 光标移动不重建 plan
    app._move(1)
    app._render()
    assert app._plan is plan
    # 勾选变化才重建
    app._toggle()
    app._render()
    assert app._plan is not plan


def test_render_plan_returns_only_requested_window():
    state = DashboardState()
    state.items = _items(100)
    state.checked = [True] * 100
    state.expanded.add(Category.DEV_DEPS.value)
    plan, row_of = build_plan(state)
    assert len(plan) > 100  # 每个条目两行
    rows = render_plan(state, plan, 0, 12, 60)
    assert len(rows) == 12


def test_available_rows_reserves_space_for_chrome():
    assert available_rows(30) < 30


# --- 清理阶段 -----------------------------------------------------------


def _clean_stub(events):
    def clean(selected, progress=None, abort=None):
        for index, _item in enumerate(selected):
            progress(index + 1, len(selected), "正在删除 x", 0)
            progress(index + 1, len(selected), "✓ x", 10)
        events.append("done")
        return (len(selected), 10, 0, [])

    return clean


def test_clean_reports_progress():
    """清理阶段必须有进度，否则界面一直停在「准备中…」。"""
    events = []
    state = DashboardState()
    state.items = _items(5)
    state.checked = [True] * 5
    app = DashboardApp(state, clean=_clean_stub(events))
    app.selected = list(state.items)
    app._start_clean()
    app._worker.join(timeout=10)
    assert events == ["done"]
    assert state.progress == (5, 5)
    assert any(line.startswith("✓") for line in state.done)


def test_clean_exception_is_captured():
    def clean(selected, progress=None, abort=None):
        raise RuntimeError("boom")

    state = DashboardState()
    state.items = _items(1)
    state.checked = [True]
    app = DashboardApp(state, clean=clean)
    app.selected = list(state.items)
    app._start_clean()
    app._worker.join(timeout=10)
    assert app.result["summary"][2] == 1


def test_escape_during_clean_aborts_instead_of_quitting():
    app, state = _ready_app()
    app._mode = "clean"
    app._cancel()
    assert app.result["action"] != "cancel"
    assert app._abort.is_set()


# --- 回收站与体积 -------------------------------------------------------


def test_trash_usage_is_measured_once(tmp_path, monkeypatch):
    """回收站占用不能每删一项就重新扫一遍。"""
    cleaner = Cleaner(base_dir=tmp_path)
    calls = []
    original = cleaner._measure_trash

    def counted():
        calls.append(1)
        return original()

    monkeypatch.setattr(cleaner, "_measure_trash", counted)
    cleaner.trash_usage()
    cleaner.trash_usage()
    assert len(calls) == 1


def test_move_to_trash_reuses_known_size(tmp_path, monkeypatch):
    """体积已知时不要重新遍历目标目录（node_modules 会拖死清理）。"""
    import devclean.core.cleaner as cleaner_mod

    target = tmp_path / "node_modules"
    target.mkdir()
    for i in range(50):
        (target / ("f%d.txt" % i)).write_bytes(b"x" * 10)

    calls = []
    monkeypatch.setattr(
        cleaner_mod, "_tree_size", lambda p: calls.append(p) or 999999
    )

    cleaner = Cleaner(base_dir=tmp_path / "trash-root")
    trash_path = cleaner._move_to_managed_trash(target, size_hint=500)
    assert calls == []
    assert "node_modules" in trash_path


def test_trash_is_partitioned_by_drive(tmp_path):
    """回收站按盘符分目录，同盘移动就是改名，跨盘才需要真复制。"""
    target = tmp_path / "foo"
    target.write_text("x")
    cleaner = Cleaner(base_dir=tmp_path / "trash-root")
    trash_path = cleaner._move_to_managed_trash(target, size_hint=1)
    assert "foo" in trash_path
    assert not target.exists()
