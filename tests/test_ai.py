"""弱 AI 模块测试。"""

from devclean.core.ai import apply_intent, explain, parse_intent, score
from devclean.core.models import Category, Risk, ScanItem


def _items():
    return [
        ScanItem(Category.SYSTEM, "用户临时文件", r"C:\\Temp", 500 * 1024 ** 2, Risk.SAFE, True),
        ScanItem(Category.DEV_DEPS, "node_modules", r"D:\\a\\node_modules", 2 * 1024 ** 3, Risk.SAFE, True),
        ScanItem(Category.DEV_DEPS, "target", r"D:\\b\\target", 3 * 1024 ** 3, Risk.ACTIVE, False),
    ]


def test_parse_category_intent():
    intent = parse_intent("只清理临时文件")
    assert Category.SYSTEM in intent.categories


def test_parse_label_intent():
    intent = parse_intent("删掉 node_modules")
    assert "node_modules" in intent.labels


def test_parse_exclude_active():
    intent = parse_intent("别动我正在用的项目")
    assert intent.exclude_active


def test_parse_size_threshold():
    intent = parse_intent("清理大于 500MB 的")
    assert intent.min_size_mb == 500


def test_apply_intent_filters():
    intent = parse_intent("只清理临时文件")
    result = apply_intent(_items(), intent)
    assert len(result) == 1
    assert result[0].label == "用户临时文件"


def test_apply_intent_excludes_active():
    intent = parse_intent("排除活跃项目")
    result = apply_intent(_items(), intent)
    assert all(i.risk != Risk.ACTIVE for i in result)


def test_apply_intent_sorts_by_size():
    intent = parse_intent("从大到小")
    result = apply_intent(_items(), intent)
    sizes = [i.size_bytes or 0 for i in result]
    assert sizes == sorted(sizes, reverse=True)


def test_score_prefers_safe_large():
    items = _items()
    assert score(items[1]) > score(items[2])


def test_explain_returns_text():
    for item in _items():
        assert explain(item)
