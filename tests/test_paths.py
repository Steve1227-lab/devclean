"""路径工具测试。"""

import os
from pathlib import Path

from devclean.core.paths import expand_path, expand_vars, norm


def test_expand_percent_var(monkeypatch):
    monkeypatch.setenv("DEVCLEAN_TEST_ROOT", "/tmp/abc")
    assert expand_vars("%DEVCLEAN_TEST_ROOT%\\Temp") == "/tmp/abc\\Temp"


def test_expand_missing_var_keeps_original():
    assert expand_vars("%DEVCLEAN_NOT_SET_XYZ%\\Temp") == "%DEVCLEAN_NOT_SET_XYZ%\\Temp"


def test_expand_path_returns_path(monkeypatch):
    monkeypatch.setenv("DEVCLEAN_TEST_ROOT", "/tmp/xyz")
    # Windows 上 Path 会把 / 规范成 \，所以按 Path 的结果比较
    assert str(expand_path("%DEVCLEAN_TEST_ROOT%")) == str(Path("/tmp/xyz"))


def test_norm_makes_absolute():
    assert os.path.isabs(norm("relative/path"))
