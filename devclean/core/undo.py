"""撤销最近一次清理。

依据审计日志中的 session_id 与 trash_path 映射，把受管回收站里的内容
移回原位。系统回收站（send2trash）模式下的清理无法程序化还原，
会明确告知用户。
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from devclean.core.cleaner import AuditEntry, Cleaner
from devclean.core.paths import long_path


@dataclass
class UndoResult:
    restored: int = 0
    failed: int = 0
    skipped: int = 0
    messages: list[str] = None

    def __post_init__(self) -> None:
        if self.messages is None:
            self.messages = []

    @property
    def ok(self) -> bool:
        return self.failed == 0 and self.restored > 0


def _last_deletable_session(entries: list[AuditEntry]) -> str | None:
    """找出最近一个包含受管回收站删除的会话。"""
    for entry in reversed(entries):
        if entry.action == "delete" and entry.mode == "managed_trash":
            return entry.session_id
    return None


def undo_last(cleaner: Cleaner) -> UndoResult:
    """撤销最近一次可撤销的清理。"""
    result = UndoResult()
    entries = cleaner.read_audit()
    if not entries:
        result.messages.append("没有可撤销的清理记录。")
        return result

    session_id = _last_deletable_session(entries)
    if session_id is None:
        result.messages.append(
            "最近一次清理未使用受管回收站（系统回收站模式），无法自动撤销。"
        )
        return result

    targets = [
        e
        for e in entries
        if e.session_id == session_id
        and e.action == "delete"
        and e.mode == "managed_trash"
        and not e.restored
        and e.extra.get("trash_path")
    ]
    if not targets:
        result.messages.append("最近一次清理已经撤销过了。")
        return result

    for entry in targets:
        trash_path = Path(entry.extra["trash_path"])
        original = Path(entry.path)
        if not trash_path.exists():
            result.skipped += 1
            result.messages.append("回收站中已不存在：" + str(trash_path))
            continue
        try:
            original.parent.mkdir(parents=True, exist_ok=True)
            if original.exists():
                result.skipped += 1
                result.messages.append("原路径已被占用，跳过：" + str(original))
                continue
            shutil.move(long_path(trash_path), long_path(original))
            entry.restored = True
            result.restored += 1
        except OSError as exc:
            result.failed += 1
            result.messages.append("恢复失败：" + str(original) + "（" + str(exc) + "）")

    if result.restored:
        # 回收站内容被搬走了，占用统计要重新算，
        # 否则后面 quota 判断会一直按旧数字算，偏保守。
        cleaner._trash_used = None
        cleaner._write_audit(
            AuditEntry(
                timestamp=0.0,
                session_id=session_id,
                action="undo",
                path="",
                mode="managed_trash",
                extra={"restored": result.restored, "failed": result.failed},
            )
        )
        # 同步把审计记录里的 restored 标记写回文件
        _persist_flags(cleaner, entries)

    return result


def _persist_flags(cleaner: Cleaner, entries: list[AuditEntry]) -> None:
    """把 restored 标记写回审计日志。"""
    try:
        cleaner.audit_path.parent.mkdir(parents=True, exist_ok=True)
        with cleaner.audit_path.open("w", encoding="utf-8") as handle:
            for entry in entries:
                handle.write(entry.to_json() + "\n")
    except OSError:
        pass
