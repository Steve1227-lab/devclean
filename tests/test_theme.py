"""主题层测试。"""

from devclean.cli.theme import human_size, risk_style, size_style


def test_human_size():
    assert human_size(0) == "0 B"
    assert human_size(512) == "512 B"
    assert human_size(1024) == "1.0 KB"
    assert human_size(1024 * 1024) == "1.0 MB"
    assert human_size(1024 ** 3) == "1.0 GB"
    assert human_size(1024 ** 4) == "1.0 TB"


def test_size_style_thresholds():
    assert size_style(50 * 1024 ** 2) == "size.small"
    assert size_style(200 * 1024 ** 2) == "size.medium"
    assert size_style(2 * 1024 ** 3) == "size.large"


def test_risk_style():
    assert risk_style("safe") == "risk.safe"
    assert risk_style("danger") == "risk.danger"
    assert risk_style("active") == "risk.warn"
    assert risk_style("unknown") == "muted"
