"""终端渲染：面板、分组树、统计条、吉祥物。

本模块只负责把数据画出来，不做任何扫描或删除逻辑。
所有样式来自 cli/theme.py。
"""

from __future__ import annotations

from typing import Sequence

from rich.align import Align
from rich.console import Console, Group
from rich.cells import cell_len
from rich.panel import Panel
from rich.text import Text

from devclean.cli.mascot import Mascot
from devclean.cli.theme import (
    CHECKED,
    DOT,
    GROUP,
    ITEM,
    PRIMARY,
    PROMPT,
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

LABEL_WIDTH = 18
SIZE_WIDTH = 10
RISK_WIDTH = 10


def _pad(text: str, width: int) -> str:
    """按终端单元格宽度左对齐补空格（中文算 2 格）。"""
    visible = cell_len(text)
    if visible >= width:
        return text
    return text + " " * (width - visible)


def _ellipsize(text: str, width: int) -> str:
    """超长路径中间省略，保留盘符与末级目录。"""
    if cell_len(text) <= width:
        return text
    if width <= 3:
        return text[:width]
    head = text[: width // 2 - 1]
    tail = text[-(width // 2 - 1):]
    return head + "…" + tail


def banner(console: Console, version: str, *, with_mascot: bool = True) -> None:
    """启动 Banner，带像素吉祥物。"""
    title = Text()
    title.append(GROUP + " DevClean  v" + version, style="banner.title")
    subtitle = Text("全盘扫描 · 交互清理 · 可撤销", style="banner.subtitle")

    header = Group(
        Align.center(title, pad=False),
        Align.center(subtitle, pad=False),
    )

    if with_mascot:
        art = Mascot.idle()
        lines = art.lines("  ")
        body = Group(header, Text(""), *lines)
    else:
        body = header

    console.print(
        Panel(body, border_style="border", padding=(1, 2), expand=False)
    )
    console.print()


def _item_line(item: ScanItem, path_width: int) -> Text:
    """渲染单条清理项。列宽对齐，便于纵向扫读。"""
    line = Text()
    line.append(ITEM + " ")
    if item.default_selected:
        line.append("[" + CHECKED + "] ", style="item.checked")
    else:
        line.append("[ ] ", style="item.unchecked")
    line.append(_pad(item.label, LABEL_WIDTH), style="item.label")
    line.append(_pad(_ellipsize(item.path, path_width), path_width), style="item.path")
    line.append("  ")
    if item.size_bytes is not None:
        size = human_size(item.size_bytes)
    else:
        size = "-"
    line.append(size.rjust(SIZE_WIDTH), style=size_style(item.size_bytes or 0))
    line.append("  ")
    reject_code = item.meta.get("reject_code")
    if reject_code:
        # 被安全校验拦下的条目：明确标出来
        label = item.meta.get("reject_label") or reject_label(reject_code)
        line.append("! ", style="error")
        line.append(label, style="error")
        reason = str(item.meta.get("reject_reason") or "")
        tail = reason.split("：", 1)[-1]
        if tail:
            line.append("：" + tail[:30], style="muted")
        return line
    line.append_text(risk_dot(item.risk.value))
    if item.risk == Risk.ACTIVE:
        line.append(" 活跃项目", style="risk.warn")
    elif item.risk == Risk.DANGER:
        line.append(" 危险", style="risk.danger")
    elif item.risk == Risk.WARN:
        line.append(" 需注意", style="risk.warn")
    return line


def group_tree(items: Sequence[ScanItem], path_width: int = 40) -> list[Text]:
    """按分类生成分组树状文本。"""
    lines: list[Text] = []
    for category in CATEGORY_ORDER:
        group_items = [i for i in items if i.category == category]
        if not group_items:
            continue
        total = sum(i.size_bytes or 0 for i in group_items)
        header = Text()
        header.append(GROUP + " " + CATEGORY_TITLES[category], style="group.title")
        header.append("  " + str(len(group_items)) + " 项", style="group.meta")
        if total:
            header.append(" · " + human_size(total), style="group.meta")
        lines.append(header)
        for item in group_items:
            lines.append(_item_line(item, path_width))
        lines.append(Text(""))
    return lines


def render_results(console: Console, items: Sequence[ScanItem]) -> None:
    """展示扫描结果分组树。"""
    if not items:
        console.print("未发现可清理项。", style="muted")
        return
    fixed = 2 + 4 + LABEL_WIDTH + 2
    available = max(24, console.width - fixed - SIZE_WIDTH - 2 - RISK_WIDTH)
    natural = max((cell_len(i.path) for i in items), default=0)
    path_width = min(available, max(natural, 20))
    for line in group_tree(items, path_width):
        console.print(line)


def ai_panel(console: Console, summary: str, recommendations: Sequence[tuple[ScanItem, str]]) -> None:
    """AI 建议面板。"""
    if not recommendations:
        return
    body = Text()
    body.append(summary + "\n\n", style="muted")
    body.append("建议优先处理\n", style="group.title")
    for item, reason in recommendations:
        size = human_size(item.size_bytes) if item.size_bytes is not None else "-"
        body.append("  " + GROUP + " ", style="group.title")
        body.append(item.label, style="item.label")
        body.append("  " + size, style="stat")
        body.append("\n    " + reason + "\n", style="hint")
    console.print(
        Panel(body, title="[banner.title]DevClean 的建议[/]", border_style="border", padding=(1, 2))
    )
    console.print()


def confirm_panel(
    console: Console,
    count: int,
    total_bytes: int,
    *,
    has_danger: bool = False,
    trash_mode: str = "受管回收站（可撤销）",
) -> None:
    """清理前的确认面板。"""
    body = Text()
    body.append("即将清理\n\n", style="group.title")
    body.append("项目数：", style="muted")
    body.append(str(count), style="stat")
    body.append("\n总大小：", style="muted")
    body.append(human_size(total_bytes), style="stat")
    body.append("\n删除方式：", style="muted")
    body.append(trash_mode, style="text")
    if has_danger:
        body.append("\n\n⚠ 含高风险项，删除后不可自动恢复", style="error")
    body.append("\n\n")
    body.append(PROMPT + " 确认执行？ [y/N]", style="prompt")

    console.print(
        Panel(body, title="[banner.title]DevClean[/]", border_style="border", padding=(1, 2))
    )


def summary_panel(
    console: Console,
    cleaned: int,
    freed_bytes: int,
    audit_path: str,
    *,
    failed: int = 0,
) -> None:
    """清理完成后的摘要面板。"""
    body = Text()
    body.append("已清理项数：", style="muted")
    body.append(str(cleaned), style="stat")
    body.append("\n释放空间：", style="muted")
    body.append(human_size(freed_bytes), style="stat")
    if failed:
        body.append("\n失败项数：", style="muted")
        body.append(str(failed), style="error")
    body.append("\n审计日志：", style="muted")
    body.append(audit_path, style="item.path")
    body.append("\n\n")
    body.append("撤销本次清理：", style="muted")
    body.append("devclean undo", style="prompt")

    console.print(
        Panel(body, title="[banner.title]完成[/]", border_style="border", padding=(1, 2))
    )



def dry_run_panel(
    console: Console,
    allowed: Sequence[tuple[ScanItem, str]],
    rejected: Sequence[tuple[ScanItem, str]],
) -> None:
    """演练面板：列出将会删除的项，以及被安全层拦下的项。"""
    body = Text()
    if allowed:
        body.append("将会被移入回收站\n\n", style="group.title")
        for item, _reason in allowed:
            size = (
                human_size(item.size_bytes)
                if item.size_bytes is not None
                else "-"
            )
            body.append("  " + GROUP + " ", style="group.title")
            body.append(_pad(item.label, LABEL_WIDTH), style="item.label")
            body.append(size.rjust(SIZE_WIDTH), style="size.small")
            body.append(
                "  " + _ellipsize(item.path, max(30, console.width - 46)) + "\n",
                style="item.path",
            )

    if rejected:
        body.append("\n会被安全层拦下\n\n", style="group.title")
        for item, reason in rejected:
            body.append("  " + GROUP + " ", style="group.title")
            body.append(_pad(item.label, LABEL_WIDTH), style="item.label")
            body.append(reason + "\n", style="error")

    console.print(
        Panel(
            body,
            title="[banner.title]演练模式[/]",
            border_style="border",
            padding=(1, 2),
        )
    )


def stat_bar(console: Console, selected: int, total_bytes: int) -> None:
    """底部实时统计条。"""
    text = Text()
    text.append("已选 ", style="muted")
    text.append(str(selected), style="stat")
    text.append(" 项", style="muted")
    text.append(" · ", style="muted")
    text.append(human_size(total_bytes), style="stat")
    console.print(text)
