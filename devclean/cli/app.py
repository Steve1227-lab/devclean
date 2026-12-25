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
    available_rows,
    build_plan,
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
        clean: Callable[..., tuple[int, int, int, list[str]]] | None = None,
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
        self._total_rows = 0
        self._available = 1
        self._row_of_item: dict[int, int] = {}
        # 上一次渲染用的尺寸，改了分组结构时要按同样的尺寸重算
        self._height = 30
        self._path_limit = 62
        # 行结构（plan）缓存：只算结构，不构造文本
        self._plan: list[tuple] = []
        self._plan_key: tuple[int, int] | None = None
        # 清理阶段的中止开关
        self._abort = threading.Event()

    # --- 状态 -------------------------------------------------------------

    def _set(self, **kwargs) -> None:
        with self._lock:
            for key, value in kwargs.items():
                setattr(self.state, key, value)
            if "items" in kwargs or "checked" in kwargs:
                self.state.bump_plan()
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

        if self.state.progress:
            done, total = self.state.progress
            percent = int(done * 100 / total) if total else 0
            bar_width = 24
            filled = int(bar_width * percent / 100)
            bar = Text()
            bar.append("  [", style="muted")
            bar.append("█" * filled, style="primary")
            bar.append("░" * (bar_width - filled), style="muted")
            bar.append("] ", style="muted")
            bar.append("%d/%d (%d%%)" % (done, total, percent), style="stat")
            lines.append(bar)

        for entry in self.state.done[-10:]:
            # entry 自带 ✓ / ✗ 前缀，这里不要再加一次
            failed = entry.startswith("✗")
            body = entry[2:] if entry[:1] in ("✓", "✗") else entry
            row = Text()
            row.append("  ✗ " if failed else "  ✓ ", style="error" if failed else "success")
            row.append(body, style="muted")
            lines.append(row)
        lines.append(Text("  ESC 可中止剩余清理", style="dim"))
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
            self._height = height
            self._path_limit = path_limit
            plan, row_of = self._get_plan(path_limit)
            self._total_rows = len(plan)
            self._available = available_rows(height)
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
        # 尺寸也要进缓存键：终端窗口一变，内容的行数就变了，
        # 拿旧尺寸渲染的文本塞进新窗口会把终端撑到滚动，
        # 屏幕上就会出现一片彩色的残留。
        key = (version, mode, art.art, width, height)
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

    def _clean_progress(
        self, done: int, total: int, label: str, freed: int
    ) -> None:
        """清理进度回报：让用户看见「正在动」。

        之前清理阶段完全不回报进度，界面上的「准备中…」会一直挂着，
        几千项要删好几分钟，看起来就像卡死了。
        """
        with self._lock:
            self.state.progress = (done, total)
            self.state.current = "清理 %d/%d · %s" % (done, total, label)
            if label.startswith("✓") or label.startswith("✗"):
                self.state.done.append(label)
            if len(self.state.done) > 200:
                del self.state.done[:-200]
            self.state.touch()

    def _start_clean(self) -> None:
        def worker() -> None:
            try:
                cleaned, freed, failed, failures = self._clean(
                    self.selected, self._clean_progress, self._abort
                )
            except Exception as exc:  # pragma: no cover
                cleaned, freed, failed = 0, 0, 1
                failures = ["清理出错：" + str(exc)]
                self._set(current="清理出错：" + str(exc))
            self.result["summary"] = (cleaned, freed, failed)
            self.result["failures"] = failures
            self._set_mode("done")
            self.animator.set_working(False)

        self._abort.clear()
        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()

    # --- 交互 -------------------------------------------------------------

    def _visible_indices(self) -> list[int]:
        """当前界面上显示出来的条目下标。

        折叠的分组只显示前 N 条，光标只能在这些条目之间移动，
        否则光标会跑到屏幕外（滚到底之后光标就看不见了）。
        """
        return visible_item_indices(self.state)

    def _get_plan(self, path_limit: int) -> tuple[list[tuple], dict[int, int]]:
        """取行结构缓存。

        结构只跟条目、勾选、展开、过滤有关，跟光标和滚动无关，
        所以用 plan_version 做键，光标移动不会导致重建。
        """
        key = (self.state.plan_version, path_limit)
        if self._plan_key == key:
            return self._plan, self._row_of_item
        plan, row_of = build_plan(self.state)
        self._plan_key = key
        self._plan = plan
        self._row_of_item = row_of
        return plan, row_of

    def _max_scroll(self) -> int:
        return max(0, self._total_rows - self._available)

    def _refresh_plan(self) -> None:
        """分组结构变了以后立刻重算行结构。

        不重算的话，光标可能落到一个还不在行结构里的条目上，
        视图就没法把它滚进可视区（表现为光标不见了）。
        """
        plan, row_of = self._get_plan(self._path_limit)
        self._plan = plan
        self._row_of_item = row_of
        self._total_rows = len(plan)
        self._available = available_rows(self._height)

    def _keep_cursor_visible(self) -> None:
        """让光标所在行留在视野内。"""
        row = self._row_of_item.get(self.state.cursor)
        if row is None:
            return
        start = self.state.scroll
        if row < start:
            start = row
        elif row >= start + self._available:
            start = row - self._available + 1
        self.state.scroll = max(0, min(start, self._max_scroll()))

    def _pull_cursor_into_view(self, direction: int) -> None:
        """光标被滚出视野时，挪到滚动方向的前沿条目上。

        方向为正（往下滚）就落在视口底部那条，为负落在顶部那条。
        这样滚轮往下滚时，光标跟着往下走，视图不会被弹回去。
        """
        start = self.state.scroll
        end = start + self._available
        row = self._row_of_item.get(self.state.cursor)
        if row is not None and start <= row < end:
            return
        candidates = [
            entry[1]
            for index, entry in enumerate(self._plan)
            if start <= index < end and entry[0] == "item"
        ]
        if not candidates:
            return
        self.state.cursor = candidates[-1] if direction > 0 else candidates[0]

    def _scroll_view(self, lines: int) -> None:
        """滚动视图（滚轮 / 翻页 / 方向键到底）。光标会被拉进视野。"""
        with self._lock:
            new_scroll = max(
                0, min(self._max_scroll(), self.state.scroll + lines)
            )
            moved = new_scroll != self.state.scroll
            self.state.scroll = new_scroll
            if moved:
                self._pull_cursor_into_view(lines)
            self.state.touch()
            self._update_footer()

    def _expand_current_group(self) -> bool:
        """光标所在分组还藏着条目时，把它展开，让「继续往下走」有东西可走。

        折叠的分组只显示前 N 条，光标走到第 N 条就无处可去了。
        这时候继续按方向键应该展开，而不是干巴巴地滚视图。
        """
        items = self.state.items
        index = self.state.cursor
        if not (0 <= index < len(items)):
            return False
        category = items[index].category.value
        if category in self.state.expanded:
            return False
        same = [i for i in items if i.category.value == category]
        if len(same) <= self.state.group_limit:
            return False
        self.state.expanded.add(category)
        self.state.bump_plan()
        self._refresh_plan()
        self.state.touch()
        self._update_footer()
        return True

    def _move(self, delta: int) -> None:
        """上下键：按条目移动光标。"""
        with self._lock:
            visible = self._visible_indices()
            if not visible:
                return
            try:
                pos = visible.index(self.state.cursor)
            except ValueError:
                pos = 0 if delta > 0 else len(visible) - 1
            new_pos = pos + delta
            if new_pos < 0 or new_pos >= len(visible):
                if delta > 0 and self._expand_current_group():
                    return
                # 到底了：光标停在最后一个条目上，视图跟着走一点，
                # 但不要再乱滚（滚到底也没内容了）
                if delta < 0:
                    self._scroll_view(delta)
                return
            self.state.cursor = visible[new_pos]
            self._keep_cursor_visible()
            self.state.touch()
            self._update_footer()

    def _move_to(self, position: str) -> None:
        with self._lock:
            visible = self._visible_indices()
            if not visible:
                return
            self.state.cursor = visible[0] if position == "home" else visible[-1]
            self._keep_cursor_visible()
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
            self.state.bump_plan()
            self.state.touch()
            self._ensure_cursor_visible()

    def _toggle_filter(self) -> None:
        """在「全部」与「只看已勾选」之间切换。"""
        with self._lock:
            self.state.filter_checked = not self.state.filter_checked
            self.state.bump_plan()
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
            "空格勾选 · a 全选 · i 反选 · e 展开 · f 已选 · "
            "↑↓ 移动 · 回车确认 │ 已选 %d 项 · %s"
            % (count, human_size(total))
        )

    def _toggle(self) -> None:
        with self._lock:
            if not self.items:
                return
            index = self.state.cursor
            self.state.checked[index] = not self.state.checked[index]
            self.state.bump_plan()
            self.state.touch()
            self._update_footer()

    def _select_all(self) -> None:
        with self._lock:
            for i in range(len(self.state.checked)):
                self.state.checked[i] = True
            self.state.bump_plan()
            self.state.touch()
            self._update_footer()

    def _invert(self) -> None:
        with self._lock:
            for i in range(len(self.state.checked)):
                self.state.checked[i] = not self.state.checked[i]
            self.state.bump_plan()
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
        # 清理途中按 ESC：中止剩余项，已经处理过的保留（可 devclean undo）。
        # 其它阶段：直接退出。
        if self._mode == "clean":
            self._abort.set()
            self._set(current="已请求中止，正在停止…")
            return
        self.result["action"] = "cancel"
        if self._app is not None:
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
                self._scroll_view(-max(1, self._available - 1))

        @bindings.add("pagedown")
        def _pagedown(event) -> None:
            if self._mode == "select":
                self._scroll_view(max(1, self._available - 1))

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
                self._scroll_view(-3)

        @bindings.add("<scroll-down>")
        def _wheel_down(event) -> None:
            if self._mode == "select":
                self._scroll_view(3)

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
            if self._mode == "clean":
                # 清理途中 ESC：中止剩余项，已经删掉的保留（可 undo）
                self._abort.set()
                self._set(current="已请求中止，正在停止…")
                return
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
