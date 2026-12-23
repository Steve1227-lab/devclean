"""程序入口。

这里先做一件必须最先做的事：把标准输出切到 UTF-8。

Windows 控制台默认代码页可能是 936（中文）或 437（英文），
rich 在老式控制台会用 charmap 编码写中文，一旦遇到代码页编不出的字符
就会抛 UnicodeEncodeError —— 界面直接崩给你看。

所以这里统一：
  1. 把控制台代码页切成 65001（UTF-8）
  2. 把 stdout / stderr 的编码换成 utf-8，编不出的字符用 ? 代替

必须在导入任何会创建 Console 的模块之前执行。
"""

from __future__ import annotations

from devclean.cli.utf8 import force_utf8_console

# 必须在创建 rich Console 之前把控制台切到 UTF-8
force_utf8_console()

from devclean.cli.main import app  # noqa: E402

if __name__ == "__main__":
    app()
