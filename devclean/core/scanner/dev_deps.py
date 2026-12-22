"""开发者依赖扫描器。

按生态扫描构建产物与依赖目录，统计体积并判定项目活跃度：
近期有改动的项目标记为「活跃项目」，默认不勾选。
"""

from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from devclean.core.models import Category, Risk, ScanItem
from devclean.core.paths import long_path, strip_long_prefix
from devclean.core.walk import dir_size, is_reparse_point

# 活跃判定阈值：项目目录在此天数内有改动即视为活跃
ACTIVE_DAYS = 14


@dataclass(frozen=True)
class DepPattern:
    """一种依赖目录模式。"""

    name: str
    ecosystem: str
    dir_name: str


DEP_PATTERNS = (
    DepPattern("node_modules", "node", "node_modules"),
    DepPattern(".next", "node", ".next"),
    DepPattern(".nuxt", "node", ".nuxt"),
    DepPattern(".svelte-kit", "node", ".svelte-kit"),
    DepPattern(".turbo", "node", ".turbo"),
    DepPattern(".parcel-cache", "node", ".parcel-cache"),
    DepPattern(".venv", "python", ".venv"),
    DepPattern("venv", "python", "venv"),
    DepPattern("__pycache__", "python", "__pycache__"),
    DepPattern(".pytest_cache", "python", ".pytest_cache"),
    DepPattern(".mypy_cache", "python", ".mypy_cache"),
    DepPattern(".ruff_cache", "python", ".ruff_cache"),
    DepPattern("target", "rust", "target"),
    DepPattern(".gradle", "jvm", ".gradle"),
    DepPattern(".dart_tool", "dart", ".dart_tool"),
    DepPattern("obj", "dotnet", "obj"),
    DepPattern(".terraform", "terraform", ".terraform"),
)

# 这些目录内部再出现的同名目录不重复统计（嵌套构建产物）
NESTED_CONTAINERS = {"node_modules", ".gradle", "target", "obj"}

# 扫描时直接跳过的系统目录（顶层剪枝）
SYSTEM_SCAN_SKIP = {
    # POSIX
    "/usr",
    "/proc",
    "/sys",
    "/dev",
    "/boot",
    "/snap",
    "/etc",
    "/opt",
    "/var/lib",
    "/var/cache",
    # Windows
    "C:\\Windows",
    "C:\\Program Files",
    "C:\\Program Files (x86)",
    "C:\\ProgramData",
    "C:\\$Recycle.Bin",
    "C:\\Recovery",
}

# 判定「这是一个项目」的标志文件
PROJECT_MARKERS = {
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "setup.py",
    "pyproject.toml",
    "setup.cfg",
    "requirements.txt",
    "Pipfile",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "composer.json",
    "Gemfile",
    "pubspec.yaml",
    "CMakeLists.txt",
    ".git",
}

# 纯缓存目录：无论是否在项目里，清掉都没风险
PURE_CACHE_NAMES = {
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".cache",
    ".parcel-cache",
    ".turbo",
    ".next",
    ".nuxt",
    ".svelte-kit",
    ".dart_tool",
    ".terraform",
}

# 构建产物目录：没有项目上下文时不自动勾选
BUILD_ARTIFACT_NAMES = {
    "node_modules",
    "target",
    "obj",
    "build",
    ".venv",
    "venv",
    "env",
    ".gradle",
}

# 包管理器缓存：优先调用官方清理命令，不直接删目录
PKG_CACHE_RULES = (
    {"id": "pkg.pip", "label": "pip 缓存", "command": "pip cache purge", "path": ""},
    {"id": "pkg.npm", "label": "npm 缓存", "command": "npm cache clean --force", "path": ""},
    {"id": "pkg.pnpm", "label": "pnpm store", "command": "pnpm store prune", "path": ""},
    {"id": "pkg.yarn", "label": "yarn 缓存", "command": "yarn cache clean", "path": ""},
    {"id": "pkg.cargo", "label": "Cargo 缓存", "command": "cargo cache -a", "path": ""},
    {
        "id": "pkg.gradle",
        "label": "Gradle 缓存",
        "command": "",
        "path": "%USERPROFILE%\\.gradle\\caches",
    },
    {
        "id": "pkg.uv",
        "label": "uv 缓存",
        "command": "",
        "path": "%LOCALAPPDATA%\\uv\\cache",
    },
    {"id": "pkg.go", "label": "Go 模块缓存", "command": "go clean -modcache", "path": ""},
)


def project_is_active(project_dir: Path, days: int = ACTIVE_DAYS) -> bool:
    """判断项目目录是否活跃。

    只看「源码侧」的修改时间：
      - 直接放在项目里的文件（package.json、src/main.py 等）
      - 源码子目录的 mtime（改文件内容不会刷新父目录 mtime，
        但子目录增删文件会）

    刻意不看项目目录自身的 mtime：新增或删除 __pycache__、node_modules
    都会刷新它，那会让废弃项目被误判为活跃。
    """
    threshold = time.time() - days * 86400

    try:
        with os.scandir(project_dir) as it:
            for entry in it:
                try:
                    if entry.name in NESTED_CONTAINERS:
                        continue
                    if entry.name in PURE_CACHE_NAMES:
                        continue
                    if entry.is_file(follow_symlinks=False):
                        if entry.stat(follow_symlinks=False).st_mtime > threshold:
                            return True
                    elif entry.is_dir(follow_symlinks=False):
                        if entry.stat(follow_symlinks=False).st_mtime > threshold:
                            return True
                except OSError:
                    continue
    except OSError:
        return False
    return False


