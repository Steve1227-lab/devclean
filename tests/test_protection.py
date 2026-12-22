r"""用户目录保护策略的回归测试。

背景：v0.5.0 之前 "C:\Users" 被整棵树列为受保护目录，导致用户目录下的
Temp、CrashDumps、pip cache、node_modules、.venv 等全部在清理阶段被拒
（"拒绝删除受保护路径：C:\Users"）。现在改成只保护用户目录下的敏感子目录。
"""

from devclean.core.safety import (
    SafetyValidator,
    classify_failure,
    reject_label,
)


def _home(tmp_path, monkeypatch, name="steve"):
    home = tmp_path / "Users" / name
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("USERPROFILE", str(home))
    return home


def test_user_profile_node_modules_allowed(tmp_path, monkeypatch):
    """用户目录下的 node_modules 应该允许清理。"""
    home = _home(tmp_path, monkeypatch)
    target = home / "projects" / "a" / "node_modules"
    target.mkdir(parents=True)
    decision = SafetyValidator().check(target)
    assert decision.allowed, decision.reason


def test_user_profile_appdata_temp_allowed(tmp_path, monkeypatch):
    """%LOCALAPPDATA%\\Temp 在用户目录下，应该允许清理。"""
    home = _home(tmp_path, monkeypatch)
    target = home / "AppData" / "Local" / "Temp"
    target.mkdir(parents=True)
    assert SafetyValidator().check(target).allowed


def test_user_profile_venv_allowed(tmp_path, monkeypatch):
    home = _home(tmp_path, monkeypatch)
    target = home / "projects" / "a" / ".venv"
    target.mkdir(parents=True)
    assert SafetyValidator().check(target).allowed


def test_user_documents_still_protected(tmp_path, monkeypatch):
    """个人资料目录仍然不能删。"""
    home = _home(tmp_path, monkeypatch)
    target = home / "Documents" / "notes"
    target.mkdir(parents=True)
    decision = SafetyValidator().check(target)
    assert not decision.allowed
    assert decision.code == "PROTECTED_DIR"


def test_user_credentials_protected(tmp_path, monkeypatch):
    """凭据目录（.ssh 等）不能删。"""
    home = _home(tmp_path, monkeypatch)
    target = home / ".ssh"
    target.mkdir()
    decision = SafetyValidator().check(target)
    assert not decision.allowed
    assert decision.code == "PROTECTED_DIR"


def test_user_profile_root_rejected(tmp_path, monkeypatch):
    """用户目录根本身仍然拒绝。"""
    home = _home(tmp_path, monkeypatch)
    decision = SafetyValidator().check(home)
    assert not decision.allowed
    assert decision.code == "USER_ROOT"


def test_program_files_node_modules_protected(tmp_path):
    """全局 npm 包所在的 Program Files 仍然受保护。"""
    fake = tmp_path / "Program Files"
    victim = fake / "nodejs" / "node_modules"
    victim.mkdir(parents=True)
    validator = SafetyValidator(protected_dirs=(str(fake),))
    decision = validator.check(victim)
    assert not decision.allowed
    assert decision.code == "PROTECTED_DIR"


def test_classify_failure():
    assert classify_failure("位于受保护目录内：C:\\Program Files") == "受保护目录"
    assert (
        classify_failure("拒绝删除运行时安装目录：site-packages")
        == "运行时安装目录"
    )
    assert (
        classify_failure("路径不在清理白名单内：whatever")
        == "不在清理目标内"
    )
    assert (
        classify_failure("删除失败：[WinError 5] 拒绝访问")
        == "权限不足（需管理员）"
    )
    assert classify_failure("别的毛病") == "其他原因"


def test_reject_label():
    assert reject_label("PROTECTED_DIR") == "受保护"
    assert reject_label("NOT_ALLOWLISTED") == "非清理目标"
    assert reject_label("WHATEVER") == "不可清理"
