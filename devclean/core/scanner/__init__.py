"""统一扫描调度。

把三个扫描器串起来：系统垃圾 -> 开发者依赖 -> 失效引用。
"""

from __future__ import annotations

import os
from pathlib import Path

from devclean.core.models import ScanItem
from devclean.core.scanner.broken_refs import scan_broken_refs
from devclean.core.scanner.dev_deps import scan_dev_deps
from devclean.core.scanner.system import scan_system_junk


def default_roots() -> list[Path]:
    """默认扫描根：各固定磁盘。"""
    roots: list[Path] = []
    if os.name == "nt":
        try:
            import ctypes

            mask = ctypes.windll.kernel32.GetLogicalDrives()
            for index, letter in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
                if mask & (1 << index):
                    roots.append(Path(letter + ":\\"))
        except Exception:
            pass
    else:
        roots.append(Path("/"))
    return roots


def scan_all(
    path: str | None = None,
    *,
    include_system: bool = True,
    include_dev_deps: bool = True,
    include_broken_refs: bool = False,
    roots: list[Path] | None = None,
    on_progress=None,
) -> list[ScanItem]:
    """执行一次完整扫描。

    path 指定时只扫描该路径。include_broken_refs 全盘检测开销大，默认关闭。
    on_progress 回调收到 (阶段, 当前路径)。
    """
    items: list[ScanItem] = []

    def _report(phase: str, current: str) -> None:
        if on_progress is not None:
            on_progress(phase, current)

    if include_system:
        _report("系统垃圾", "")
        items.extend(
            scan_system_junk(
                path, on_progress=lambda p: _report("系统垃圾", p)
            )
        )

    if include_dev_deps:
        scan_roots = (
            [Path(path)]
            if path
            else (roots if roots is not None else default_roots())
        )
        items.extend(
            scan_dev_deps(
                scan_roots,
                on_progress=lambda p: _report("开发者依赖", p),
            )
        )

    if include_broken_refs:
        scan_roots = (
            [Path(path)] if path else (roots if roots is not None else default_roots())
        )
        items.extend(scan_broken_refs(scan_roots))

    return items
