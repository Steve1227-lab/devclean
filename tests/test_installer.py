"""安装器与发布链路的回归测试。

这两个文件是用户直接接触的入口，改坏了会静默地坑人：
install.ps1 装错版本、或者把投毒的第三方包装到用户机器上。
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "install.ps1"
RELEASE_YML = ROOT / ".github" / "workflows" / "release.yml"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def test_install_script_is_plain_ascii():
    """PowerShell 5.1 按 ANSI 读无 BOM 的 .ps1，非 ASCII 会变乱码。"""
    raw = INSTALL.read_bytes()
    assert not raw.startswith(bytes([239, 187, 191])), "install.ps1 不应带 BOM"
    raw.decode("ascii")


def test_install_script_uses_crlf():
    raw = INSTALL.read_bytes()
    crlf = bytes([13, 10])
    assert crlf in raw, "Windows 上的 .ps1 用 CRLF 更稳"


def test_install_script_compares_versions():
    """装过的机器要按版本升级，而不是看到 devclean 就直接退出。"""
    text = _text(INSTALL)
    assert "Compare-Version" in text
    assert "Already up to date" in text
    assert "Get-InstalledVersion" in text
    assert "Already installed" not in text


def test_install_script_verifies_sha256():
    """下载的压缩包必须校验哈希，对不上就换源。"""
    text = _text(INSTALL)
    assert "Get-FileHash" in text
    assert "SHA256 mismatch" in text
    assert "sha256" in text


def test_install_script_has_multiple_download_sources():
    """github.com 连不上是常态，必须有多个源。"""
    text = _text(INSTALL)
    assert "function Get-DownloadSources" in text
    assert "raw.githubusercontent.com" in text
    assert "ghproxy.net" in text
    assert "curl.exe" in text


def test_install_script_only_trusts_its_own_install_dir():
    """PATH 上别人的 devclean 不能算作已安装。"""
    text = _text(INSTALL)
    body = text.split("function Get-InstalledVersion")[1].split("}")[0]
    assert "Get-Command devclean" not in body
    assert "$ExePath" in body


def test_install_script_warns_about_foreign_devclean():
    """PATH 上有另一个 devclean 要警告（PyPI 同名包是第三方）。"""
    text = _text(INSTALL)
    assert "another devclean on your PATH" in text
    assert "third party package" in text


def test_pypi_fallback_requires_explicit_confirmation():
    """PyPI 上的 devclean 是第三方恶意包，必须有二次确认。"""
    text = _text(INSTALL)
    assert "I-ACCEPT-THE-RISK" in text
    assert "not ours" in text.lower()
    assert "malicious" in text.lower()
    assert text.count("pipx install devclean") == 1
    body = text.split("function Install-ViaPyPI")[1]
    assert "Read-Host" in body
    assert body.index("Read-Host") < body.index("pipx install devclean")


def test_safe_source_fallback_exists():
    """除了危险的那条路，还得有一条安全的回退。"""
    text = _text(INSTALL)
    assert "function Install-FromSource" in text
    assert "archive/refs/heads/main.zip" in text
    assert (
        text.index("function Install-FromRelease")
        < text.index("function Install-FromSource")
        < text.index("function Install-ViaPyPI")
    )
    main = text.split("# --- main ---")[-1]
    assert (
        main.index("Install-FromRelease")
        < main.index("Install-FromSource")
        < main.index("Install-ViaPyPI")
    )


def test_release_workflow_publishes_checksum():
    """CI 要生成并上传 .sha256，否则安装器没东西可校验。"""
    text = _text(RELEASE_YML)
    assert "Get-FileHash" in text
    assert ".sha256" in text
    assert "Out-File" in text


def test_install_script_never_exits_the_shell():
    """exit 会直接关掉用户的 PowerShell 窗口（irm | iex 场景下必闪退）。"""
    text = _text(INSTALL)
    assert "exit 0" not in text
    assert "exit 1" not in text


def test_install_script_enables_tls12():
    """PS 5.1 默认协商 TLS 1.0，GitHub API 会直接失败。"""
    text = _text(INSTALL)
    assert "SecurityProtocol" in text
    assert "Tls12" in text


def test_install_script_survives_api_outage():
    """主路径不依赖 api.github.com：靠 releases/latest 的重定向拿版本。"""
    text = _text(INSTALL)
    assert "function Get-LatestTag" in text
    assert "/releases/tag/" in text
    assert "releases/download" in text
    # API 只能作为次要路径出现一次
    assert text.count("Invoke-RestMethod") == 1


def test_install_script_traps_unexpected_errors():
    """脚本模式下出错不能闪退，要把错误留在窗口里。"""
    text = _text(INSTALL)
    assert "trap {" in text
    assert "Wait-ForEnter" in text
