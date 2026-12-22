"""开发者依赖扫描器测试。"""

import os
import time

from devclean.core.scanner import dev_deps


def _make_project(base, name, marker=None, age_days=100):
    project = base / name
    project.mkdir(parents=True)
    if marker:
        (project / marker).write_text("{}")
        old = time.time() - age_days * 86400
        os.utime(project / marker, (old, old))
        os.utime(project, (old, old))
    return project


def test_finds_node_modules(tmp_path):
    project = _make_project(tmp_path, "proj", "package.json", age_days=100)
    modules = project / "node_modules"
    modules.mkdir()
    (modules / "big.js").write_bytes(b"x" * 500)

    items = dev_deps.scan_dev_deps([tmp_path])
    matched = [i for i in items if i.path == str(modules)]
    assert len(matched) == 1
    assert matched[0].size_bytes == 500


def test_old_project_is_selectable(tmp_path):
    project = _make_project(tmp_path, "old", "package.json", age_days=100)
    modules = project / "node_modules"
    modules.mkdir()

    items = dev_deps.scan_dev_deps([tmp_path])
    matched = [i for i in items if i.path == str(modules)][0]
    assert matched.risk.value != "active"
    assert matched.default_selected is True


def test_recent_project_is_active(tmp_path):
    project = _make_project(tmp_path, "fresh", "package.json", age_days=0)
    modules = project / "node_modules"
    modules.mkdir()

    items = dev_deps.scan_dev_deps([tmp_path])
    matched = [i for i in items if i.path == str(modules)][0]
    assert matched.risk.value == "active"
    assert matched.default_selected is False


def test_without_project_context_not_selected(tmp_path):
    project = tmp_path / "noproject"
    project.mkdir()
    modules = project / "node_modules"
    modules.mkdir()

    items = dev_deps.scan_dev_deps([tmp_path])
    matched = [i for i in items if i.path == str(modules)][0]
    assert matched.default_selected is False
    assert matched.meta["project_context"] is False


def test_pycache_is_pure_cache(tmp_path):
    project = _make_project(tmp_path, "pyproj", "setup.py", age_days=100)
    cache = project / "__pycache__"
    cache.mkdir()

    items = dev_deps.scan_dev_deps([tmp_path])
    matched = [i for i in items if i.path == str(cache)][0]
    assert matched.default_selected is True


def test_project_context_detected(tmp_path):
    project = _make_project(tmp_path, "ctx", "Cargo.toml", age_days=100)
    assert dev_deps.has_project_context(project) is True
    empty = tmp_path / "empty"
    empty.mkdir()
    assert dev_deps.has_project_context(empty) is False
