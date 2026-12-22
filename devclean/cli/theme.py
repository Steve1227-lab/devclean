"""Claude Code 风格终端主题。

所有颜色、符号、样式集中在此处。渲染层只引用这里的常量，
避免在渲染代码里散落硬编码的颜色值。

配色取自规划文档 4.1：
  主色   Claude 橙 #D97757
  辅助色 暖灰     #8B8680
  安全   绿       #4E9A06
  需注意 黄       #C4A000
  危险   红       #CC0000
"""

from __future__ import annotations

from rich.console import Console
from rich.text import Text
from rich.theme import Theme

# --- 调色板 ---------------------------------------------------------------

PRIMARY = "#D97757"   # 标题、提示符、高亮
MUTED = "#8B8680"    # 次要信息、路径
BORDER = "#5A5550"   # 面板边框
SAFE = "#4E9A06"     # 安全 / 成功
WARN = "#C4A000"     # 需注意 / 活跃项目
DANGER = "#CC0000"   # 危险 / 错误
TEXT = "#D4CDC7"     # 正文
DIM = "#6E6862"      # 极次要信息

# --- 符号 ----------------------------------------------------------------
# 选型原则：只用 DejaVu Sans Mono / Noto CJK / Cascadia 普遍覆盖的码位，
# 避免终端回退失败出现豆腐块。
#   规划原稿用 ⏺(U+23FA) 与 ⎿(U+23BF)，二者缺字形率较高，
#   故默认改用 ◆ 与 └─，需要时改回这两个常量即可。

GROUP = "◆"      # 分组标题
ITEM = "└─"      # 从属项
PROMPT = "›"     # 输入提示符
DOT = "●"        # 状态圆点
CHECKED = "✓"    # 已勾选
SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def size_style(size_bytes: int) -> str:
    """按体积选择样式：>1GB 橙色加粗，>100MB 黄色，其余默认。"""
    if size_bytes > 1024 ** 3:
        return "size.large"
    if size_bytes > 100 * 1024 ** 2:
        return "size.medium"
    return "size.small"


def risk_style(risk: str) -> str:
    """风险等级 -> 样式名。"""
    return {
        "safe": "risk.safe",
        "warn": "risk.warn",
        "danger": "risk.danger",
        "active": "risk.warn",
    }.get(risk, "muted")


def risk_dot(risk: str) -> Text:
    """风险等级 -> 带样式的状态圆点。

    返回 Text 而非字符串：rich 的 Text 不解析 markup，
    样式必须通过 style 参数附加。
    """
    return Text(DOT, style=risk_style(risk))


DEV_CLEAN_THEME = Theme(
    {
        "banner.title": "bold " + PRIMARY,
        "banner.subtitle": MUTED,
        "group.title": "bold " + PRIMARY,
        "group.meta": MUTED,
        "prompt": "bold " + PRIMARY,
        "item.label": TEXT,
        "item.checked": SAFE,
        "item.unchecked": MUTED,
        "item.path": MUTED,
        "size.large": "bold " + PRIMARY,
        "size.medium": WARN,
        "size.small": TEXT,
        "risk.safe": SAFE,
        "risk.warn": WARN,
        "risk.danger": "bold " + DANGER,
        "muted": MUTED,
        "dim": DIM,
        "text": TEXT,
        "border": BORDER,
        "success": SAFE,
        "warning": WARN,
        "error": "bold " + DANGER,
        "hint": "italic " + MUTED,
        "stat": "bold " + PRIMARY,
        # 吉祥物
        "mascot.body": PRIMARY,
        "mascot.light": "#E8967A",
        "mascot.dark": "#A85A3C",
        "mascot.eye": "#FFF1E8",
        "mascot.pupil": "#2B2320",
        "mascot.caption": MUTED,
    }
)


def make_console(
    *,
    force_terminal: bool | None = None,
    width: int | None = None,
    record: bool = False,
) -> Console:
    """创建带 DevClean 主题的 rich Console。

    force_terminal=True 用于非交互环境（如 CI 截图）下仍保留颜色。
    record=True 开启输出录制，导出 SVG 时必需。
    """
    return Console(
        theme=DEV_CLEAN_THEME,
        force_terminal=force_terminal,
        width=width,
        highlight=False,
        record=record,
    )


console = make_console()


def human_size(num_bytes: float) -> str:
    """人类可读的体积，带一位小数。"""
    if num_bytes < 1024:
        return str(int(num_bytes)) + " B"
    value = float(num_bytes)
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024.0
        if value < 1024.0:
            return format(value, ".1f") + " " + unit
    return format(value, ".1f") + " PB"
