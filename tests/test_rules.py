"""规则加载与合并测试。"""

from pathlib import Path

from devclean.core.rules.loader import load_rules


def test_builtin_rules_load():
    rules = load_rules(user_dir=Path("/nonexistent"))
    assert len(rules) > 0
    ids = [r["id"] for r in rules]
    assert len(ids) == len(set(ids)), "规则 id 必须唯一"
    assert "sys.user_temp" in ids


def test_user_rule_overrides_builtin(tmp_path):
    (tmp_path / "override.yml").write_text(
        "rules:\n"
        "  - id: sys.user_temp\n"
        "    label: 自定义临时文件\n"
        "    category: system\n"
        "    type: path\n"
        "    path: '%TEMP%'\n"
        "    risk: danger\n"
        "    default_selected: false\n",
        encoding="utf-8",
    )
    rules = load_rules(user_dir=tmp_path)
    target = next(r for r in rules if r["id"] == "sys.user_temp")
    assert target["label"] == "自定义临时文件"
    assert target["risk"] == "danger"
    assert target["default_selected"] is False


def test_user_rule_appends_new_id(tmp_path):
    (tmp_path / "extra.yml").write_text(
        "rules:\n"
        "  - id: my.custom\n"
        "    label: 自定义项\n"
        "    category: system\n"
        "    type: path\n"
        "    path: 'C:\\\\temp'\n",
        encoding="utf-8",
    )
    rules = load_rules(user_dir=tmp_path)
    assert "my.custom" in [r["id"] for r in rules]
