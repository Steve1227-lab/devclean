"""doctor 子命令：检测无效引用与失效路径。"""

from __future__ import annotations

from devclean.cli.render import ai_panel, render_results
from devclean.cli.theme import console
from devclean.core.ai import explain, summary


def run(path: str | None = None) -> None:
    """检测无效引用与失效路径。"""
    from devclean.core.scanner.broken_refs import scan_broken_refs

    items = scan_broken_refs([path] if path else None)
    render_results(console, items)

    if items:
        console.print("")
        for item in items[:10]:
            console.print(
                "  " + item.label + " — " + (item.detail or explain(item)),
                style="hint",
            )
        console.print("")
        ai_panel(console, summary(items), [])
