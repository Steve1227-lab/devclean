"""scan 子命令。"""

from __future__ import annotations

import json

from devclean.cli.render import ai_panel, render_results
from devclean.cli.theme import console
from devclean.core.ai import recommend, summary


def run(
    path: str | None = None,
    json_output: bool = False,
    *,
    with_dev_deps: bool = True,
    with_broken_refs: bool = False,
) -> None:
    """执行扫描并展示结果。"""
    from devclean.core.scanner import scan_all

    items = scan_all(
        path,
        include_dev_deps=with_dev_deps,
        include_broken_refs=with_broken_refs,
    )

    if json_output:
        payload = [
            {
                "label": i.label,
                "path": i.path,
                "size_bytes": i.size_bytes,
                "risk": i.risk.value,
                "category": i.category.value,
                "default_selected": i.default_selected,
                "detail": i.detail,
            }
            for i in items
        ]
        console.print_json(json.dumps(payload, ensure_ascii=False))
        return

    render_results(console, items)
    ai_panel(console, summary(items), recommend(items))
