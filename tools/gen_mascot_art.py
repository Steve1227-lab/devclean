"""生成吉祥物各姿态的像素图并写回 mascot.py。

用坐标拼装，保证每行严格 16 格。
"""

import re
from pathlib import Path

W = 16


def blank(rows):
    return [["." for _ in range(W)] for _ in range(rows)]


def put(grid, row, col, ch):
    if 0 <= row < len(grid) and 0 <= col < W:
        grid[row][col] = ch


def body(grid, top=0):
    """画小扫的身体：圆角方块 + 眼睛 + 腿。"""
    rows = [
        "................",
        ".....OOOOOO.....",
        "...OOLLLLLLOO...",
        "..OLLLLLLLLLLO..",
        "..OLLDDLLDDLLO..",
        "..OLLDDLLDDLLO..",
        "..OLLLLLLLLLLO..",
        "...OLLLLLLLLO...",
        "...OOO....OOO...",
        "...OO......OO...",
    ]
    for r, line in enumerate(rows):
        for c, ch in enumerate(line):
            put(grid, r + top, c, ch)


def art_base():
    g = blank(11)
    body(g, 0)
    return g


def art_blink():
    g = blank(11)
    body(g, 0)
    # 闭眼：眼睛变一条线
    for c in range(5, 7):
        put(g, 5, c, "D")
    for c in range(9, 11):
        put(g, 5, c, "D")
    for c in range(5, 7):
        put(g, 4, c, "L")
    for c in range(9, 11):
        put(g, 4, c, "L")
    return g


def art_working():
    g = blank(11)
    body(g, 1)
    # 腿分开
    for c in range(2, 5):
        put(g, 9, c, "O")
    for c in range(11, 14):
        put(g, 9, c, "O")
    for c in range(1, 3):
        put(g, 10, c, "O")
    for c in range(13, 15):
        put(g, 10, c, "O")
    return g


def art_happy():
    g = blank(10)
    body(g, 0)
    # 眼睛上挑成弧线
    for c in range(4, 7):
        put(g, 3, c, "D")
    for c in range(9, 12):
        put(g, 3, c, "D")
    for c in range(5, 7):
        put(g, 4, c, "L")
    for c in range(9, 11):
        put(g, 4, c, "L")
    return g


def art_sleeping():
    g = blank(10)
    body(g, 1)
    for c in range(5, 7):
        put(g, 4, c, "D")
    for c in range(9, 11):
        put(g, 4, c, "D")
    return g


def art_thinking():
    g = blank(12)
    body(g, 3)
    # 头顶问号
    for c, ch in ((7, "D"), (8, "D"), (9, "D")):
        put(g, 1, c, ch)
    put(g, 2, 8, "D")
    for c, ch in ((7, "D"), (8, "D"), (9, "D")):
        put(g, 3, c, ch)
    # 眼睛上看
    for c in range(5, 7):
        put(g, 6, c, "D")
    for c in range(9, 11):
        put(g, 6, c, "D")
    for c in range(5, 7):
        put(g, 5, c, "L")
    for c in range(9, 11):
        put(g, 5, c, "L")
    return g


def art_mopping():
    g = blank(13)
    body(g, 0)
    # 身体前倾，腿叉开
    for c in range(2, 5):
        put(g, 8, c, "O")
    for c in range(11, 14):
        put(g, 8, c, "O")
    for c in range(2, 4):
        put(g, 9, c, "O")
    for c in range(12, 14):
        put(g, 9, c, "O")
    # 右手边的抹布（贴着身体右下）
    for r in (8, 9):
        for c in (14, 15):
            put(g, r, c, "E")
    return g


def art_mop():
    g = blank(15)
    body(g, 0)
    # 拖把柄：贴在身体右侧
    for r in range(3, 11):
        put(g, r, 14, "P")
    # 拖把头
    for r in (11, 12):
        for c in range(13, 16):
            put(g, r, c, "P")
    for c in range(12, 16):
        put(g, 13, c, "P")
    return g


def dump(grid):
    return tuple("".join(row) for row in grid)


def fmt(name, grid):
    lines = [name + " = ("]
    for row in grid:
        lines.append('    "%s",' % "".join(row))
    lines.append(")")
    return "\n".join(lines)


ARTS = {
    "BASE_ART": art_base(),
    "BLINK_ART": art_blink(),
    "WORK_ART": art_working(),
    "HAPPY_ART": art_happy(),
    "SLEEP_ART": art_sleeping(),
    "THINK_ART": art_thinking(),
    "MOPPING_ART": art_mopping(),
    "MOP_ART": art_mop(),
}

path = Path("/workspace/devclean/cli/mascot.py")
source = path.read_text(encoding="utf-8")

for name, grid in ARTS.items():
    block = fmt(name, grid)
    pattern = re.compile(
        r"^" + name + r" = \(.*?^\)$", re.S | re.M
    )
    if not pattern.search(source):
        print("!! 未找到", name)
        continue
    source = pattern.sub(lambda m: block, source, count=1)

path.write_text(source, encoding="utf-8")
print("已更新 " + str(path))
for name, grid in ARTS.items():
    print(name, len(grid), sorted({len(r) for r in grid}))
