"""扫描结果缓存。

二次扫描可复用上次的体积统计，避免重复遍历大目录。
缓存键为路径，值为体积与扫描时间戳；条目消失或超过 TTL 时失效。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from devclean.core.paths import app_dir

CACHE_FILENAME = "cache.json"
DEFAULT_TTL = 24 * 3600


class ScanCache:
    """扫描结果缓存。"""

    def __init__(self, path: Path | None = None, ttl: int = DEFAULT_TTL) -> None:
        self.path = path or (app_dir() / CACHE_FILENAME)
        self.ttl = ttl
        self._data: dict[str, dict] = {}
        self._loaded = False

    def load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if not self.path.exists():
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if isinstance(payload, dict) and isinstance(payload.get("entries"), dict):
            self._data = payload["entries"]

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(
                    {"version": 1, "updated_at": time.time(), "entries": self._data},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        except OSError:
            pass

    def get_size(self, path: str | Path) -> int | None:
        """取缓存的体积，缺失或过期返回 None。"""
        self.load()
        entry = self._data.get(str(path))
        if not entry:
            return None
        if time.time() - float(entry.get("at", 0)) > self.ttl:
            return None
        size = entry.get("size")
        return int(size) if isinstance(size, int) else None

    def set_size(self, path: str | Path, size: int) -> None:
        self.load()
        self._data[str(path)] = {"size": int(size), "at": time.time()}

    def clear(self) -> None:
        self._loaded = True
        self._data = {}
        try:
            if self.path.exists():
                self.path.unlink()
        except OSError:
            pass
