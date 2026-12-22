"""内置规则加载。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

BUILTIN_RULES_FILE = Path(__file__).with_name("builtin.yml")


def load_builtin() -> list[dict[str, Any]]:
    """读取随包分发的内置规则。"""
    try:
        data = yaml.safe_load(BUILTIN_RULES_FILE.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return []
    if not isinstance(data, dict):
        return []
    rules = data.get("rules")
    return [r for r in rules if isinstance(r, dict)] if isinstance(rules, list) else []
