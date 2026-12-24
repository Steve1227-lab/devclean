"""安装器与发布链路的回归测试。

这两个文件是用户直接接触的入口，改坏了会静默地坑人：
install.ps1 装错版本、或者把投毒的第三方包装到用户机器上。
"""

from pathlib import Path

import pytest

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


def test_install_script_is_curl_only():
    """入口和内部全部走 curl.exe。

    PowerShell 5.1 的 irm/Invoke-WebRequest 走 .NET Framework，默认不启用
    TLS 1.2，HTTPS 请求在脚本拿到之前就失败了。curl.exe 用系统 TLS 栈，
    Windows 10 1803 起自带，所以整条链路都不该再出现 PowerShell 的
    HTTP 客户端，也就不需要任何 SecurityProtocol 前缀。
    """
    text = _text(INSTALL)
    assert "Invoke-WebRequest" not in text
    assert "Invoke-RestMethod" not in text
    # 注释里可以解释历史原因，但代码里不能再有 TLS 前缀
    assert "[Net.ServicePointManager]" not in text
    assert "SecurityProtocol =" not in text
    assert "curl.exe" in text
    # 入口命令必须是 curl.exe 管道进 iex
    assert "curl.exe -sSL https://raw.githubusercontent.com" in text
    assert "| iex" in text


def test_install_script_survives_api_outage():
    """主路径不依赖 api.github.com：先问 raw 指针，再看 releases/latest 重定向。"""
    text = _text(INSTALL)
    assert "function Get-LatestVersion" in text
    assert "latest.txt" in text
    assert "/releases/tag/" in text
    assert "releases/download" in text
    assert "url_effective" in text
    # API 只能作为最后的兜底，且不再用 PowerShell 的 HTTP 客户端
    assert text.count("Invoke-RestMethod") == 0
    assert text.count('"tag_name"') == 1


def test_install_script_traps_unexpected_errors():
    """脚本模式下出错不能闪退，要把错误留在窗口里。"""
    text = _text(INSTALL)
    assert "trap {" in text
    assert "Wait-ForEnter" in text


# --- 语法与重复段落：这两条是真实事故留下的锁 -------------------------------

def _ps_brace_balance(text):
    """统计 PowerShell 源码里未闭合的括号数。

    要跳过注释、单引号/双引号字符串和 here-string，否则字符串里的
    一个花括号就会让检查误报。
    """
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "#":
            while i < n and text[i] != chr(10):
                i += 1
            continue
        if text.startswith("@'", i) or text.startswith('@"', i):
            closer = "'@" if text[i + 1] == "'" else '"@'
            end = text.find(closer, i + 2)
            i = n if end == -1 else end + 2
            continue
        if ch == "'":
            i += 1
            while i < n:
                if text[i] == "'":
                    if i + 1 < n and text[i + 1] == "'":
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            continue
        if ch == '"':
            i += 1
            while i < n:
                if text[i] == chr(92):
                    i += 2
                    continue
                if text[i] == '"':
                    if i + 1 < n and text[i + 1] == '"':
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        i += 1
    return depth


def test_install_script_braces_are_balanced():
    """括号必须闭合。

    v0.8.4 之前的 install.ps1 从 "# --- verify ---" 往后被整段贴了两遍，
    多出来一个 "}"，用户一复制就报语法错误。
    """
    text = _text(INSTALL)
    assert _ps_brace_balance(text) == 0, "install.ps1 的括号没有闭合"


def test_install_script_has_no_duplicated_blocks():
    """同一段只能出现一次，粘贴事故要当场被抓住。"""
    text = _text(INSTALL)
    for marker in (
        'Write-Host "Try:"',
        "function Install-FromRelease",
        "function Install-FromSource",
        "function Install-ViaPyPI",
        "# --- main ---",
        "# --- verify ---",
    ):
        assert text.count(marker) == 1, marker + " 出现了多次"


