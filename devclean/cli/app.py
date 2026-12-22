"""统一仪表盘应用。

用 prompt_toolkit 跑完整流程，界面始终原地重绘，不会上下跳动：

    扫描中 -> 勾选 -> 确认 -> 清理 -> 完成

后台线程只负责干活（扫描、清理），通过 state 汇报进度；
主线程负责渲染与键盘响应。

为什么不用 rich.Live：
rich.Live 的重绘是「打印 + 回退光标」，内容高度一旦超过终端高度
就会不断滚屏；而且 Live 不是线程安全的，后台线程调用 update()
会与主线程竞争，产生错乱。这里统一用 prompt_toolkit 的光标定位渲染，
天然原地重绘，且 invalidate() 可安全地从其他线程调用。
"""

from __future__ import annotations

import threading
from typing import Callable

from devclean.cli.dashboard import (
    DashboardState,
    compute_rows,
    render_dashboard,
    visible_item_indices,
)
from devclean.cli.mascot import Mascot, MascotAnimator
from devclean.cli.theme import human_size
from devclean.core.models import Risk, ScanItem

BACKSLASH = chr(92)

try:
    from prompt_toolkit.application import Application
    from prompt_toolkit.formatted_text import ANSI
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.layout import Layout, Window
    from prompt_toolkit.layout.controls import FormattedTextControl

    PROMPT_TOOLKIT_AVAILABLE = True
except ImportError:  # pragma: no cover
    PROMPT_TOOLKIT_AVAILABLE = False


def drive_of(path: str) -> str:
    """取路径所在的盘符，如 D:\\a\\b -> D:\\"""
    if len(path) >= 2 and path[1] == ":":
        return path[:2] + BACKSLASH
    if path.startswith("/"):
        return "/"
    return ""


def short_path(path: str, limit: int = 68) -> str:
    """路径过长时保留末级目录。"""
    if len(path) <= limit:
        return path
    if limit <= 4:
        return path[-limit:]
    return "…" + path[-(limit - 1):]


