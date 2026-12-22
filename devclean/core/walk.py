"""安全目录遍历。

统一处理三件事：
  1. 不跟随重解析点（symlink / junction），避免越界与循环；
  2. 权限错误静默跳过，不中断整次扫描；
  3. 不进入 .git 内部、node_modules 嵌套等无意义区域。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator

from devclean.core.paths import long_path

# Windows: FILE_ATTRIBUTE_REPARSE_POINT
REPARSE_POINT = 0x400

# 默认跳过的目录名
SKIP_DIR_NAMES = {
    ".git",
    "$Recycle.Bin",
    "System Volume Information",
    "Windows.old",
}


def stat_attributes(path: Path) -> int:
    """返回 st_file_attributes（Windows / macOS 有，Linux 返回 0）。"""
    try:
        return getattr(os.stat(path, follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return 0


def is_reparse_point(path: Path) -> bool:
    """判断是否为重解析点（symlink / junction / 挂载点）。"""
    try:
        if os.path.islink(path):
            return True
    except OSError:
        return False
    if stat_attributes(path) & REPARSE_POINT:
        return True
    isjunction = getattr(os.path, "isjunction", None)
    if isjunction is not None:
        try:
            return bool(isjunction(path))
        except OSError:
            return False
    return False


def link_target(path: Path) -> Path | None:
    """返回链接目标（解析相对链接），非链接返回 None。"""
    try:
        if not os.path.islink(path):
            return None
        target = os.readlink(path)
    except OSError:
        return None
    if not os.path.isabs(target):
        target = os.path.join(os.path.dirname(str(path)), target)
    return Path(target)


def walk_dirs(
    root: Path,
    *,
    max_depth: int | None = None,
    skip_names: set[str] | None = None,
    include_hidden: bool = True,
) -> Iterator[Path]:
    """深度优先遍历目录，逐个 yield 目录本身（含 root）。

    不跟随重解析点。权限错误静默跳过。
    """
    skip = SKIP_DIR_NAMES if skip_names is None else skip_names
    root = Path(root)
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack:
        current, depth = stack.pop()
        yield current
        if max_depth is not None and depth >= max_depth:
            continue
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if not entry.is_dir(follow_symlinks=False):
                            continue
                        if entry.name in skip:
                            continue
                        if not include_hidden and entry.name.startswith("."):
                            continue
                        if is_reparse_point(Path(entry.path)):
                            continue
                    except OSError:
                        continue
                    stack.append((Path(entry.path), depth + 1))
        except OSError:
            continue


def walk_files(
    root: Path,
    *,
    skip_names: set[str] | None = None,
    max_depth: int | None = None,
) -> Iterator[Path]:
    """遍历目录下的所有文件（不跟随重解析点）。"""
    skip = SKIP_DIR_NAMES if skip_names is None else skip_names
    for directory in walk_dirs(root, max_depth=max_depth, skip_names=skip):
        try:
            with os.scandir(directory) as it:
                for entry in it:
                    try:
                        if entry.is_file(follow_symlinks=False):
                            yield Path(entry.path)
                    except OSError:
                        continue
        except OSError:
            continue


def dir_size(path: Path, *, skip_links: bool = True) -> int:
    """递归计算目录字节数。

    skip_links=True 时不统计符号链接指向的内容（只算链接本身）。
    """
    total = 0
    stack = [Path(path)]
    while stack:
        current = stack.pop()
        try:
            # 长路径前缀：Windows 上超过 260 字符的目录必须这样才能读到
            with os.scandir(long_path(current)) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            if skip_links:
                                continue
                        if entry.is_dir(follow_symlinks=False):
                            if skip_links and is_reparse_point(Path(entry.path)):
                                continue
                            stack.append(Path(entry.path))
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total
