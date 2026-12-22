"""扫描规则加载：内置 YAML + 用户目录覆盖合并。

合并语义：按 id 匹配。用户规则中同 id 的条目覆盖内置条目，
新 id 则追加。规则顺序：先按内置顺序，追加的新规则排在末尾。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from devclean.core.rules import builtin as builtin_mod

USER_RULES_DIRNAME = "rules.d"


def user_rules_dir() -> Path:
    """用户规则目录。Windows: %LOCALAPPDATA%/devclean/rules.d。"""
    import os

    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "devclean" / USER_RULES_DIRNAME
    return Path.home() / ".config" / "devclean" / USER_RULES_DIRNAME


def _load_yaml_file(path: Path) -> list[dict[str, Any]]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return []
    if not isinstance(data, dict):
        return []
    rules = data.get("rules")
    return [r for r in rules if isinstance(r, dict)] if isinstance(rules, list) else []


def load_rules(user_dir: Path | None = None) -> list[dict[str, Any]]:
    """加载全部规则（内置 + 用户覆盖）。"""
    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    for rule in builtin_mod.load_builtin():
        rid = str(rule.get("id", ""))
        if rid not in merged:
            order.append(rid)
        merged[rid] = rule

    directory = user_dir if user_dir is not None else user_rules_dir()
    if directory.is_dir():
        for file in sorted(directory.glob("*.yml")):
            for rule in _load_yaml_file(file):
                rid = str(rule.get("id", ""))
                if rid not in merged:
                    order.append(rid)
                merged[rid] = rule

    return [merged[rid] for rid in order]
