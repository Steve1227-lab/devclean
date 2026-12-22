"""ask 子命令：用自然语言描述你想清理什么。"""

from __future__ import annotations

from devclean.cli.commands import flow as flow_mod


def run(text: str) -> None:
    """按自然语言描述执行清理流程。"""
    flow_mod.run(intent_text=text)
