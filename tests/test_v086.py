"""v0.8.6：光标滚到底就消失的回归测试。

真实事故：用户按方向键滚到列表底部，光标直接不见了，
再按几下屏幕开始出现彩色的残留并往下滚。

根因是行记账错了：
- plan 里「路径 + 大小」记成 1 行，实际在屏幕上占 2 行；
- footer 既塞进右栏内容又单独渲染，白占 1 行；
  于是右栏内容比面板能显示的行数多出一大截，
  底部被裁掉，光标正好在被裁掉的位置上。
"""

from devclean.cli.app import DashboardApp
from devclean.cli.dashboard import (
    DashboardState,
    available_rows,
    build_plan,
    render_plan,
)
from devclean.core.models import Category, Risk, ScanItem


def _item(category, label, path, size=0):
    return ScanItem(
        category=category,
        label=label,
        path=path,
        size_bytes=size,
        risk=Risk.SAFE,
        default_selected=False,
        detail="",
        source="test",
        meta={},
    )


def _state(count=13, expanded=True):
    items = [
        _item(Category.SYSTEM, "Windows 错误报告", r"C:\ProgramData\WER"),
        _item(Category.SYSTEM, "Windows 更新缓存", r"C:\Windows\Download"),
        _item(Category.SYSTEM, "缩略图缓存", r"C:\Users\A\Explorer", 61 * 1024**2),
        _item(Category.SYSTEM, "预取文件", r"C:\Windows\Prefetch", 42 * 1024**2),
    ]
    items += [
        _item(Category.DEV_DEPS, "node_modules", r"C:\npm\p%d" % i, 426 * 1024**2)
        for i in range(count)
    ]
    state = DashboardState()
    state.items = items
    state.checked = [False] * len(items)
    state.expanded = {Category.DEV_DEPS.value} if expanded else set()
    state.cursor = 1
    return state


def _terminal_lines(text) -> int:
    return text.plain.count(chr(10)) + 1


def test_every_plan_row_is_exactly_one_terminal_line():
    """plan 一行 = 屏幕一行。

    「路径」和「大小 / 风险」在屏幕上是两行，就必须记成两行。
    记成一行的话，滚动按 plan 行算、裁剪按终端行算，
    光标走到窗口底部就会被面板裁掉。
    """
    state = _state()
    plan, _ = build_plan(state)
    for index in range(len(plan)):
        row = render_plan(state, plan, index, index + 1)[0]
        assert _terminal_lines(row) == 1, "plan 第 %d 行占了 %d 个终端行" % (
            index,
            _terminal_lines(row),
        )


def test_right_column_never_overflows_the_panel():
    """右栏内容必须比面板能显示的行数少。

    面板内部 = 高度 - 1（底部 footer）- 2（上下边框）= 高度 - 3，
    再减去标题 1 行 = 高度 - 4 行可用。
    """
    for height in range(20, 61):
        available = available_rows(height)
        # 窗口本身 + 上下「还有 N 行」提示
        body = available + 2
        assert body <= height - 4, "高度 %d 时内容 %d 行放不下" % (height, body)


def test_footer_is_not_rendered_twice():
    """footer 只在底部渲染一次，不能再塞进右栏内容里。"""
    state = _state()
    state.footer = "空格勾选 · a 全选 · i 反选"
    plan, _ = build_plan(state)
    start = 0
    available = available_rows(30)
    window = render_plan(state, plan, start, start + available)
    text = "".join(row.plain for row in window)
    assert state.footer not in text, "footer 不该出现在右栏内容里"


def test_cursor_stays_visible_after_scrolling_to_the_bottom():
    """复现用户那串按键：14 下、8 上、19 下，光标必须还在可视区里。"""
    state = _state()
    app = DashboardApp(state)
    app._render()
    for delta in [1] * 14 + [-1] * 8 + [1] * 19:
        app._move(delta)
        app._render()
    row = app._row_of_item.get(state.cursor)
    assert row is not None, "光标落在了行结构之外的条目上"
    assert state.scroll <= row < state.scroll + app._available, (
        "光标跑到可视区外面了：scroll=%d row=%d available=%d"
        % (state.scroll, row, app._available)
    )


def test_cursor_row_fits_inside_the_panel():
    """光标那一行不能落在会被裁掉的位置上。"""
    state = _state()
    app = DashboardApp(state)
    app._render()
    height = app._height
    for delta in [1] * 14 + [-1] * 8 + [1] * 19:
        app._move(delta)
        app._render()

    plan = app._plan
    start = state.scroll
    available = app._available
    row = app._row_of_item[state.cursor]
    offset = 0
    for index in range(available):
        piece = render_plan(state, plan, start + index, start + index + 1)[0]
        if start + index == row:
            break
        offset += _terminal_lines(piece)
    # 上面还有一行标题，下面最多两行提示
    assert offset + 1 <= height - 4, "光标被面板裁掉了"


def test_moving_past_a_collapsed_group_expands_it():
    """折叠的分组走到底时，继续按方向键应该展开它。"""
    state = _state(count=40, expanded=False)
    app = DashboardApp(state)
    app._render()
    visible_before = len(app._visible_indices())

    # 一路往下按，走了 24 个可见条目之后就该到折叠分组的边界了
    for _ in range(60):
        app._move(1)
        app._render()
        if state.expanded:
            break

    assert state.expanded == {Category.DEV_DEPS.value}, "到底时应该自动展开分组"
    assert len(app._visible_indices()) > visible_before


def test_render_cache_includes_terminal_size():
    """终端尺寸变了必须重画。

    拿旧尺寸渲染的文本塞进新窗口，会把终端撑到滚动，
    屏幕上就是一片彩色残留。
    """
    from devclean.cli import app as app_module

    source = open(app_module.__file__, encoding="utf-8").read()
    assert "art.art, width, height" in source, "渲染缓存键必须带上尺寸"
