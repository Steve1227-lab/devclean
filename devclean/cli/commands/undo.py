"""undo 子命令：恢复最近一次清理。"""

from __future__ import annotations

from devclean.cli.mascot import Mascot
from devclean.cli.theme import console
from devclean.core.cleaner import Cleaner
from devclean.core.undo import undo_last


def run() -> None:
    """恢复最近一次清理。"""
    cleaner = Cleaner()
    result = undo_last(cleaner)

    for line in Mascot.idle().lines("  "):
        console.print(line)

    if result.restored:
        console.print(
            "已恢复 %d 项" % result.restored,
            style="success",
        )
    for message in result.messages:
        console.print(message, style="muted")
    if result.failed:
        console.print("失败 %d 项" % result.failed, style="error")
    if result.skipped:
        console.print("跳过 %d 项" % result.skipped, style="warning")
