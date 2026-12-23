"""控制台 UTF-8 兜底。

Windows 控制台默认代码页可能是 936（中文）或 437（英文）。
rich 在老式控制台会用 charmap 编码写中文，一旦遇到代码页编不出的字符
就抛 UnicodeEncodeError —— 界面直接崩给你看（英文系统上必现）。

这里统一把控制台切到 UTF-8：
  1. SetConsoleOutputCP(65001) 让控制台按 UTF-8 解码
  2. stdout / stderr 的编码换成 utf-8，编不出的字符用 ? 代替

必须在创建 rich Console 之前调用。
"""

from __future__ import annotations

import os
import sys


def force_utf8_console() -> None:
    """让控制台能安全输出中文（失败也不影响使用）。"""
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:
            pass

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
