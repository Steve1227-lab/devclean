"""控制台 UTF-8 兜底的回归测试。

Windows 英文系统代码页 437 时，rich 用 charmap 写中文会抛
UnicodeEncodeError，界面直接崩。这个坑必须挡住。
"""

import sys

from devclean.cli.utf8 import force_utf8_console


def test_force_utf8_console_does_not_raise():
    force_utf8_console()


def test_stdout_is_utf8_after_force():
    force_utf8_console()
    encoding = getattr(sys.stdout, "encoding", "") or ""
    assert encoding.lower().replace("-", "") in ("utf8", "")


def test_stderr_is_utf8_after_force():
    force_utf8_console()
    encoding = getattr(sys.stderr, "encoding", "") or ""
    assert encoding.lower().replace("-", "") in ("utf8", "")
