"""无效引用与失效路径检测。

逐项检测：
  - 断链 symlink / junction
  - PATH 中的无效条目
  - 失效虚拟环境（缺少 Scripts\\python.exe）
  - 失效 npm 全局链接
  - 失效 git worktree
  - 失效 conda 环境
  - 失效快捷方式（.lnk，依赖 pylnk3，缺失则跳过）
  - 已知缓存目录下的空目录残留
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from devclean.core.models import Category, Risk, ScanItem
from devclean.core.paths import expand_path
from devclean.core.walk import is_reparse_point, link_target

# 空目录残留只在这些缓存根下检查，避免全盘噪音
EMPTY_DIR_ROOTS = (
    "%LOCALAPPDATA%\\Temp",
    "%LOCALAPPDATA%\\npm-cache",
    "%LOCALAPPDATA%\\pip\\Cache",
    "%USERPROFILE%\\.cache",
)


@dataclass
class BrokenRef:
    """一条失效引用。"""

    label: str
    path: str
    detail: str = ""
    severity: Risk = Risk.SAFE


def _list_drives() -> list[Path]:
    """列出本机固定磁盘。"""
    drives: list[Path] = []
    if os.name == "nt":
        try:
            import ctypes

            mask = ctypes.windll.kernel32.GetLogicalDrives()
            for index, letter in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
                if mask & (1 << index):
                    drives.append(Path(letter + ":\\"))
        except Exception:
            pass
    else:
        drives.append(Path("/"))
    return drives


def find_broken_links(roots: list[Path]) -> list[BrokenRef]:
    """查找目标不存在的符号链接与 junction。"""
    found: list[BrokenRef] = []
    for root in roots:
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(str(root), topdown=True):
            dirnames[:] = [d for d in dirnames if not os.path.islink(os.path.join(dirpath, d))]
            for name in list(dirnames) + list(filenames):
                path = Path(dirpath) / name
                if not is_reparse_point(path):
                    continue
                target = link_target(path)
                if target is None or target.exists():
                    continue
                try:
                    dirnames.remove(name)
                except ValueError:
                    pass
                found.append(
                    BrokenRef(
                        label="断链链接",
                        path=str(path),
                        detail="目标不存在：" + str(target),
                    )
                )
    return found


def find_invalid_path_entries() -> list[BrokenRef]:
    """检查 PATH 中的无效目录。"""
    raw = os.environ.get("PATH", "")
    if not raw:
        return []
    found: list[BrokenRef] = []
    for entry in raw.split(os.pathsep):
        entry = entry.strip().strip('"')
        if not entry:
            continue
        if not Path(entry).is_dir():
            found.append(
                BrokenRef(
                    label="PATH 无效条目",
                    path=entry,
                    detail="目录不存在，需手动修改 PATH 环境变量",
                    severity=Risk.WARN,
                )
            )
    return found


def find_broken_venvs(roots: list[Path]) -> list[BrokenRef]:
    """查找缺少解释器的虚拟环境。"""
    found: list[BrokenRef] = []
    for root in roots:
        if not root.is_dir():
            continue
        for dirpath, dirnames, _files in os.walk(str(root), topdown=True):
            dirnames[:] = [
                d
                for d in dirnames
                if d not in {"node_modules", ".git", "site-packages"}
                and not os.path.islink(os.path.join(dirpath, d))
            ]
            for name in list(dirnames):
                if name not in {".venv", "venv"}:
                    continue
                venv = Path(dirpath) / name
                exe = venv / "Scripts" / "python.exe"
                if not exe.exists():
                    found.append(
                        BrokenRef(
                            label="失效虚拟环境",
                            path=str(venv),
                            detail="缺少 Scripts\\python.exe",
                        )
                    )
                dirnames.remove(name)
    return found


def find_broken_npm_links() -> list[BrokenRef]:
    """检查 %APPDATA%\\npm 下的 .cmd 是否指向不存在的目标。"""
    npm_dir = expand_path("%APPDATA%\\npm")
    if not npm_dir.is_dir():
        return []
    found: list[BrokenRef] = []
    try:
        entries = list(npm_dir.glob("*.cmd"))
    except OSError:
        return []
    for cmd in entries:
        try:
            content = cmd.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        target = _extract_cmd_target(content)
        if target and not Path(target).exists():
            found.append(
                BrokenRef(
                    label="失效 npm 全局链接",
                    path=str(cmd),
                    detail="指向不存在的目标：" + target,
                )
            )
    return found


def _extract_cmd_target(content: str) -> str:
    """从 .cmd 内容里抽出目标路径。"""
    for line in content.splitlines():
        stripped = line.strip().strip('"')
        if stripped.startswith("%") and "\\" in stripped:
            # %~dp0 之类，跳过
            continue
        if stripped.endswith(".js") or stripped.endswith(".cmd") or stripped.endswith(".exe"):
            if "node_modules" in stripped or "node.exe" in stripped:
                return stripped
    return ""


def find_broken_worktrees(roots: list[Path]) -> list[BrokenRef]:
    """查找 .git\\worktrees 下指向不存在的 gitdir。"""
    found: list[BrokenRef] = []
    for root in roots:
        if not root.is_dir():
            continue
        for dirpath, dirnames, _files in os.walk(str(root), topdown=True):
            dirnames[:] = [d for d in dirnames if d != "node_modules"]
            worktrees = Path(dirpath) / "worktrees"
            if not worktrees.is_dir():
                continue
            try:
                children = list(worktrees.iterdir())
            except OSError:
                continue
            for child in children:
                marker = child / "gitdir"
                if not marker.is_file():
                    continue
                try:
                    pointer = marker.read_text(encoding="utf-8", errors="ignore").strip()
                except OSError:
                    continue
                if pointer and not Path(pointer).exists():
                    found.append(
                        BrokenRef(
                            label="失效 git worktree",
                            path=str(child),
                            detail="gitdir 指向不存在的路径：" + pointer,
                            severity=Risk.WARN,
                        )
                    )
    return found


def find_broken_conda_envs() -> list[BrokenRef]:
    """检查 conda 环境是否缺少关键文件。"""
    conda_root = expand_path("%USERPROFILE%\\.conda\\envs")
    if not conda_root.is_dir():
        return []
    found: list[BrokenRef] = []
    try:
        envs = list(conda_root.iterdir())
    except OSError:
        return []
    for env in envs:
        if not env.is_dir():
            continue
        if not (env / "python.exe").exists() and not (env / "conda-meta").is_dir():
            found.append(
                BrokenRef(
                    label="失效 conda 环境",
                    path=str(env),
                    detail="缺少 python.exe 与 conda-meta",
                )
            )
    return found


def find_broken_shortcuts(roots: list[Path]) -> list[BrokenRef]:
    """查找目标不存在的 .lnk 快捷方式（需要 pylnk3）。"""
    try:
        from pylnk3 import lnk
    except ImportError:
        return []

    found: list[BrokenRef] = []
    for root in roots:
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(str(root), topdown=True):
            dirnames[:] = [d for d in dirnames if d != "node_modules"]
            for name in filenames:
                if not name.lower().endswith(".lnk"):
                    continue
                path = Path(dirpath) / name
                try:
                    link = lnk.parse(str(path))
                    target = link.local_path or link.network_path
                except Exception:
                    continue
                if target and not Path(target).exists():
                    found.append(
                        BrokenRef(
                            label="失效快捷方式",
                            path=str(path),
                            detail="目标不存在：" + str(target),
                        )
                    )
    return found


def find_empty_cache_dirs() -> list[BrokenRef]:
    """已知缓存根下的空目录残留。"""
    found: list[BrokenRef] = []
    for raw in EMPTY_DIR_ROOTS:
        root = expand_path(raw)
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(str(root), topdown=True):
            if dirnames or filenames:
                continue
            found.append(
                BrokenRef(
                    label="空目录残留",
                    path=dirpath,
                    detail="缓存目录下的空目录",
                )
            )
    return found


def scan_broken_refs(roots: list[Path] | None = None) -> list[ScanItem]:
    """执行全部失效引用检测。"""
    scan_roots = roots if roots is not None else _list_drives()

    refs: list[BrokenRef] = []
    refs.extend(find_broken_links(scan_roots))
    refs.extend(find_invalid_path_entries())
    refs.extend(find_broken_venvs(scan_roots))
    refs.extend(find_broken_npm_links())
    refs.extend(find_broken_worktrees(scan_roots))
    refs.extend(find_broken_conda_envs())
    refs.extend(find_broken_shortcuts(scan_roots))
    refs.extend(find_empty_cache_dirs())

    return [
        ScanItem(
            category=Category.BROKEN_REFS,
            label=ref.label,
            path=ref.path,
            size_bytes=None,
            risk=ref.severity,
            default_selected=ref.severity == Risk.SAFE,
            source="broken_ref",
            detail=ref.detail,
        )
        for ref in refs
    ]
