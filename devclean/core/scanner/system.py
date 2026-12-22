"""系统常规垃圾扫描器。

按规则遍历候选路径，计算体积，生成 ScanItem 列表。
路径不存在或无权限时静默跳过。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from devclean.core.models import Category, Risk, ScanItem
from devclean.core.paths import expand_path, long_path
from devclean.core.rules.loader import load_rules


def expand(path: str) -> Path:
    """展开 %VAR% 环境变量占位并转为 Path。"""
    return expand_path(path)


def dir_size(path: Path) -> int:
    """递归计算目录总字节数，跳过重解析点与权限错误。"""
    total = 0
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(long_path(current)) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def _rule_items(rule: dict[str, Any]) -> list[ScanItem]:
    rtype = rule.get("type")
    if rtype != "path" and rtype != "glob":
        return []

    raw_path = str(rule.get("path", ""))
    if not raw_path:
        return []

    base = expand(raw_path)
    category = Category(rule.get("category", "system"))
    risk = Risk(rule.get("risk", "safe"))
    default_selected = bool(rule.get("default_selected", False))

    items: list[ScanItem] = []
    if rtype == "path":
        if not base.exists():
            return []
        size = dir_size(base) if rule.get("needs_size", True) else None
        items.append(
            ScanItem(
                category=category,
                label=str(rule.get("label", base.name)),
                path=str(base),
                size_bytes=size,
                risk=risk,
                default_selected=default_selected,
                source=str(rule.get("id")),
                meta={"requires_admin": bool(rule.get("requires_admin", False))},
            )
        )
        return items

    pattern = str(rule.get("glob", ""))
    if not pattern or not base.is_dir():
        return []

    matches = []
    for match in sorted(base.glob(pattern)):
        try:
            if match.is_file():
                matches.append(match)
        except OSError:
            continue
    if not matches:
        return []

    total = 0
    sizes = []
    for match in matches:
        try:
            size = match.stat().st_size
        except OSError:
            size = 0
        sizes.append(size)
        total += size

    label = str(rule.get("label", base.name))
    meta = {"requires_admin": bool(rule.get("requires_admin", False))}

    if len(matches) == 1:
        items.append(
            ScanItem(
                category=category,
                label=label,
                path=str(matches[0]),
                size_bytes=sizes[0],
                risk=risk,
                default_selected=default_selected,
                source=str(rule.get("id")),
                meta=meta,
            )
        )
        return items

    # 同一目录下的一堆小文件（缩略图缓存之类）聚合成一条，
    # 否则几十个文件就能把列表占满，看着像卡住了。
    meta["files"] = [str(m) for m in matches]
    meta["file_count"] = len(matches)
    items.append(
        ScanItem(
            category=category,
            label="%s（%d 个文件）" % (label, len(matches)),
            path=str(base),
            size_bytes=total,
            risk=risk,
            default_selected=default_selected,
            source=str(rule.get("id")),
            meta=meta,
        )
    )
    return items


def scan_system_junk(path: str | None = None, on_progress=None) -> list[ScanItem]:
    """扫描系统常规垃圾。

    path 指定时，只返回位于该路径下的条目（用于局部扫描）。
    on_progress 回调收到当前正在处理的路径。
    """
    items: list[ScanItem] = []
    for rule in load_rules():
        if rule.get("category") != "system":
            continue
        if on_progress is not None:
            raw = str(rule.get("path", ""))
            on_progress(str(expand(raw)) if raw else "")
        items.extend(_rule_items(rule))

    if path:
        root = os.path.normcase(os.path.abspath(path))
        items = [
            i for i in items if os.path.normcase(i.path).startswith(root)
        ]
    return items
