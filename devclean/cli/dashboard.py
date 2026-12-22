"""仪表盘布局：左侧吉祥物 + 作业概要，右侧主内容。

整块内容渲染成 ANSI 文本，既能喂给 rich.Live，
也能喂给 prompt_toolkit 的 FormattedTextControl（交互选择器）。
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.text import Text

from devclean.cli.mascot import Mascot
from devclean.cli.theme import (
    DANGER,
    DEV_CLEAN_THEME,
    GROUP,
    MUTED,
    PRIMARY,
    SAFE,
    WARN,
    human_size,
    risk_dot,
    size_style,
)

from devclean.core.models import Category, Risk, ScanItem
from devclean.core.safety import reject_label

CATEGORY_TITLES = {
    Category.SYSTEM: "系统常规垃圾",
    Category.DEV_DEPS: "开发者依赖",
    Category.BROKEN_REFS: "无效引用与失效路径",
}

CATEGORY_ORDER = [Category.SYSTEM, Category.DEV_DEPS, Category.BROKEN_REFS]

LEFT_RATIO = 3
RIGHT_RATIO = 7
MASCOT_HEIGHT = 14


@dataclass
class DashboardState:
    """仪表盘状态。"""

    title: str = "DevClean"
    phase: str = ""
    current: str = ""
    done: list[str] = field(default_factory=list)
    counters: dict[str, str] = field(default_factory=dict)
    progress: tuple[int, int] | None = None
    items: list[ScanItem] = field(default_factory=list)
    checked: list[bool] = field(default_factory=list)
    cursor: int = 0
    footer: str = ""
    scroll: int = 0
    # 展开的分组（分类值）；未展开的分组只显示前 group_limit 条
    expanded: set[str] = field(default_factory=set)
    group_limit: int = 20
    # 只看已勾选的条目
    filter_checked: bool = False
    # 当前扫描的盘 / 文件（单行动态更新）
    drive: str = ""
    scanning: str = ""
    # 右侧内容覆盖：非空时用它代替分组树
    right_lines: list[Text] | None = None
    right_title: str = ""
    # 状态版本号：内容变化时 +1，渲染器据此决定是否重算
    version: int = 0

    def touch(self) -> None:
        """标记状态已变化。"""
        self.version += 1

    @property
    def selected_count(self) -> int:
        return sum(1 for flag in self.checked if flag)

    @property
    def selected_bytes(self) -> int:
        return sum(
            (item.size_bytes or 0)
            for item, flag in zip(self.items, self.checked)
            if flag
        )


def _mascot_panel(state: DashboardState, art: Mascot) -> Panel:
    """左侧上部：动态吉祥物。"""
    lines = art.lines("  ")
    body = Text()
    for index, line in enumerate(lines):
        if index:
            body.append("\n")
        body.append_text(line)
    return Panel(
        body,
        title="[mascot.caption]DevClean[/]",
        border_style="border",
        padding=(0, 1),
    )


def _status_panel(state: DashboardState, height: int) -> Panel:
    """左侧下部：作业概要（当前操作 + 已完成）。"""
    body = Text()

    body.append("当前操作\n", style="group.title")
    if state.current:
        body.append(state.current + "\n", style="item.label")
    else:
        body.append("等待中…\n", style="muted")

    if state.progress:
        done, total = state.progress
        percent = int(done * 100 / total) if total else 0
        body.append("\n")
        body.append("进度 ", style="muted")
        body.append(f"{done}/{total}", style="stat")
        body.append(f"  {percent}%", style="muted")

    if state.counters:
        body.append("\n")
        for key, value in state.counters.items():
            body.append(_pad_cn(key, 10), style="muted")
            body.append(value + "\n", style="stat")

    if state.done:
        body.append("\n已完成\n", style="group.title")
        for line in state.done[-6:]:
            body.append("  " + line + "\n", style="muted")

    return Panel(
        body,
        title="[mascot.caption]概要[/]",
        border_style="border",
        padding=(0, 1),
    )


def mid_short_path(path: str, limit: int) -> str:
    """路径过长时保留头尾，中间用 … 代替。

    整条路径塞进面板会折行，把面板撑乱，所以这里主动截断。
    """
    if limit <= 0:
        return ""
    if len(path) <= limit:
        return path
    if limit <= 6:
        return path[:limit]
    tail = (limit - 1) // 2
    head = limit - 1 - tail
    return path[:head] + "…" + path[-tail:]


def _pad_cn(text: str, width: int) -> str:
    """按显示宽度补空格（中文算 2 格）。"""
    from rich.cells import cell_len

    visible = cell_len(text)
    if visible >= width:
        return text
    return text + " " * (width - visible)


def _build_rows(
    state: DashboardState, path_limit: int = 80
) -> tuple[list[Text], dict[int, int]]:
    """构建右侧内容行。返回 (行列表, 条目索引 -> 行号)。"""
    rows: list[Text] = []
    row_of_item: dict[int, int] = {}

    by_category: dict[Category, list[tuple[int, ScanItem]]] = {}
    for index, item in enumerate(state.items):
        if state.filter_checked:
            checked = state.checked[index] if index < len(state.checked) else False
            if not checked:
                continue
        by_category.setdefault(item.category, []).append((index, item))

    for category in CATEGORY_ORDER:
        group = by_category.get(category)
        if not group:
            continue
        total = sum(item.size_bytes or 0 for _, item in group)
        header = Text()
        header.append(GROUP + " " + CATEGORY_TITLES[category], style="group.title")
        header.append("  " + str(len(group)) + " 项", style="group.meta")
        if total:
            header.append(" · " + human_size(total), style="group.meta")
        rows.append(header)

        # 分组默认只显示前 N 条，避免几千条把列表淹没
        expanded = category.value in state.expanded
        visible = group if expanded else group[: state.group_limit]

        for index, item in visible:
            row_of_item[index] = len(rows)
            checked = state.checked[index] if index < len(state.checked) else False
            marker = "›" if index == state.cursor else " "

            line = Text()
            line.append(marker + " ", style="prompt")
            line.append(
                ("[✓] " if checked else "[ ] "),
                style="item.checked" if checked else "item.unchecked",
            )
            line.append(item.label, style="item.label")

            detail = Text()
            detail.append(
                "  " + mid_short_path(item.path, path_limit), style="item.path"
            )
            detail.append("\n")
            size = human_size(item.size_bytes) if item.size_bytes is not None else "-"
            detail.append("  ", style="muted")
            detail.append(size.rjust(10), style=size_style(item.size_bytes or 0))
            detail.append("  ")
            reject_code = item.meta.get("reject_code")
            if reject_code:
                # 被安全校验拦下的条目：直接标出来，避免勾了之后整批失败
                label = item.meta.get("reject_label") or reject_label(reject_code)
                detail.append("! ", style="error")
                detail.append(label, style="error")
                reason = str(item.meta.get("reject_reason") or "")
                tail = reason.split("：", 1)[-1]
                if tail:
                    detail.append("：" + tail[:36], style="muted")
            else:
                detail.append_text(risk_dot(item.risk.value))
                if item.risk == Risk.ACTIVE:
                    detail.append(" 活跃项目", style="risk.warn")
                elif item.risk == Risk.DANGER:
                    detail.append(" 危险", style="risk.danger")
                elif item.risk == Risk.WARN:
                    detail.append(" 需注意", style="risk.warn")

            rows.append(line)
            rows.append(detail)

        if not expanded and len(group) > state.group_limit:
            more = Text()
            more.append(
                "  … 本组还有 %d 项，按 e 展开 / 收起"
                % (len(group) - state.group_limit),
                style="dim",
            )
            rows.append(more)

    return rows, row_of_item


def visible_item_indices(state: DashboardState) -> list[int]:
    """当前界面上真正显示出来的条目下标（按显示顺序）。

    折叠的分组只显示前 group_limit 条，「只看已选」会过滤掉未勾选的。
    光标必须在这个列表里移动，否则会跑到看不见的地方去
    （表现为「滚到底之后光标就消失了」）。
    """
    by_category: dict[str, list[int]] = {}
    for index, item in enumerate(state.items):
        if state.filter_checked:
            checked = (
                state.checked[index] if index < len(state.checked) else False
            )
            if not checked:
                continue
        by_category.setdefault(item.category.value, []).append(index)

    result: list[int] = []
    for category in CATEGORY_ORDER:
        indexes = by_category.get(category.value, [])
        if category.value in state.expanded:
            result.extend(indexes)
        else:
            result.extend(indexes[: state.group_limit])
    return result


def compute_rows(
    state: DashboardState, height: int, path_limit: int = 80
) -> tuple[list[Text], dict[int, int], int]:
    """构建右侧行，返回 (行列表, 条目 -> 行号, 可显示行数)。"""
    rows, row_of_item = _build_rows(state, path_limit)
    available = max(4, height - 4)
    return rows, row_of_item, available


def _item_rows(
    state: DashboardState, height: int, path_limit: int = 80
) -> list[Text]:
    """右侧主内容：分组树 + 勾选框。"""
    if not state.items:
        return [Text("（没有内容）", style="muted")]

    rows, row_of_item, available = compute_rows(state, height, path_limit)

    cursor_row = row_of_item.get(state.cursor, 0)

    start = max(0, min(state.scroll, len(rows) - available))
    start = min(start, max(0, len(rows) - available))
    # 光标行必须可见
    if cursor_row < start:
        start = cursor_row
    elif cursor_row >= start + available:
        start = cursor_row - available + 1

    window = rows[start : start + available]
    if start > 0:
        window = [Text("  ↑ 上方还有 " + str(start) + " 行", style="dim")] + window
    if start + available < len(rows):
        window = window + [
            Text("  ↓ 下方还有 " + str(len(rows) - start - available) + " 行", style="dim")
        ]
    return window


def build_layout(
    state: DashboardState,
    art: Mascot,
    *,
    width: int = 100,
    height: int = 30,
) -> Layout:
    """构建仪表盘布局（rich Layout）。"""
    layout = Layout()
    layout.split_row(
        Layout(name="left", ratio=LEFT_RATIO),
        Layout(name="right", ratio=RIGHT_RATIO),
    )
    layout["left"].split_column(
        Layout(name="mascot", size=MASCOT_HEIGHT),
        Layout(name="status", ratio=1),
    )

    layout["mascot"].update(
        _mascot_panel(state, art),
    )
    layout["status"].update(
        _status_panel(state, height),
    )

    # 右侧：标题 + 内容
    header = Text()
    header.append(state.title, style="group.title")
    if state.phase:
        header.append("  " + state.phase, style="muted")

    if state.right_lines is not None:
        body = list(state.right_lines)
    else:
        # 右侧面板约 70% 宽，减去边框与内边距，路径按这个宽度截断
        right_inner = max(24, int(width * 0.7) - 6)
        body = _item_rows(state, height, path_limit=right_inner - 2)

    if state.footer:
        footer = Text()
        footer.append(state.footer, style="hint")
        body = body + [footer]

    right_content = [header] + body
    # footer 单独占底部一行：跟在内容后面会被面板高度裁掉，用户看不到快捷键
    layout["right"].split_column(
        Layout(name="right_main", ratio=1),
        Layout(name="right_footer", size=1),
    )
    layout["right_main"].update(
        Panel(
            Text("\n").join(right_content),
            border_style="border",
            padding=(0, 1),
        )
    )
    if state.footer:
        layout["right_footer"].update(
            Text(state.footer, style="hint")
        )
    else:
        layout["right_footer"].update(Text(""))

    return layout


def render_dashboard(
    state: DashboardState,
    art: Mascot,
    *,
    width: int = 100,
    height: int = 30,
) -> str:
    """渲染整个仪表盘，返回 ANSI 文本。"""
    console = Console(
        file=io.StringIO(),
        theme=DEV_CLEAN_THEME,
        width=width,
        height=height,
        force_terminal=True,
        highlight=False,
        legacy_windows=False,
        color_system="truecolor",
    )
    console.print(build_layout(state, art, width=width, height=height))
    return console.file.getvalue()


class LiveDashboard:
    """实时刷新的仪表盘（扫描、清理等过程用）。

    吉祥物动画由后台线程驱动，主线程只更新状态。
    """

    def __init__(
        self,
        console: Console,
        state: DashboardState,
        animator,
        *,
        refresh_per_second: float = 10.0,
    ) -> None:
        self.console = console
        self.state = state
        self.animator = animator
        self.refresh_per_second = refresh_per_second
        self._live: Live | None = None
        self._thread = None
        self._stop = None
        self._last_art = None

    def _render(self) -> Text:
        art = self.animator.next()
        self._last_art = art
        return Text.from_ansi(
            render_dashboard(
                self.state,
                art,
                width=self.console.width,
                height=self.console.height,
            )
        )

    def refresh(self) -> None:
        """主动刷新一帧。"""
        if self._live is not None:
            self._live.update(self._render())

    def __enter__(self) -> "LiveDashboard":
        self._live = Live(
            self._render(),
            console=self.console,
            refresh_per_second=self.refresh_per_second,
            vertical_overflow="visible",
            transient=False,
        )
        self._live.__enter__()
        self._start_animation()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self._stop_animation()
        if self._live is not None:
            self._live.__exit__(exc_type, exc, tb)
            self._live = None

    def _start_animation(self) -> None:
        import threading

        stop = threading.Event()
        self._stop = stop

        def loop() -> None:
            while not stop.is_set():
                if self._live is not None:
                    try:
                        self._live.update(self._render())
                    except Exception:
                        return
                stop.wait(0.12)

        thread = threading.Thread(target=loop, daemon=True)
        thread.start()
        self._thread = thread

    def _stop_animation(self) -> None:
        if self._stop is not None:
            self._stop.set()
            self._stop = None
        if self._thread is not None:
            self._thread.join(timeout=0.5)
            self._thread = None
