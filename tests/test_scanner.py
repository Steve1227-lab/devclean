"""系统垃圾扫描器测试。

用临时目录模拟 %LOCALAPPDATA% 等环境变量，验证规则匹配与体积统计。
"""

import os

from devclean.core.scanner import system as system_mod


def _make_localappdata(tmp_path, monkeypatch):
    local = tmp_path / "LocalAppData"
    local.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    return local


def test_scan_finds_user_temp(tmp_path, monkeypatch):
    local = _make_localappdata(tmp_path, monkeypatch)
    temp = local / "Temp"
    temp.mkdir()
    (temp / "a.bin").write_bytes(b"x" * 1000)
    (temp / "b.bin").write_bytes(b"y" * 500)

    items = system_mod.scan_system_junk()

    matched = [i for i in items if i.source == "sys.user_temp"]
    assert len(matched) == 1
    item = matched[0]
    assert item.path == str(temp)
    assert item.size_bytes == 1500
    assert item.default_selected is True
    assert item.risk.value == "safe"


def test_scan_skips_missing_paths(tmp_path, monkeypatch):
    _make_localappdata(tmp_path, monkeypatch)
    items = system_mod.scan_system_junk()
    assert all(i.path for i in items)
    assert not any("CrashDumps" in i.path for i in items)


def test_scan_filters_by_root(tmp_path, monkeypatch):
    local = _make_localappdata(tmp_path, monkeypatch)
    temp = local / "Temp"
    temp.mkdir()
    (temp / "a.bin").write_bytes(b"x" * 10)

    items = system_mod.scan_system_junk(path=str(local))
    assert any(i.source == "sys.user_temp" for i in items)

    items = system_mod.scan_system_junk(path=str(tmp_path / "nonexistent"))
    assert items == []


def test_dir_size_counts_files(tmp_path):
    d = tmp_path / "d"
    (d / "sub").mkdir(parents=True)
    (d / "a.bin").write_bytes(b"x" * 100)
    (d / "sub" / "b.bin").write_bytes(b"y" * 20)
    assert system_mod.dir_size(d) == 120
