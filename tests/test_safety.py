"""SafetyValidator 测试。"""

from pathlib import Path

from devclean.core.safety import SafetyError, SafetyValidator


def test_rejects_drive_root(tmp_path):
    validator = SafetyValidator()
    decision = validator.check(tmp_path)
    assert not decision.allowed


def test_rejects_non_allowlisted_name(tmp_path):
    target = tmp_path / "important"
    target.mkdir()
    decision = SafetyValidator().check(target)
    assert not decision.allowed
    assert decision.code == "NOT_ALLOWLISTED"


def test_allows_known_cache_name(tmp_path):
    target = tmp_path / "node_modules"
    target.mkdir()
    assert SafetyValidator().check(target).allowed


def test_rejects_git_dir(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    inner = git / "objects"
    inner.mkdir()
    decision = SafetyValidator().check(inner)
    assert not decision.allowed
    assert decision.code == "GIT_DIR"


def test_over_threshold_rejected(tmp_path):
    target = tmp_path / "node_modules"
    target.mkdir()
    validator = SafetyValidator(max_delete_bytes=10)
    decision = validator.check(target, size_bytes=1000)
    assert not decision.allowed
    assert decision.code == "OVER_THRESHOLD"


def test_broken_ref_requires_link(tmp_path):
    target = tmp_path / "node_modules"
    target.mkdir()
    decision = SafetyValidator().check(target, is_broken_ref=True)
    assert not decision.allowed
    assert decision.code == "NOT_LINK"


def test_require_raises(tmp_path):
    target = tmp_path / "important"
    target.mkdir()
    try:
        SafetyValidator().require(target)
    except SafetyError as exc:
        assert exc.decision.code == "NOT_ALLOWLISTED"
    else:
        raise AssertionError("应当抛出 SafetyError")


def test_protected_system_dir_rejected(tmp_path):
    fake = tmp_path / "Windows"
    fake.mkdir()
    victim = fake / "SystemCore"
    victim.mkdir()
    validator = SafetyValidator(protected_dirs=(str(fake),))
    decision = validator.check(victim)
    assert not decision.allowed
    assert decision.code == "PROTECTED_DIR"


def test_protected_segment_rejected(tmp_path):
    """运行时安装目录本身（site-packages 等）一律拒绝。"""
    site = tmp_path / "site-packages"
    site.mkdir()
    decision = SafetyValidator().check(site)
    assert not decision.allowed
    assert decision.code == "PROTECTED_SEGMENT"


def test_cache_inside_site_packages_allowed(tmp_path):
    """site-packages 里面的缓存目录（__pycache__）只是缓存，删了无害。"""
    site = tmp_path / "site-packages"
    site.mkdir()
    cache = site / "somepkg" / "__pycache__"
    cache.mkdir(parents=True)
    decision = SafetyValidator().check(cache)
    assert decision.allowed, decision.reason


def test_package_inside_site_packages_rejected(tmp_path):
    """site-packages 里的包目录不在白名单，仍然拒绝。"""
    site = tmp_path / "site-packages"
    site.mkdir()
    pkg = site / "somepkg"
    pkg.mkdir()
    decision = SafetyValidator().check(pkg)
    assert not decision.allowed
    assert decision.code == "NOT_ALLOWLISTED"


def test_posix_library_dir_rejected(tmp_path):
    """/usr/local/lib 下的 node_modules 不允许删。"""
    victim = Path("/usr/local/lib/node_modules")
    decision = SafetyValidator().check(victim)
    assert not decision.allowed
    assert decision.code in ("PROTECTED_DIR", "PROTECTED_SEGMENT")


def test_protected_allowlist_exception(tmp_path):
    fake = tmp_path / "Windows"
    fake.mkdir()
    allowed = fake / "Temp"
    allowed.mkdir()
    validator = SafetyValidator(
        protected_dirs=(str(fake),),
        allow_paths=(str(allowed),),
    )
    assert validator.check(allowed).allowed