def test_install_script_parses_as_powershell():
    """用真的 PowerShell 语法树解析一遍（tree-sitter 不可用时跳过）。"""
    pytest.importorskip("tree_sitter")
    ts_ps = pytest.importorskip("tree_sitter_powershell")
    from tree_sitter import Language, Parser

    src = INSTALL.read_bytes()
    parser = Parser(Language(ts_ps.language()))
    tree = parser.parse(src)
    stack = [tree.root_node]
    bad = []
    while stack:
        node = stack.pop()
        if node.type == "ERROR" or node.is_missing:
            bad.append((node.start_point[0] + 1, node.type))
        stack.extend(node.children)
    assert not bad, "install.ps1 语法错误: " + str(bad)


def test_docs_point_at_the_curl_entrypoint():
    """文档里不能再教用户用 irm，那条路在 PS 5.1 上必挂。"""
    for doc in (ROOT / "README.md", ROOT / "RELEASE_CHECKLIST.md"):
        text = doc.read_text(encoding="utf-8", errors="replace")
        assert "curl.exe -sSL https://raw.githubusercontent.com" in text, doc.name
        assert "irm https://" not in text, doc.name
        assert "[Net.ServicePointManager]" not in text, doc.name


def test_entrypoint_keeps_the_out_string_step():
    """入口里的 Out-String 不能被"简化"掉。

    PowerShell 会把原生命令的输出按行拆开，iex 拿到的是一行一个的
    脚本片段，函数定义和 trap 块会直接炸。Out-String 负责把它们拼回
    一整段，-Width 1000 负责不折行。
    """
    entry = (
        "curl.exe -sSL https://raw.githubusercontent.com/Steve1227-lab/devclean"
        "/main/install.ps1 | Out-String -Width 1000 | iex"
    )
    assert entry in _text(INSTALL), "install.ps1 头部的入口命令不对"
    for doc in (ROOT / "README.md", ROOT / "RELEASE_CHECKLIST.md"):
        text = doc.read_text(encoding="utf-8", errors="replace")
        assert entry in text, doc.name
        # 少了 Out-String 的裸管道版不能出现在文档里
        assert "install.ps1 | iex" not in text, doc.name


def test_install_script_has_the_three_install_branches():
    """三种情况必须各有明确说法。

    什么都没装   -> 装最新的
    装了旧版本   -> 删掉旧的，装最新的
    已经是最新   -> 跳过下载
    """
    text = _text(INSTALL)
    main = text.split("# --- decide what has to happen ---")[1]
    assert "No devclean found, installing v$latestVersion" in main
    assert "Found devclean v$installed, upgrading to v$latestVersion" in main
    assert "Already up to date: v$installed" in main
    # 三个分支由 needInstall 一个开关决定
    assert "$needInstall = $true" in main
    assert "$needInstall = $false" in main
    # 已经是最新的时候，下载那段必须被跳过
    assert "if ($needInstall) {" in main


def test_up_to_date_branch_still_repairs_path():
    """已经是最新也要修 PATH，不能直接 return 掉。

    早先的安装把目录追加到了 PATH 末尾，同名程序就会抢在前面。
    """
    text = _text(INSTALL)
    main = text.split("# --- decide what has to happen ---")[1]
    block = main.split("if ($cmp -ge 0) {")[1].split("$needInstall = $false")[0]
    assert "return" not in block, "已是最新时直接 return，PATH 就永远修不好"


def test_install_dir_goes_first_on_path():
    """我们的目录必须排在 PATH 最前面。

    追加到末尾的话，PATH 上先存在的同名程序（PyPI 的第三方 devclean）
    会一直抢在前面，用户敲 devclean 跑到的还是旧的。
    """
    text = _text(INSTALL)
    body = text.split("function Add-ToPath")[1].split("\nfunction ")[0]
    assert "@($Dir) + $kept" in body
    assert "@($Dir) + $keptNow" in body
    # 不能再出现追加到末尾的老写法
    assert '"$userPath;$Dir"' not in body


def test_older_pip_copy_is_removed():
    """PATH 上的旧版 devclean 要真的删掉，不能只是警告。"""
    text = _text(INSTALL)
    assert "function Get-ShadowDevclean" in text
    assert "function Remove-ShadowDevclean" in text
    assert "pip uninstall -y devclean" in text
    main = text.split("# --- decide what has to happen ---")[1]
    assert "Get-ShadowDevclean" in main
    assert "Remove-ShadowDevclean" in main
    # 旧版本升级时要说清楚是替换
    assert "upgrading to v$latestVersion" in main
