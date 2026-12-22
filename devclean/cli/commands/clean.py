"""clean 子命令。"""

from __future__ import annotations

from devclean.cli.commands import flow as flow_mod


def run(apply_: bool = False, **kwargs) -> None:
    """交互式清理。"""
    flow_mod.run(apply_=apply_, **kwargs)
