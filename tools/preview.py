"""开发用预览：渲染完整 UI，检查视觉。

用法：
    python tools/preview.py                     # 终端输出
    python tools/preview.py --svg out.svg       # 导出带颜色的 SVG
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from devclean.cli.mascot import Mascot
from devclean.cli.render import (
    ai_panel,
    banner,
    confirm_panel,
    render_results,
    summary_panel,
)
from devclean.cli.theme import console, make_console
from devclean.core.ai import explain, recommend, summary
from devclean.core.models import Category, Risk, ScanItem

GB = 1024 ** 3
MB = 1024 ** 2

ITEMS = [
    ScanItem(Category.SYSTEM, "用户临时文件", r"C:\Users\me\AppData\Local\Temp", 456 * MB, Risk.SAFE, True),
    ScanItem(Category.SYSTEM, "Windows 更新缓存", r"C:\Windows\SoftwareDistribution\Download", 780 * MB, Risk.WARN, False),
    ScanItem(Category.SYSTEM, "崩溃转储", r"C:\Users\me\AppData\Local\CrashDumps", 12 * MB, Risk.SAFE, True),
    ScanItem(Category.SYSTEM, "组件存储", "DISM / StartComponentCleanup", None, Risk.DANGER, False),
    ScanItem(Category.DEV_DEPS, "node_modules", r"D:\projects\a\node_modules", int(1.2 * GB), Risk.SAFE, True),
    ScanItem(Category.DEV_DEPS, "node_modules", r"D:\projects\active-b\node_modules", int(2.1 * GB), Risk.ACTIVE, False),
    ScanItem(Category.DEV_DEPS, ".venv", r"D:\projects\c\.venv", 340 * MB, Risk.SAFE, True),
    ScanItem(Category.DEV_DEPS, "target", r"D:\projects\active-d\target", int(3.8 * GB), Risk.ACTIVE, False),
    ScanItem(Category.DEV_DEPS, "pip 缓存", "pip cache purge", None, Risk.WARN, False),
    ScanItem(Category.BROKEN_REFS, "断链 symlink", r"D:\old\link → E:\missing", None, Risk.SAFE, True),
    ScanItem(Category.BROKEN_REFS, "失效 venv", r"D:\projects\old\.venv", None, Risk.SAFE, True),
    ScanItem(Category.BROKEN_REFS, "PATH 无效条目", r"C:\tools\removed\bin", None, Risk.WARN, False),
]


def draw(con) -> None:
    from devclean import __version__

    banner(con, __version__)
    render_results(con, ITEMS)
    ai_panel(con, summary(ITEMS), recommend(ITEMS))

    con.print("  扫描中…")
    for line in Mascot.working().lines("  "):
        con.print(line)
    con.print("")

    confirm_panel(
        con,
        15,
        int(9.6 * GB),
        has_danger=True,
        trash_mode="受管回收站（可用 devclean undo 撤销）",
    )

    for line in Mascot.happy().lines("  "):
        con.print(line)
    summary_panel(
        con,
        15,
        int(9.6 * GB),
        r"%LOCALAPPDATA%\devclean\audit.jsonl",
    )


def main() -> None:
    args = sys.argv[1:]
    if "--svg" in args:
        idx = args.index("--svg")
        out = args[idx + 1] if len(args) > idx + 1 else "preview.svg"
        con = make_console(force_terminal=True, width=100, record=True)
        draw(con)
        con.save_svg(out, title="DevClean UI Preview")
        svg = Path(out).read_text(encoding="utf-8")
        svg = svg.replace(
            "font-family: Fira Code, monospace",
            "font-family: Noto Sans Mono CJK SC, DejaVu Sans Mono, monospace",
        )
        Path(out).write_text(svg, encoding="utf-8")
        print("SVG 已导出：" + out)
        return
    draw(console)


if __name__ == "__main__":
    main()
