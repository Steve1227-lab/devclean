"""清理引擎与撤销测试。"""

from pathlib import Path

from devclean.core.cleaner import Cleaner
from devclean.core.undo import undo_last


def _cleaner(tmp_path: Path) -> Cleaner:
    return Cleaner(base_dir=tmp_path / "devclean")


def test_delete_moves_to_managed_trash(tmp_path):
    target = tmp_path / "node_modules"
    target.mkdir()
    (target / "a.js").write_text("x")

    cleaner = _cleaner(tmp_path)
    ok, mode = cleaner.delete(target, size_bytes=1)
    assert ok
    assert mode == "managed_trash"
    assert not target.exists()
    assert cleaner.trash_usage() > 0


def test_audit_log_records_path(tmp_path):
    target = tmp_path / "node_modules"
    target.mkdir()
    cleaner = _cleaner(tmp_path)
    cleaner.delete(target, size_bytes=1)

    entries = cleaner.read_audit()
    assert len(entries) == 1
    assert entries[0].path == str(target)
    assert entries[0].extra.get("trash_path")


def test_undo_restores_file(tmp_path):
    target = tmp_path / "node_modules"
    target.mkdir()
    (target / "a.js").write_text("content")

    cleaner = _cleaner(tmp_path)
    cleaner.delete(target, size_bytes=7)
    assert not target.exists()

    result = undo_last(cleaner)
    assert result.restored == 1
    assert target.exists()
    assert (target / "a.js").read_text() == "content"


def test_undo_without_records(tmp_path):
    cleaner = _cleaner(tmp_path)
    result = undo_last(cleaner)
    assert result.restored == 0
    assert result.messages


def test_delete_rejects_dangerous_path(tmp_path):
    target = tmp_path / "important"
    target.mkdir()
    cleaner = _cleaner(tmp_path)
    ok, message = cleaner.delete(target, size_bytes=1)
    assert not ok
    assert "白名单" in message
    assert target.exists()


def test_trash_quota_blocks(tmp_path):
    target = tmp_path / "node_modules"
    target.mkdir()
    (target / "big.bin").write_bytes(b"x" * 100)
    cleaner = _cleaner(tmp_path)
    cleaner.trash_quota = 10
    ok, message = cleaner.delete(target, size_bytes=100)
    assert not ok
    assert "容量不足" in message
    assert target.exists()
