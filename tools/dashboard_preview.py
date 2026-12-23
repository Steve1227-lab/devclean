"""仪表盘预览：把 ANSI 输出直接画成 PNG。

rich 的 Layout 导出到 SVG / HTML 会丢失嵌套结构，
所以这里自己解析 ANSI 序列，用 PIL 逐字符绘制。
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from devclean.cli.dashboard import DashboardState, render_dashboard
from devclean.cli.mascot import Mascot
from devclean.core.models import Category, Risk, ScanItem

GB = 1024 ** 3
MB = 1024 ** 2

ITEMS = [
    ScanItem(Category.SYSTEM, "用户临时文件", r"C:\Users\me\AppData\Local\Temp", 456 * MB, Risk.SAFE, True),
    ScanItem(Category.SYSTEM, "Windows 更新缓存", r"C:\Windows\SoftwareDistribution\Download", 780 * MB, Risk.WARN, False),
    ScanItem(Category.SYSTEM, "崩溃转储", r"C:\Users\me\AppData\Local\CrashDumps", 12 * MB, Risk.SAFE, True),
    ScanItem(Category.DEV_DEPS, "node_modules", r"D:\projects\a\node_modules", int(1.2 * GB), Risk.SAFE, True),
    ScanItem(Category.DEV_DEPS, "node_modules", r"D:\projects\active-b\node_modules", int(2.1 * GB), Risk.ACTIVE, False),
    ScanItem(Category.DEV_DEPS, ".venv", r"D:\projects\c\.venv", 340 * MB, Risk.SAFE, True),
    ScanItem(Category.DEV_DEPS, "target", r"D:\projects\active-d\target", int(3.8 * GB), Risk.ACTIVE, False),
    ScanItem(Category.BROKEN_REFS, "断链 symlink", r"D:\old\link → E:\missing", None, Risk.SAFE, True),
    ScanItem(Category.BROKEN_REFS, "失效 venv", r"D:\projects\old\.venv", None, Risk.SAFE, True),
    ScanItem(
        Category.SYSTEM,
        "nodejs 全局包",
        r"C:\Program Files\nodejs\node_modules",
        220 * MB,
        Risk.SAFE,
        False,
        meta={
            "reject_code": "PROTECTED_DIR",
            "reject_label": "受保护",
            "reject_reason": "位于受保护目录内：C:\Program Files",
        },
    ),
]

FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansMonoCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
]

ESC = chr(27)
NL = chr(10)
SGR = re.compile(ESC + r"\[([0-9;]*)m")
DEFAULT_COLOR = (212, 205, 199)


def parse_ansi(text):
    """把 ANSI 文本解析成 [[(字符, RGB), ...], ...]。"""
    lines = []
    color = DEFAULT_COLOR
    for raw in text.split(NL):
        row = []
        index = 0
        for match in SGR.finditer(raw):
            for char in raw[index : match.start()]:
                row.append((char, color))
            codes = match.group(1)
            if codes in ("", "0"):
                color = DEFAULT_COLOR
            elif codes.startswith("38;2;"):
                parts = codes.split(";")
                color = (int(parts[2]), int(parts[3]), int(parts[4]))
            index = match.end()
        for char in raw[index:]:
            row.append((char, color))
        lines.append(row)
    return lines


def build_state():
    return DashboardState(
        title="DevClean",
        phase="勾选要清理的项目",
        current="正在计算 D:\\projects\\b\\node_modules 的体积…",
        items=ITEMS,
        checked=[True, False, True, True, False, True, False, True, True, False],
        cursor=3,
        done=[
            "用户临时文件 已清理 456 MB",
            "崩溃转储 已清理 12 MB",
            ".next 缓存 已清理 320 MB",
        ],
        counters={
            "可释放": "8.7 GB",
            "条目数": "9",
            "不可清理": "1 项",
            "· 原因": "受保护 1",
            "未扫描": "无效引用（加 --broken 开启）",
        },
        progress=(3, 9),
        footer=(
            "空格勾选 · a 全选 · i 反选 · e 展开 · f 只看已选 · "
            "↑↓ 移动 · 回车确认　已选 6 项 · 5.2 GB"
        ),
    )


def build_scan_state():
    """扫描阶段的状态：当前盘 + 当前文件（v0.5.0 的重点）。"""
    from devclean.cli.app import DashboardApp

    state = DashboardState(
        title="DevClean",
        phase="开发者依赖",
        current="扫描 开发者依赖",
        drive="D:\\",
        scanning="D:\\projects\\active-b\\node_modules\\.package-lock.json",
        counters={"当前盘": "D:\\", "已用时": "3.2s"},
    )
    app = DashboardApp(state)
    state.right_lines = app._scan_lines(60)
    return state


def build_clean_state():
    """清理阶段：进度条 + 当前正在删的条目（v0.7.0 的重点）。"""
    from devclean.cli.app import DashboardApp

    state = DashboardState(
        title="DevClean",
        phase="清理中",
        current="清理 37/120 · 正在删除 node_modules",
        progress=(37, 120),
        counters={"可释放": "8.4 GB", "已释放": "3.1 GB"},
        done=[
            "✓ 用户临时文件",
            "✓ Windows 更新缓存",
            "✓ 崩溃转储",
            "✓ node_modules（1240 个文件）",
        ],
    )
    app = DashboardApp(state)
    state.right_lines = app._clean_lines()
    return state


def _draw_state_png(state, art, out, width=118, height=32, scale=2):
    """按给定状态渲染成 PNG。"""
    import unicodedata

    from PIL import Image, ImageDraw, ImageFont

    ascii_font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
    cjk_font_path = next(
        (p for p in FONT_CANDIDATES if Path(p).exists()),
        FONT_CANDIDATES[-1],
    )

    size = 14 * scale
    font_ascii = ImageFont.truetype(ascii_font_path, size)
    probe = Image.new("RGB", (10, 10))
    draw = ImageDraw.Draw(probe)
    cell_w = int(round(draw.textlength("M", font=font_ascii)))

    font_cjk = ImageFont.truetype(cjk_font_path, size)
    cjk_advance = draw.textlength("中", font=font_cjk)
    if cjk_advance > 0:
        factor = (cell_w * 2) / cjk_advance
        font_cjk = ImageFont.truetype(cjk_font_path, max(1, int(size * factor)))

    cell_h = int(round(size * 1.42))

    rows = parse_ansi(
        render_dashboard(state, art, width=width, height=height)
    )
    cols = max((len(r) for r in rows), default=width)

    img = Image.new(
        "RGB", (cols * cell_w + 32, len(rows) * cell_h + 32), (26, 25, 23)
    )
    draw = ImageDraw.Draw(img)
    for y, row in enumerate(rows):
        x = 0
        for char, rgb in row:
            wide = unicodedata.east_asian_width(char) in ("W", "F")
            if char != " ":
                font = font_cjk if wide else font_ascii
                draw.text(
                    (16 + x * cell_w, 16 + y * cell_h), char, font=font, fill=rgb
                )
            x += 2 if wide else 1
    img.save(out)


def render_scan_png(out, width=118, height=32, scale=2):
    """渲染扫描阶段画面。"""
    _draw_state_png(
        build_scan_state(), Mascot.working(), out, width, height, scale
    )


def render_clean_png(out, width=118, height=32, scale=2):
    """渲染清理阶段画面。"""
    _draw_state_png(
        build_clean_state(), Mascot.working(), out, width, height, scale
    )


def render_png(out, width=118, height=32, scale=2):
    """渲染成 PNG。"""
    import unicodedata

    from PIL import Image, ImageDraw, ImageFont

    ascii_font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
    cjk_font_path = next(
        (p for p in FONT_CANDIDATES if Path(p).exists()),
        FONT_CANDIDATES[-1],
    )

    size = 14 * scale
    font_ascii = ImageFont.truetype(ascii_font_path, size)
    probe = Image.new("RGB", (10, 10))
    draw = ImageDraw.Draw(probe)
    cell_w = int(round(draw.textlength("M", font=font_ascii)))

    # CJK 字体要缩放到：一个汉字正好占两个 ASCII 格
    font_cjk = ImageFont.truetype(cjk_font_path, size)
    cjk_advance = draw.textlength("中", font=font_cjk)
    if cjk_advance > 0:
        factor = (cell_w * 2) / cjk_advance
        font_cjk = ImageFont.truetype(cjk_font_path, max(1, int(size * factor)))

    cell_h = int(round(size * 1.42))

    rows = parse_ansi(
        render_dashboard(build_state(), Mascot.idle(), width=width, height=height)
    )
    cols = max((len(r) for r in rows), default=width)

    img = Image.new(
        "RGB", (cols * cell_w + 32, len(rows) * cell_h + 32), (26, 25, 23)
    )
    draw = ImageDraw.Draw(img)
    for y, row in enumerate(rows):
        x = 0
        for char, rgb in row:
            wide = unicodedata.east_asian_width(char) in ("W", "F")
            if char != " ":
                font = font_cjk if wide else font_ascii
                draw.text(
                    (16 + x * cell_w, 16 + y * cell_h), char, font=font, fill=rgb
                )
            x += 2 if wide else 1
    img.save(out)


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--png" in args:
        idx = args.index("--png")
        out = args[idx + 1] if len(args) > idx + 1 else "dashboard.png"
        render_png(out)
        print("PNG 已导出：" + out)
    elif "--scan-png" in args:
        idx = args.index("--scan-png")
        out = args[idx + 1] if len(args) > idx + 1 else "dashboard_scan.png"
        render_scan_png(out)
        print("PNG 已导出：" + out)
    elif "--clean-png" in args:
        idx = args.index("--clean-png")
        out = args[idx + 1] if len(args) > idx + 1 else "dashboard_clean.png"
        render_clean_png(out)
        print("PNG 已导出：" + out)
    else:
        from devclean.cli.theme import console

        console.print(
            render_dashboard(build_state(), Mascot.idle(), width=118, height=32)
        )
