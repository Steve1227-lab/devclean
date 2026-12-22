"""清理执行层：受管回收站、审计日志、系统命令。

设计取舍
--------
规划要求「统一走 send2trash，进系统回收站而非永久删除」，同时要求
「devclean undo 恢复最近一次清理」。这两件事用 send2trash 无法同时
满足——send2trash 不保留原始路径映射，系统回收站也没有可编程的
还原接口。

因此本实现采用「受管回收站」为主：

  - 默认把目标移动到 %LOCALAPPDATA%\\devclean\\trash\\<会话号>\\
    下，同时在审计日志记录原始路径；
  - devclean undo 依据该记录把文件移回原位，实现真正的撤销；
  - 提供 --system-recycle-bin 开关切换到 send2trash（进系统回收站，
    不可用 undo 撤销）。

受管回收站有容量上限（默认 10 GB）。超限时不会静默永久删除，
而是要求二次确认。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from devclean.core.paths import app_dir, long_path
from devclean.core.safety import SafetyValidator

TRASH_DIRNAME = "trash"
AUDIT_FILENAME = "audit.jsonl"
DEFAULT_TRASH_QUOTA = 10 * 1024 ** 3

# 系统级清理命令定义：规则里的 type: command 会走到这里
SYSTEM_COMMANDS = {
    "flush_dns": {
        "label": "DNS 缓存",
        "argv": ["ipconfig", "/flushdns"],
        "requires_admin": True,
    },
    "disable_hibernation": {
        "label": "休眠文件",
        "argv": ["powercfg", "/h", "off"],
        "requires_admin": True,
    },
    "dism_start_component_cleanup": {
        "label": "组件存储",
        "argv": [
            "Dism",
            "/Online",
            "/Cleanup-Image",
            "/StartComponentCleanup",
        ],
        "requires_admin": True,
    },
    "clear_recycle_bin": {
        "label": "回收站",
        "argv": [
            "powershell",
            "-NoProfile",
            "-Command",
            "Clear-RecycleBin -Force -ErrorAction SilentlyContinue",
        ],
        "requires_admin": False,
    },
}


class TrashQuotaExceeded(Exception):
    """受管回收站容量不足。"""

    def __init__(self, used: int, quota: int):
        super().__init__("受管回收站容量不足")
        self.used = used
        self.quota = quota


@dataclass
class AuditEntry:
    """一条审计记录。"""

    timestamp: float
    session_id: str
    action: str
    path: str
    size_bytes: int = 0
    mode: str = "managed_trash"
    restored: bool = False
    extra: dict = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(
            {
                "timestamp": self.timestamp,
                "session_id": self.session_id,
                "action": self.action,
                "path": self.path,
                "size_bytes": self.size_bytes,
                "mode": self.mode,
                "restored": self.restored,
                **self.extra,
            },
            ensure_ascii=False,
        )

    @classmethod
    def from_json(cls, line: str) -> "AuditEntry":
        data = json.loads(line)
        known = {
            "timestamp",
            "session_id",
            "action",
            "path",
            "size_bytes",
            "mode",
            "restored",
        }
        extra = {k: v for k, v in data.items() if k not in known}
        return cls(
            timestamp=data.get("timestamp", 0),
            session_id=data.get("session_id", ""),
            action=data.get("action", ""),
            path=data.get("path", ""),
            size_bytes=data.get("size_bytes", 0),
            mode=data.get("mode", "managed_trash"),
            restored=data.get("restored", False),
            extra=extra,
        )


class Cleaner:
    """清理执行器。"""

    def __init__(
        self,
        validator: SafetyValidator | None = None,
        *,
        trash_quota: int = DEFAULT_TRASH_QUOTA,
        use_system_recycle_bin: bool = False,
        base_dir: Path | None = None,
    ) -> None:
        self.validator = validator or SafetyValidator()
        self.trash_quota = trash_quota
        self.use_system_recycle_bin = use_system_recycle_bin
        self.base_dir = base_dir or app_dir()
        self.session_id = uuid.uuid4().hex[:12]

    # --- 目录 -------------------------------------------------------------

    @property
    def trash_root(self) -> Path:
        return self.base_dir / TRASH_DIRNAME

    @property
    def session_trash(self) -> Path:
        return self.trash_root / self.session_id

    @property
    def audit_path(self) -> Path:
        return self.base_dir / AUDIT_FILENAME

    def trash_usage(self) -> int:
        """受管回收站当前占用。"""
        total = 0
        if not self.trash_root.is_dir():
            return 0
        for entry in self.trash_root.rglob("*"):
            try:
                if entry.is_file():
                    total += entry.stat().st_size
            except OSError:
                continue
        return total

    # --- 审计 -------------------------------------------------------------

    def _write_audit(self, entry: AuditEntry) -> None:
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)
        with self.audit_path.open("a", encoding="utf-8") as handle:
            handle.write(entry.to_json() + "\n")

    def read_audit(self) -> list[AuditEntry]:
        """读取全部审计记录。"""
        if not self.audit_path.exists():
            return []
        entries: list[AuditEntry] = []
        for line in self.audit_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(AuditEntry.from_json(line))
            except (json.JSONDecodeError, ValueError):
                continue
        return entries

    # --- 删除 -------------------------------------------------------------

    def delete(
        self,
        path: str | Path,
        *,
        size_bytes: int = 0,
        is_broken_ref: bool = False,
        permanent: bool = False,
        skip_validation: bool = False,
    ) -> tuple[bool, str]:
        """删除单个目标。返回 (是否成功, 说明)。

        permanent=True 时直接永久删除（受管回收站满或用户明确选择时）。
        """
        target = Path(path)

        if not skip_validation:
            decision = self.validator.check(
                target, size_bytes=size_bytes, is_broken_ref=is_broken_ref
            )
            if not decision.allowed:
                return False, decision.reason

        trash_path = ""
        try:
            if permanent:
                self._delete_permanently(target)
                mode = "permanent"
            elif self.use_system_recycle_bin:
                self._send_to_system_recycle_bin(target)
                mode = "system_recycle_bin"
            else:
                trash_path = self._move_to_managed_trash(target)
                mode = "managed_trash"
        except TrashQuotaExceeded as exc:
            return False, "受管回收站容量不足（%.1f/%.1f GB）" % (
                exc.used / 1024 ** 3,
                exc.quota / 1024 ** 3,
            )
        except OSError as exc:
            return False, "删除失败：" + str(exc)

        self._write_audit(
            AuditEntry(
                timestamp=time.time(),
                session_id=self.session_id,
                action="delete",
                path=str(target),
                size_bytes=size_bytes,
                mode=mode,
                extra={"trash_path": trash_path} if trash_path else {},
            )
        )
        return True, mode

    def _delete_permanently(self, target: Path) -> None:
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(long_path(target), ignore_errors=False)
        else:
            os.unlink(long_path(target))

    def _send_to_system_recycle_bin(self, target: Path) -> None:
        try:
            from send2trash import send2trash
        except ImportError as exc:  # pragma: no cover
            raise OSError("未安装 send2trash，无法使用系统回收站") from exc
        send2trash(str(target))

    def _move_to_managed_trash(self, target: Path) -> str:
        """移入受管回收站，返回回收站内路径。"""
        used = self.trash_usage()
        size = 0
        try:
            if target.is_dir() and not target.is_symlink():
                size = _tree_size(target)
            else:
                size = target.stat().st_size
        except OSError:
            size = 0

        if used + size > self.trash_quota:
            raise TrashQuotaExceeded(used, self.trash_quota)

        self.session_trash.mkdir(parents=True, exist_ok=True)
        destination = self.session_trash / uuid.uuid4().hex[:8] / target.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        # 长路径前缀：Windows 上路径超过 260 字符时 move 会失败
        shutil.move(long_path(target), long_path(destination))
        return str(destination)

    # --- 系统命令 ---------------------------------------------------------

    def run_system_command(self, name: str) -> tuple[bool, str]:
        """执行系统级清理命令。"""
        spec = SYSTEM_COMMANDS.get(name)
        if spec is None:
            return False, "未知系统命令：" + name
        try:
            proc = subprocess.run(
                spec["argv"],
                capture_output=True,
                text=True,
                timeout=1800,
            )
        except FileNotFoundError:
            return False, "命令不存在：" + spec["argv"][0]
        except subprocess.TimeoutExpired:
            return False, "命令执行超时"

        ok = proc.returncode == 0
        detail = (proc.stdout or proc.stderr or "").strip().splitlines()
        message = detail[-1] if detail else ("成功" if ok else "失败")

        self._write_audit(
            AuditEntry(
                timestamp=time.time(),
                session_id=self.session_id,
                action="system_command",
                path=spec["argv"][0],
                mode="system_command",
                extra={"command": name, "returncode": proc.returncode},
            )
        )
        return ok, message


def _tree_size(path: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(long_path(path)):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                continue
    return total
