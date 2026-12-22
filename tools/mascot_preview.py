"""预览吉祥物各帧与各姿态。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from devclean.cli.mascot import Mascot
from devclean.cli.theme import console, make_console

FRAMES = [
    ("待机", Mascot.idle()),
    ("眨眼", Mascot.blink()),
    ("工作中", Mascot.working()),
    ("思考中", Mascot.thinking()),
    ("擦地中", Mascot.mopping()),
    ("举拖把", Mascot.with_mop()),
    ("睡着了", Mascot.sleeping()),
    ("完成", Mascot.happy()),
]


def draw(con) -> None:
    for name, art in FRAMES:
        con.print("[mascot.caption]" + name + "[/]")
        for line in art.lines("  "):
            con.print(line)
        con.print()


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--svg" in args:
        idx = args.index("--svg")
        out = args[idx + 1] if len(args) > idx + 1 else "mascot.svg"
        con = make_console(force_terminal=True, width=60, record=True)
        draw(con)
        con.save_svg(out, title="DevClean Mascot")
        svg = Path(out).read_text(encoding="utf-8")
        svg = svg.replace(
            "font-family: Fira Code, monospace",
            "font-family: Noto Sans Mono CJK SC, DejaVu Sans Mono, monospace",
        )
        Path(out).write_text(svg, encoding="utf-8")
        print("SVG 已导出：" + out)
    else:
        draw(console)
