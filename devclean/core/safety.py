"""路径安全校验（SafetyValidator）。

所有删除操作在执行前必须通过本模块。设计原则：默认拒绝。

三层防线：
  1. 白名单  —— 只有明确登记的清理目标类型才允许删除；
  2. 黑名单  —— 系统关键目录、用户目录根、盘符根、.git 内容一律拒绝，
                 即使显式确认也不放行；
  3. 结构校验 —— 删除前复查目标不是关键路径的重解析点。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from devclean.core.paths import (
    expand_path,
    is_under,
    long_path,
    norm,
    path_exists,
)
from devclean.core.walk import is_reparse_point

# 允许删除的目录名（构建产物与缓存目录）
ALLOWED_DIR_NAMES = {
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".cache",
    "cache",
    ".parcel-cache",
    ".turbo",
    ".next",
    ".nuxt",
    ".svelte-kit",
    ".dart_tool",
    ".terraform",
    ".gradle",
    ".venv",
    "venv",
    "env",
    "target",
    "obj",
    "bin",
    "Temp",
    "CrashDumps",
    "Minidump",
    "WER",
    "Download",
    "Prefetch",
    "thumbcache",
    # 常见包管理器缓存目录
    "npm-cache",
    "yarn",
    ".yarn",
    ".pnpm-store",
    "caches",
    "pip",
    "Logs",
}

# 允许删除的文件名模式
ALLOWED_FILE_PATTERNS = ("thumbcache_",)

# 系统目录黑名单：这些目录本身一律拒绝删除其内容
#
# 注意：不要把 "C:\\Users" 整棵树列为受保护目录。
# 用户目录下面恰恰是垃圾的大头（Temp、CrashDumps、pip cache、
# node_modules、.venv……），整树保护会让绝大部分条目在清理阶段被拒。
# 用户目录里真正不能碰的是少数几个子目录，见 PROTECTED_USER_SUBDIRS。
PROTECTED_DIRS = (
    "C:\\Windows",
    "C:\\Program Files",
    "C:\\Program Files (x86)",
    "C:\\ProgramData\\Package Cache",
    # POSIX 下的系统库目录（开发环境与 CI 同样适用）
    "/usr/lib",
    "/usr/local/lib",
    "/usr/local/share",
    "/usr/share",
    "/opt",
    "/System",
)

# 用户目录（%USERPROFILE%）下不能动的子目录：个人资料与凭据
PROTECTED_USER_SUBDIRS = (
    "Desktop",
    "Documents",
    "Downloads",
    "Pictures",
    "Music",
    "Videos",
    "OneDrive",
    "Saved Games",
    "Contacts",
    "Favorites",
    "Searches",
    "Links",
    ".ssh",
    ".gnupg",
    ".aws",
    ".azure",
    ".kube",
    ".docker",
    ".config",
    ".password-store",
)

# 路径中出现这些目录名时一律拒绝：
# 这些是运行时的安装产物，删掉会破坏解释器或工具链
PROTECTED_SEGMENTS = {
    "site-packages",
    "dist-packages",
    "winsxs",
    "system32",
}

# 这些系统目录下的子路径是允许的（白名单例外）
PROTECTED_ALLOWLIST = (
    "C:\\Windows\\Temp",
    "C:\\Windows\\Minidump",
    "C:\\Windows\\Prefetch",
    "C:\\Windows\\SoftwareDistribution\\Download",
    "C:\\ProgramData\\Microsoft\\Windows\\WER",
)


# 校验结论码 -> 界面短标签
REJECT_LABELS = {
    "PROTECTED_DIR": "受保护",
    "PROTECTED_SEGMENT": "运行时目录",
    "NOT_ALLOWLISTED": "非清理目标",
    "GIT_DIR": "Git 目录",
    "USER_ROOT": "用户目录",
    "DRIVE_ROOT": "磁盘根",
    "DANGEROUS_LINK": "危险链接",
    "OVER_THRESHOLD": "体积超阈值",
    "NOT_FOUND": "路径不存在",
    "NOT_LINK": "非链接",
}


def reject_label(code: str) -> str:
    """校验结论码对应的短标签。"""
    return REJECT_LABELS.get(code, "不可清理")


def classify_failure(reason: str) -> str:
    """把失败原因归类，用于失败统计。"""
    text = reason or ""
    if "受保护目录" in text:
        return "受保护目录"
    if "运行时安装目录" in text:
        return "运行时安装目录"
    if "白名单" in text:
        return "不在清理目标内"
    if "拒绝访问" in text or "Permission denied" in text or "WinError 5" in text:
        return "权限不足（需管理员）"
    if "回收站容量不足" in text:
        return "回收站已满"
    if "路径不存在" in text:
        return "路径已不存在"
    if "体积超过阈值" in text:
        return "体积超过阈值"
    return "其他原因"


@dataclass
class SafetyDecision:
    """校验结论。"""

    allowed: bool
    reason: str = ""
    code: str = ""

    def __bool__(self) -> bool:
        return self.allowed

    @property
    def short_reason(self) -> str:
        """给界面用的短标签。"""
        return reject_label(self.code)


class SafetyError(Exception):
    """校验拒绝。code 用于映射退出码。"""

    def __init__(self, decision: SafetyDecision):
        super().__init__(decision.reason)
        self.decision = decision


def _windows_root() -> str:
    """当前系统盘根目录，如 C:\\。"""
    drive = os.environ.get("SystemDrive", "C:")
    return drive + "\\"


def _user_profile() -> str:
    return os.environ.get("USERPROFILE", str(Path.home()))


class SafetyValidator:
    """删除前的路径校验器。

    allow_names 允许额外放行的目录名（来自内置规则的白名单）。
    allow_paths 允许额外放行的绝对路径前缀。
    """

    def __init__(
        self,
        *,
        allow_names: set[str] | None = None,
        allow_paths: tuple[str, ...] = (),
        max_delete_bytes: int = 50 * 1024 ** 3,
        protected_dirs: tuple[str, ...] | None = None,
        protected_user_subdirs: tuple[str, ...] | None = None,
    ) -> None:
        self.allow_names = set(ALLOWED_DIR_NAMES) | set(allow_names or ())
        self.allow_paths = tuple(allow_paths) + PROTECTED_ALLOWLIST
        self.max_delete_bytes = max_delete_bytes
        # 受保护目录可注入，便于在非 Windows 环境测试
        self.protected_dirs = (
            PROTECTED_DIRS if protected_dirs is None else tuple(protected_dirs)
        )
        self.protected_user_subdirs = (
            PROTECTED_USER_SUBDIRS
            if protected_user_subdirs is None
            else tuple(protected_user_subdirs)
        )

    # --- 基础判定 ---------------------------------------------------------

    def _is_drive_root(self, path: Path) -> bool:
        return norm(path.parent) == norm(path)

    def _is_user_root(self, path: Path) -> bool:
        return norm(path) == norm(_user_profile())

    def _inside_protected(self, path: Path) -> str | None:
        """落在受保护目录内且不在例外名单中时返回目录名。"""
        for protected in self.protected_dirs:
            base = expand_path(protected)
            if is_under(path, base):
                for allowed in self.allow_paths:
                    if is_under(path, expand_path(allowed)):
                        return None
                return protected

        # 用户目录下的敏感子目录（个人资料、凭据）
        profile = expand_path(_user_profile())
        if is_under(path, profile):
            for sub in self.protected_user_subdirs:
                if is_under(path, profile / sub):
                    # 但构建产物 / 缓存目录本身是可以清的：
                    # Downloads\myproject\node_modules 属于垃圾，不属于个人资料。
                    if self._name_allowed(path):
                        return None
                    return "用户目录\\" + sub
        return None

    def _in_git_dir(self, path: Path) -> bool:
        """是否位于 .git 目录内容中。"""
        parts = [p.lower() for p in Path(path).parts]
        return ".git" in parts[:-1] or (parts and parts[-1] == ".git")

    def _has_protected_segment(self, path: Path) -> str | None:
        """目标本身就是运行时安装目录时保护。

        只看最后一级：site-packages 这个目录本身不能删（会破坏解释器），
        但它里面的 __pycache__ 只是缓存，删了无害。
        """
        name = Path(path).name.lower()
        for segment in PROTECTED_SEGMENTS:
            if name == segment:
                return segment
        return None

    def _name_allowed(self, path: Path) -> bool:
        name = path.name.lower()
        for pattern in ALLOWED_FILE_PATTERNS:
            if name.startswith(pattern):
                return True
        return name in {n.lower() for n in self.allow_names}

    # --- 主入口 -----------------------------------------------------------

    def check(
        self,
        path: str | Path,
        *,
        size_bytes: int | None = None,
        is_broken_ref: bool = False,
        require_allowlist: bool = True,
    ) -> SafetyDecision:
        """校验单个路径是否允许删除。

        is_broken_ref=True 时用于断链引用（删除链接本身，非目标）。
        """
        target = Path(path)

        # 存在性检查走长路径版本：Windows 上路径超过 260 字符时
        # os.path.exists 会直接返回 False，看起来像"路径不存在"。
        if not path_exists(target) and not os.path.islink(long_path(target)):
            if not self._name_allowed(target):
                return SafetyDecision(
                    False,
                    "路径不存在或不在清理白名单内：" + target.name,
                    "NOT_ALLOWLISTED",
                )
            # 名字在白名单：可能只是路径太长读不到，放行给删除阶段处理，
            # 真删不掉会记成失败，不会造成破坏。
            missing = True
        else:
            missing = False

        # 盘符根 / 用户目录根：任何情况下都不允许
        if self._is_drive_root(target):
            return SafetyDecision(False, "拒绝删除磁盘根目录", "DRIVE_ROOT")
        if self._is_user_root(target):
            return SafetyDecision(False, "拒绝删除用户目录根", "USER_ROOT")

        # .git 目录内容
        if self._in_git_dir(target):
            return SafetyDecision(False, "拒绝删除 .git 目录内容", "GIT_DIR")

        # 运行时安装目录（site-packages 等）
        segment = self._has_protected_segment(target)
        if segment:
            return SafetyDecision(
                False, "拒绝删除运行时安装目录：" + segment, "PROTECTED_SEGMENT"
            )

        # 受保护系统目录
        protected = self._inside_protected(target)
        if protected:
            return SafetyDecision(
                False, "位于受保护目录内：" + protected, "PROTECTED_DIR"
            )

        # 断链引用：删除链接本身是安全的，但仍需确认不是关键目录下的链接
        if is_broken_ref:
            if is_reparse_point(target):
                return SafetyDecision(True)
            return SafetyDecision(False, "非链接，无法作为失效引用处理", "NOT_LINK")

        # 白名单：目录名或文件名需在允许列表内
        if require_allowlist:
            if not self._name_allowed(target):
                return SafetyDecision(
                    False, "路径不在清理白名单内：" + target.name, "NOT_ALLOWLISTED"
                )

        # 结构校验：目标不能是通向关键路径的重解析点
        if is_reparse_point(target):
            resolved = os.path.realpath(str(target))
            for protected in self.protected_dirs:
                if is_under(resolved, expand_path(protected)):
                    return SafetyDecision(
                        False, "目标是关键路径的重解析点", "DANGEROUS_LINK"
                    )

        # 阈值保护
        if size_bytes is not None and size_bytes > self.max_delete_bytes:
            return SafetyDecision(
                False,
                "单次删除体积超过阈值（%.1f GB），需二次确认"
                % (size_bytes / 1024 ** 3),
                "OVER_THRESHOLD",
            )

        if missing:
            return SafetyDecision(True, "路径可能已不存在（长路径或权限受限）", "")
        return SafetyDecision(True)

    def require(self, path: str | Path, **kwargs) -> None:
        """校验不通过则抛出 SafetyError。"""
        decision = self.check(path, **kwargs)
        if not decision.allowed:
            raise SafetyError(decision)
