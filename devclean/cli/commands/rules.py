"""rules 子命令 + 用户规则目录管理。"""

from __future__ import annotations

import json

from devclean.cli.theme import console
from devclean.core.paths import user_rules_dir


def init_user_rules() -> None:
    """创建用户规则目录并放入示例文件。"""
    target = user_rules_dir()
    target.mkdir(parents=True, exist_ok=True)
    sample = target / "example.yml"
    if not sample.exists():
        sample.write_text(
            "# 用户自定义规则，会与内置规则合并；同 id 覆盖内置项\n"
            "rules: []\n",
            encoding="utf-8",
        )
    console.print("用户规则目录已就绪：" + str(target), style="success")


def run(json_output: bool = False) -> None:
    """查看当前扫描规则。"""
    from devclean.core.rules.loader import load_rules

    rules = load_rules()
    if json_output:
        console.print_json(json.dumps(rules, ensure_ascii=False, default=str))
        return

    console.print("内置规则 " + str(len(rules)) + " 条", style="group.title")
    console.print("用户规则目录：" + str(user_rules_dir()), style="muted")
    for rule in rules:
        console.print(
            "  " + str(rule.get("id", "")).ljust(24)
            + str(rule.get("label", "")),
            style="text",
        )
