"""路径工具：环境变量展开与路径规范化。

os.path.expandvars 在 POSIX 上只认美元符号形式的变量，不认 Windows 的
%VAR% 写法。这里统一实现 %VAR% 展开，使行为在 Windows 与开发环境
（Linux/macOS）一致，便于跨平台单测。
"""

from __future__ import annotations

import os
import re
from pathlib import Path

_ENV_PATTERN = re.compile(r"%([A-Za-z_][A-Za-z0-9_]*)%")

BACKSLASH = chr(92)


def expand_vars(path: str) -> str:
    """展开路径中的 %VAR% 占位符。

    未定义的环境变量保持原样，便于在报告中显示原始路径。
    """

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        return os.environ.get(name, match.group(0))

    return os.path.expandvars(_ENV_PATTERN.sub(_replace, path))


def normalize_separators(path: str) -> str:
    """把 Windows 风格的反斜杠统一为当前平台的分隔符。

    规则 YAML 用 Windows 写法书写（产物面向 Windows），但在 POSIX 上
    反斜杠不是分隔符，会被当成文件名的一部分。这里做一次归一化，
    使同一份规则在 Windows 与开发环境（Linux/macOS）下都能正确解析，
    也让规则可以在 POSIX 上跑单测。
    """
    if os.sep != BACKSLASH and BACKSLASH in path:
        return path.replace(BACKSLASH, os.sep)
    return path


def expand_path(path: str) -> Path:
    """展开环境变量并归一化分隔符后返回 Path。"""
    return Path(normalize_separators(expand_vars(path)))


def norm(path: str | Path) -> str:
    """归一化路径用于比较：绝对化 + 统一大小写（Windows 语义）。"""
    text = str(path)
    try:
        absolute = os.path.abspath(os.path.expandvars(text))
    except (OSError, ValueError):
        absolute = text
    return os.path.normcase(absolute)


def is_under(path: str | Path, parent: str | Path) -> bool:
    """判断 path 是否位于 parent 之内（规范化后比较）。"""
    p = norm(path)
    q = norm(parent)
    if p == q:
        return True
    return p.startswith(q.rstrip(os.sep) + os.sep)


def long_path(path: str | Path) -> str:
    r"""Windows 长路径前缀（\?）。

    Windows 上 MAX_PATH 默认 260 字符，项目放深一点就会超限，
    此时 os.stat / os.unlink / shutil.move 全部会失败，
    os.path.exists() 更是直接返回 False——看起来像"路径不存在"，
    其实是路径太长读不到。

    给绝对路径加上 \\?\ 前缀就能绕过这个限制（Python 3.8+ 支持）。
    """
    text = str(path)
    if os.name != "nt":
        return text
    if text.startswith("\\\\?\\"):
        return text
    try:
        absolute = os.path.abspath(text)
    except (OSError, ValueError):
        return text
    if not os.path.isabs(absolute):
        return text
    return "\\\\?\\" + absolute


def strip_long_prefix(path: str | Path) -> str:
    """去掉长路径前缀，还原成普通路径（显示和存储用）。"""
    text = str(path)
    prefix = "\\\\?\\"
    if text.startswith(prefix):
        return text[len(prefix):]
    return text


def path_exists(path: str | Path) -> bool:
    """存在性检查，长路径也能正确判断。"""
    try:
        return os.path.exists(long_path(path))
    except (OSError, ValueError):
        return False


def app_dir() -> Path:
    """DevClean 自身数据目录：%LOCALAPPDATA%/devclean。"""
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".local" / "share"
    return base / "devclean"


def user_rules_dir() -> Path:
    """用户规则目录：%LOCALAPPDATA%/devclean/rules.d。"""
    return app_dir() / "rules.d"