class DashboardApp:
    """仪表盘应用：扫描 / 勾选 / 确认 / 清理。"""

    def __init__(
        self,
        state: DashboardState,
        *,
        scan: Callable[[Callable[[str, str], None]], list[ScanItem]] | None = None,
        clean: Callable[[list[ScanItem]], tuple[int, int, int, list[str]]] | None = None,
    ) -> None:
        self.state = state
        self._scan = scan
        self._clean = clean
        self.animator = MascotAnimator()
        self.items: list[ScanItem] = []
        self.selected: list[ScanItem] = []
        self.result: dict[str, object] = {"action": "quit"}
        # 可重入锁：_move 里会调用 _scroll_by，后者也要加锁
        self._lock = threading.RLock()
        self._worker: threading.Thread | None = None
        self._app = None
        self._mode = "scan" if scan else "select"
        self._cached_key: tuple[int, str] | None = None
        self._cached_text = ""
        # 滚动用的行信息（每次渲染刷新）
        self._rows_len = 0
        self._available = 1
        self._row_of_item: dict[int, int] = {}

    # --- 状态 -------------------------------------------------------------

    def _set(self, **kwargs) -> None:
        with self._lock:
            for key, value in kwargs.items():
                setattr(self.state, key, value)
            self.state.touch()

    def _set_mode(self, mode: str) -> None:
        """切换界面模式。

        模式变了但 version 没变的话，渲染缓存会把旧画面一直留着，
        右侧面板会卡在上一阶段（例如扫描结束后还停在扫描画面）。
        所以这里同时 bump 一次 version。
        """
        with self._lock:
            if self._mode == mode:
                return
            self._mode = mode
            self.state.touch()

    # --- 各阶段内容 -------------------------------------------------------

    def _scan_lines(self, limit: int = 60) -> list:
        """扫描阶段的右侧内容：当前盘 + 当前文件（单行更新）。"""
        from rich.text import Text

        lines = []
        current = Text()
        current.append("正在扫描  ", style="group.title")
        current.append(self.state.drive or "-", style="stat")
        if self.state.phase:
            current.append("  " + self.state.phase, style="muted")
        lines.append(current)

        # 路径单独占一行，避免和标签挤在一起被面板折行截断
        target = Text()
        target.append("  当前  ", style="muted")
        target.append(
            short_path(self.state.scanning or "准备中…", limit), style="text"
        )
        lines.append(target)

        hint = Text()
        hint.append("  扫描期间不会删除任何东西。", style="dim")
        lines.append(hint)
        return lines

    def _clean_lines(self) -> list:
        """清理阶段的右侧内容。"""
        from rich.text import Text

        lines = []
        head = Text()
        head.append("正在清理  ", style="group.title")
        head.append(self.state.current or "", style="stat")
        lines.append(head)

        for entry in self.state.done[-10:]:
            row = Text()
            row.append("  ✓ " if "失败" not in entry else "  ✗ ", style="success")
            row.append(entry, style="muted")
            lines.append(row)
        return lines

    def _confirm_lines(self) -> list:
        """确认阶段的右侧内容。"""
        from rich.text import Text

        lines = []
        head = Text()
        head.append("即将清理", style="group.title")
        lines.append(head)
        lines.append(Text(""))

        total = sum(i.size_bytes or 0 for i in self.selected)
        for key, value in (
            ("项目数", str(len(self.selected))),
            ("总大小", human_size(total)),
            ("删除方式", "受管回收站（可用 devclean undo 撤销）"),
        ):
            row = Text()
            row.append(key + "：", style="muted")
            row.append(value, style="stat")
            lines.append(row)

        danger = any(i.risk == Risk.DANGER for i in self.selected)
        if danger:
            lines.append(Text(""))
            lines.append(Text("⚠ 含高风险项，删除后不可自动恢复", style="error"))

        lines.append(Text(""))
        lines.append(Text("› 确认执行？ [y/N]", style="prompt"))
        return lines

    def _done_lines(self) -> list:
        from rich.text import Text

        lines = [Text("清理完成", style="group.title"), Text("")]
        cleaned, freed, failed = self.result.get("summary", (0, 0, 0))
        for key, value in (
            ("已清理项数", str(cleaned)),
            ("释放空间", human_size(freed)),
            ("失败项数", str(failed)),
        ):
            row = Text()
            row.append(key + "：", style="muted")
            row.append(value, style="stat")
            lines.append(row)
        lines.append(Text(""))
        lines.append(Text("撤销本次清理：devclean undo", style="prompt"))
        return lines

    # --- 渲染 -------------------------------------------------------------

    def _render(self) -> str:
        width = 100
        height = 30
        try:
            size = self._app.output.get_size()
            width = size.columns
            # 留两行余量，避免内容溢出导致终端滚动
            height = max(10, size.rows - 2)
        except Exception:
            pass

        art = self.animator.next()

        with self._lock:
            version = self.state.version
            mode = self._mode
            path_limit = max(24, int(width * 0.7) - 8)
            rows, row_of, available = compute_rows(
                self.state, height, path_limit
            )
            self._rows_len = len(rows)
            self._available = available
            self._row_of_item = row_of

        if mode == "scan":
            # 右侧面板约占 70% 宽度，减去边框/内边距/标签宽度，
            # 保证路径不会折行被截断
            limit = max(24, int(width * 0.7) - 18)
            self.state.right_lines = self._scan_lines(limit)
        elif mode == "select":
            # 交回分组树（right_lines 为 None 时才用条目树渲染）
            self.state.right_lines = None
        elif mode == "clean":
            self.state.right_lines = self._clean_lines()
        elif mode == "confirm":
            self.state.right_lines = self._confirm_lines()
        elif mode == "done":
            self.state.right_lines = self._done_lines()

        # 缓存键必须同时包含 version 和 mode：
        # 模式切换（扫描 -> 勾选 -> 确认 -> 清理）不一定伴随 version 变化，
        # 只看 version 会把上一阶段的画面一直留在屏幕上。
        key = (version, mode, art.art)
        with self._lock:
            if key == self._cached_key and self._cached_text:
                return self._cached_text
            text = render_dashboard(
                self.state, art, width=width, height=height
            )
            self._cached_key = key
            self._cached_text = text
            return text

    # --- 后台任务 ---------------------------------------------------------

    def _start_scan(self) -> None:
        def worker() -> None:
            def progress(phase: str, current: str) -> None:
                self._set(
                    drive=drive_of(current) or self.state.drive,
                    scanning=current or self.state.scanning,
                    phase=phase,
                    current="扫描 " + phase,
                )

            try:
                items = self._scan(progress) if self._scan else []
            except Exception as exc:  # pragma: no cover
                self._set(current="扫描出错：" + str(exc))
                items = []
            with self._lock:
                self.items = items
            self._set(
                items=items,
                checked=[i.default_selected for i in items],
                phase="勾选要清理的项目",
                current="扫描完成",
            )
            self._update_footer()
            self._set_mode("select")
            self.animator.set_working(False)

        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()

    def _start_clean(self) -> None:
        def worker() -> None:
            cleaned, freed, failed, failures = self._clean(self.selected)
            self.result["summary"] = (cleaned, freed, failed)
            self.result["failures"] = failures
            self._set_mode("done")

        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()

    # --- 交互 -------------------------------------------------------------

    def _visible_indices(self) -> list[int]:
        """当前界面上显示出来的条目下标。

        折叠的分组只显示前 N 条，光标只能在这些条目之间移动，
        否则光标会跑到屏幕外（滚到底之后光标就看不见了）。
        """
        return visible_item_indices(self.state)

    def _scroll_by(self, lines: int) -> None:
        """滚动视图，并保证光标仍在视野内。"""
        with self._lock:
            max_scroll = max(0, self._rows_len - self._available)
            new_scroll = max(0, min(max_scroll, self.state.scroll + lines))
            if new_scroll == self.state.scroll:
                return
            self.state.scroll = new_scroll

            visible = self._visible_indices()
            if visible:
                in_view = [
                    index
                    for index in visible
                    if index in self._row_of_item
                    and new_scroll
                    <= self._row_of_item[index]
                    < new_scroll + self._available
                ]
                if in_view:
                    self.state.cursor = in_view[0] if lines > 0 else in_view[-1]
                else:
                    self.state.cursor = (
                        visible[-1] if lines > 0 else visible[0]
                    )
            self.state.touch()

    def _move(self, delta: int) -> None:
        with self._lock:
            visible = self._visible_indices()
            if not visible:
                return
            try:
                pos = visible.index(self.state.cursor)
            except ValueError:
                pos = 0 if delta > 0 else len(visible) - 1
            pos = max(0, min(len(visible) - 1, pos + delta))
            self.state.cursor = visible[pos]
            self.state.touch()
            self._update_footer()
            # 已经到头/到尾还继续按，就改为滚动视图
            if delta > 0 and pos == len(visible) - 1:
                self._scroll_by(1)
            elif delta < 0 and pos == 0:
                self._scroll_by(-1)

    def _move_to(self, position: str) -> None:
        with self._lock:
            visible = self._visible_indices()
            if not visible:
                return
            self.state.cursor = visible[0] if position == "home" else visible[-1]
            self.state.touch()
            self._update_footer()

    def _toggle_group(self) -> None:
        """展开 / 收起光标所在的分组。"""
        with self._lock:
            items = self.state.items
            index = self.state.cursor
            if not (0 <= index < len(items)):
                return
            category = items[index].category.value
            if category in self.state.expanded:
                self.state.expanded.discard(category)
            else:
                self.state.expanded.add(category)
            self.state.touch()
            self._ensure_cursor_visible()

    def _toggle_filter(self) -> None:
        """在「全部」与「只看已勾选」之间切换。"""
        with self._lock:
            self.state.filter_checked = not self.state.filter_checked
            self.state.touch()
            self._ensure_cursor_visible()

    def _ensure_cursor_visible(self) -> None:
        """光标必须落在当前可见的条目上。"""
        visible = self._visible_indices()
        if not visible:
            return
        if self.state.cursor not in visible:
            self.state.cursor = visible[0]
            self.state.touch()

    def _update_footer(self) -> None:
        count = sum(1 for flag in self.state.checked if flag)
        total = sum(
            (item.size_bytes or 0)
            for item, flag in zip(self.state.items, self.state.checked)
            if flag
        )
        self.state.footer = (
            "空格勾选 · a 全选 · i 反选 · e 展开 · f 只看已选 · "
            "↑↓ 移动 · 回车确认　已选 %d 项 · %s"
            % (count, human_size(total))
        )

    def _toggle(self) -> None:
        with self._lock:
            if not self.items:
                return
            index = self.state.cursor
            self.state.checked[index] = not self.state.checked[index]
            self.state.touch()
            self._update_footer()

    def _select_all(self) -> None:
        with self._lock:
            for i in range(len(self.state.checked)):
                self.state.checked[i] = True
            self.state.touch()
            self._update_footer()

    def _invert(self) -> None:
        with self._lock:
            for i in range(len(self.state.checked)):
                self.state.checked[i] = not self.state.checked[i]
            self.state.touch()
            self._update_footer()

    def _accept(self) -> None:
        with self._lock:
            chosen = [
                item
                for item, flag in zip(self.items, self.state.checked)
                if flag
            ]
            self.selected = chosen
            self._update_footer()
        if not chosen:
            self.result["action"] = "quit"
            self._app.exit()
            return
        self._set_mode("confirm")
        self._set(phase="确认")

    def _confirm_yes(self) -> None:
        self._set_mode("clean")
        self.animator.set_working(True)
        self._set(phase="清理中", current="准备中…", done=[])
        self._start_clean()

    def _cancel(self) -> None:
        self.result["action"] = "cancel"
        self._app.exit()

    # --- 运行 -------------------------------------------------------------

    def run(self) -> dict[str, object]:
        if not PROMPT_TOOLKIT_AVAILABLE:
            self.result["action"] = "quit"
            return self.result

        bindings = KeyBindings()

        @bindings.add("up")
        @bindings.add("k")
        def _up(event) -> None:
            if self._mode == "select":
                self._move(-1)

        @bindings.add("down")
        @bindings.add("j")
        def _down(event) -> None:
            if self._mode == "select":
                self._move(1)

        @bindings.add("pageup")
        def _pageup(event) -> None:
            if self._mode == "select":
                self._move(-10)

        @bindings.add("pagedown")
        def _pagedown(event) -> None:
            if self._mode == "select":
                self._move(10)

        @bindings.add("home")
        def _home(event) -> None:
            if self._mode == "select":
                self._move_to("home")

        @bindings.add("end")
        def _end(event) -> None:
            if self._mode == "select":
                self._move_to("end")

        @bindings.add("e")
        def _expand(event) -> None:
            if self._mode == "select":
                self._toggle_group()

        @bindings.add("f")
        def _filter(event) -> None:
            if self._mode == "select":
                self._toggle_filter()

        @bindings.add("<scroll-up>")
        def _wheel_up(event) -> None:
            if self._mode == "select":
                self._move(-3)

        @bindings.add("<scroll-down>")
        def _wheel_down(event) -> None:
            if self._mode == "select":
                self._move(3)

        @bindings.add("space")
        def _space(event) -> None:
            if self._mode == "select":
                self._toggle()

        @bindings.add("a")
        def _all(event) -> None:
            if self._mode == "select":
                self._select_all()

        @bindings.add("i")
        def _invert(event) -> None:
            if self._mode == "select":
                self._invert()

        @bindings.add("enter")
        def _enter(event) -> None:
            if self._mode == "select":
                self._accept()
            elif self._mode == "confirm":
                self._confirm_yes()

        @bindings.add("y")
        @bindings.add("Y")
        def _yes(event) -> None:
            if self._mode == "confirm":
                self._confirm_yes()

        @bindings.add("n")
        @bindings.add("N")
        def _no(event) -> None:
            if self._mode == "confirm":
                self._cancel()

        @bindings.add("c-c")
        @bindings.add("escape")
        def _cancel(event) -> None:
            self._cancel()

        control = FormattedTextControl(lambda: ANSI(self._render()))
        self._app = Application(
            layout=Layout(Window(content=control, wrap_lines=False)),
            key_bindings=bindings,
            full_screen=False,
            # 支持鼠标滚轮；Windows Terminal 里按住 Shift 仍可框选文本
            mouse_support=True,
        )

        self._update_footer()
        if self._mode == "scan":
            self._start_scan()

        try:
            # pre_run 在事件循环内部执行，此时才能创建后台任务
            self._app.run(pre_run=self._start_ticker)
        except (EOFError, KeyboardInterrupt):
            self.result["action"] = "cancel"
        finally:
            self._stop_ticker()

        return self.result

    def _start_ticker(self) -> None:
        """动画驱动循环。

        用 prompt_toolkit 的 create_background_task 在事件循环里定时 invalidate，
        而不是从工作线程调 invalidate()——后者不能可靠触发重绘。
        """
        if self._app is None:
            return

        async def tick() -> None:
            import asyncio

            while True:
                await asyncio.sleep(0.12)
                try:
                    self._app.invalidate()
                except Exception:
                    return

        try:
            self._tick_task = self._app.create_background_task(tick())
        except Exception:
            self._tick_task = None
            tick().close()

    def _stop_ticker(self) -> None:
        task = getattr(self, "_tick_task", None)
        if task is not None:
            try:
                task.cancel()
            except Exception:
                pass
            self._tick_task = None