def has_project_context(project_dir: Path) -> bool:
    """判断目录是否像一个真实项目（含标志文件）。"""
    try:
        with os.scandir(project_dir) as it:
            for entry in it:
                if entry.name in PROJECT_MARKERS:
                    return True
    except OSError:
        return False
    return False


def _candidate_dirs(
    root: Path, on_progress=None
) -> list[tuple[Path, DepPattern]]:
    """在给定根目录下找出所有匹配的依赖目录。"""
    names = {p.dir_name for p in DEP_PATTERNS}
    by_name = {p.dir_name: p for p in DEP_PATTERNS}
    found: list[tuple[Path, DepPattern]] = []
    root = Path(root)

    # 长路径前缀：Windows 上超过 260 字符的目录必须这样才能遍历到
    for dirpath, dirnames, _files in os.walk(long_path(root), topdown=True):
        dirpath = strip_long_prefix(dirpath)
        current = Path(dirpath)
        if on_progress is not None:
            on_progress(str(current))
        # 顶层剪枝：系统目录不进
        if current == root:
            dirnames[:] = [
                d for d in dirnames if str(root / d) not in SYSTEM_SCAN_SKIP
            ]
        # 先摘出命中的目录：命中后不再深入，避免嵌套构建产物重复统计
        matched = [d for d in dirnames if d in names]
        for name in matched:
            dirnames.remove(name)
            candidate = current / name
            if is_reparse_point(candidate):
                continue
            found.append((candidate, by_name[name]))
        # 其余目录剪枝：跳过 .git 与符号链接
        dirnames[:] = [
            d
            for d in dirnames
            if d != ".git" and not os.path.islink(os.path.join(dirpath, d))
        ]
    return found


def scan_dev_deps(
    roots: list[Path],
    *,
    active_days: int = ACTIVE_DAYS,
    max_workers: int = 4,
    include_pkgs: bool = True,
    on_progress=None,
) -> list[ScanItem]:
    """扫描开发者依赖。

    roots 为要扫描的目录（通常是各盘根目录或项目目录）。
    """
    candidates: list[tuple[Path, DepPattern]] = []
    for root in roots:
        if not Path(root).is_dir():
            continue
        candidates.extend(_candidate_dirs(Path(root), on_progress))

    def _build(entry: tuple[Path, DepPattern]) -> ScanItem | None:
        path, pattern = entry
        if on_progress is not None:
            on_progress(str(path))
        try:
            size = dir_size(path)
        except OSError:
            return None
        project = path.parent
        active = project_is_active(project, active_days)
        context = has_project_context(project)

        # 风险与默认勾选策略：
        #   活跃项目          -> 不勾选
        #   无项目上下文的构建产物 -> 需人工确认，不勾选
        #   纯缓存目录        -> 可放心清理，勾选
        risk = Risk.SAFE
        default_selected = True
        if active:
            risk = Risk.ACTIVE
            default_selected = False
        elif not context and pattern.dir_name not in PURE_CACHE_NAMES:
            risk = Risk.WARN
            default_selected = False

        return ScanItem(
            category=Category.DEV_DEPS,
            label=pattern.name,
            path=str(path),
            size_bytes=size,
            risk=risk,
            default_selected=default_selected,
            source=pattern.ecosystem,
            meta={
                "project": str(project),
                "active": active,
                "project_context": context,
            },
        )

    items: list[ScanItem] = []
    if candidates:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            for result in pool.map(_build, candidates):
                if result is not None:
                    items.append(result)

    if include_pkgs:
        items.extend(_scan_pkg_caches())

    items.sort(key=lambda i: i.size_bytes or 0, reverse=True)
    return items


def _scan_pkg_caches() -> list[ScanItem]:
    """包管理器缓存。优先给出官方清理命令，路径型则统计体积。"""
    from devclean.core.paths import expand_path

    items: list[ScanItem] = []
    for rule in PKG_CACHE_RULES:
        path = rule.get("path") or ""
        if path:
            resolved = expand_path(path)
            if not resolved.exists():
                continue
            size = dir_size(resolved)
            items.append(
                ScanItem(
                    category=Category.DEV_DEPS,
                    label=str(rule["label"]),
                    path=str(resolved),
                    size_bytes=size,
                    risk=Risk.SAFE,
                    default_selected=False,
                    source="pkg",
                    meta={"command": rule.get("command", "")},
                )
            )
        else:
            items.append(
                ScanItem(
                    category=Category.DEV_DEPS,
                    label=str(rule["label"]),
                    path=str(rule["command"]),
                    size_bytes=None,
                    risk=Risk.WARN,
                    default_selected=False,
                    source="pkg",
                    meta={"command": rule["command"], "is_command": True},
                )
            )
    return items
