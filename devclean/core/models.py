"""跨层共享的数据模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Category(str, Enum):
    """清理目标分类。"""

    SYSTEM = "system"
    DEV_DEPS = "dev_deps"
    BROKEN_REFS = "broken_refs"


class Risk(str, Enum):
    """条目风险等级。"""

    SAFE = "safe"
    WARN = "warn"
    DANGER = "danger"
    ACTIVE = "active"


@dataclass
class ScanItem:
    """一条可清理项。

    size_bytes 为 None 表示体积未知（例如失效引用类条目）。
    """

    category: Category
    label: str
    path: str
    size_bytes: int | None = None
    risk: Risk = Risk.SAFE
    default_selected: bool = False
    detail: str | None = None
    source: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> str:
        """稳定唯一键，用于缓存与审计去重。"""
        return self.category.value + ":" + self.path
