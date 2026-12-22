"""explain 子命令：解释某个清理项。"""

from __future__ import annotations

from devclean.cli.theme import console
from devclean.core.ai import explain, score


def run(path: str) -> None:
    """解释指定路径对应的清理项。"""
    from devclean.core.scanner import scan_all

    items = scan_all(None, include_broken_refs=False)
    target = path.lower()
    matched = [i for i in items if target in i.path.lower() or target in i.label.lower()]

    if not matched:
        console.print("没有找到匹配的清理项：" + path, style="muted")
        return

    for item in matched[:5]:
        console.print("◆ " + item.label, style="group.title")
        console.print("  路径：" + item.path, style="item.path")
        size = item.size_bytes or 0
        console.print("  体积：" + human_size_text(size), style="muted")
        console.print("  风险：" + item.risk.value, style="muted")
        console.print("  评分：%.1f" % score(item), style="muted")
        console.print("  说明：" + explain(item), style="hint")
        console.print("")


def human_size_text(size: int) -> str:
    from devclean.cli.theme import human_size

    return human_size(size)
