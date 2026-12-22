"""失效引用检测测试。"""

import os

from devclean.core.scanner import broken_refs


def test_find_invalid_path_entries(monkeypatch, tmp_path):
    good = tmp_path / "good"
    good.mkdir()
    missing = tmp_path / "missing"
    monkeypatch.setenv("PATH", str(good) + os.pathsep + str(missing))

    found = broken_refs.find_invalid_path_entries()
    assert len(found) == 1
    assert found[0].path == str(missing)


def test_broken_venv_detected(tmp_path):
    project = tmp_path / "proj"
    venv = project / ".venv"
    venv.mkdir(parents=True)

    found = broken_refs.find_broken_venvs([tmp_path])
    assert len(found) == 1
    assert found[0].path == str(venv)


def test_valid_venv_not_flagged(tmp_path):
    project = tmp_path / "proj"
    venv = project / ".venv"
    (venv / "Scripts").mkdir(parents=True)
    (venv / "Scripts" / "python.exe").write_text("")

    found = broken_refs.find_broken_venvs([tmp_path])
    assert found == []


def test_scan_broken_refs_returns_items(tmp_path):
    project = tmp_path / "proj"
    (project / ".venv").mkdir(parents=True)

    items = broken_refs.scan_broken_refs([tmp_path])
    assert any(i.label == "失效虚拟环境" for i in items)
    assert all(i.category.value == "broken_refs" for i in items)
