"""交互式选择器（仪表盘版）。

左侧 30%：动态吉祥物 + 作业概要；右侧 70%：可勾选条目列表。

键盘：
  ↑/↓ 移动      空格 勾选/取消
  a  全选        i  反选
  回车 确认      Ctrl+C / Esc 取消
"""

from __future__ import annotations
import sys
import threading
from dataclasses import dataclass
from typing import Sequence

from devclean.cli.dashboard import DashboardState, render_dashboard
from devclean.cli.mascot import MascotAnimator
from devclean.cli.theme import human_size
from devclean.core.models import ScanItem

try:
    from prompt_toolkit.application import Application
    from prompt_toolkit.formatted_text import ANSI
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.layout import Layout, Window
    from prompt_toolkit.layout.controls import FormattedTextControl

    PROMPT_TOOLKIT_AVAILABLE = True
except ImportError:  # pragma: no cover
    PROMPT_TOOLKIT_AVAILABLE = False


@dataclass
class Selection:
    """选择结果。"""

    items: list[ScanItem]
    cancelled: bool = False

    @property
    def total_bytes(self) -> int:
        return sum(i.size_bytes or 0 for i in self.items)

    @property
    def count(self) -> int:
        return len(self.items)


def select_items(
    items: Sequence[ScanItem],
    *,
    title: str = "选择要清理的项目",
    preselect: bool | None = None,
) -> Selection:
    """交互式多选。

    preselect=None 时用条目自身的 default_selected。
    非 TTY 环境退化为默认勾选。
    """
    if not items:
        return Selection(items=[], cancelled=False)

    defaults = [
        item.default_selected if preselect is None else preselect for item in items
    ]

    if not PROMPT_TOOLKIT_AVAILABLE or not sys.stdin.isatty():
        return Selection(
            items=[item for item, flag in zip(items, defaults) if flag]
        )

    return _DashboardSelector(items, title, defaults).run()


class _DashboardSelector:
    """基于仪表盘的交互选择器。"""

    def __init__(
        self,
        items: Sequence[ScanItem],
        title: str,
        defaults: list[bool],
    ) -> None:
        self.items = list(items)
        self.title = title
        self.state = DashboardState(
            title=title,
            phase="勾选要清理的项目",
            items=self.items,
            checked=list(defaults),
            cursor=0,
            scroll=0,
        )
        self.animator = MascotAnimator()
        self.result: Selection | None = None
        self._app = None

    # --- 状态操作 ---

    def _move(self, delta: int) -> None:
        self.state.cursor = max(
            0, min(len(self.items) - 1, self.state.cursor + delta)
        )
        self._ensure_visible()

    def _ensure_visible(self) -> None:
        visible = max(3, self._visible_rows() - 2)
        if self.state.cursor < self.state.scroll:
            self.state.scroll = self.state.cursor
        elif self.state.cursor >= self.state.scroll + visible:
            self.state.scroll = self.state.cursor - visible + 1

    def _visible_rows(self) -> int:
        try:
            return self._app.output.get_size().rows
        except Exception:
            return 30

    def _toggle(self) -> None:
        index = self.state.cursor
        self.state.checked[index] = not self.state.checked[index]

    def _select_all(self) -> None:
        for i in range(len(self.state.checked)):
            self.state.checked[i] = True

    def _invert(self) -> None:
        for i in range(len(self.state.checked)):
            self.state.checked[i] = not self.state.checked[i]

    def _footer(self) -> str:
        return (
            "空格勾选 · a 全选 · i 反选 · ↑↓ 移动 · 回车确认 · Ctrl+C 取消　"
            "已选 %d 项 · %s"
            % (self.state.selected_count, human_size(self.state.selected_bytes))
        )

    def _render(self) -> str:
        self.state.footer = self._footer()
        width = 100
        try:
            width = self._app.output.get_size().columns
        except Exception:
            pass
        height = self._visible_rows()
        return render_dashboard(
            self.state,
            self.animator.next(),
            width=width,
            height=height,
        )

    # --- 运行 ---

    def run(self) -> Selection:
        bindings = KeyBindings()

        @bindings.add("up")
        @bindings.add("k")
        def _up(event) -> None:
            self._move(-1)

        @bindings.add("down")
        @bindings.add("j")
        def _down(event) -> None:
            self._move(1)

        @bindings.add("space")
        def _space(event) -> None:
            self._toggle()

        @bindings.add("a")
        def _all(event) -> None:
            self._select_all()

        @bindings.add("i")
        def _invert_key(event) -> None:
            self._invert()

        @bindings.add("enter")
        def _enter(event) -> None:
            self._accept()

        @bindings.add("c-c")
        @bindings.add("escape")
        def _cancel(event) -> None:
            self._app.exit()

        control = FormattedTextControl(lambda: ANSI(self._render()))
        self._app = Application(
            layout=Layout(Window(content=control, wrap_lines=False)),
            key_bindings=bindings,
            full_screen=False,
            mouse_support=False,
        )

        self._start_animation()
        try:
            self._app.run()
        except (EOFError, KeyboardInterrupt):
            return Selection(items=[], cancelled=True)
        finally:
            self._stop_animation()

        if self.result is None:
            return Selection(items=[], cancelled=True)
        return self.result

    def _accept(self) -> None:
        chosen = [
            item for item, flag in zip(self.items, self.state.checked) if flag
        ]
        self.result = Selection(items=chosen, cancelled=False)
        self._app.exit()

    def _start_animation(self) -> None:
        stop = threading.Event()
        self._stop = stop

        def loop() -> None:
            while not stop.is_set():
                if self._app is not None:
                    try:
                        self._app.invalidate()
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
        if getattr(self, "_thread", None) is not None:
            self._thread.join(timeout=0.5)
            self._thread = None
