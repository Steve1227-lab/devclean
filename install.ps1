# DevClean 一键安装脚本（Windows PowerShell）
#
# 用法（cmd / PowerShell 均可）：
#   irm https://your.domain/install.ps1 | iex
#
# 先下载再检查后执行（更安全）：
#   irm https://your.domain/install.ps1 -OutFile install.ps1
#   notepad install.ps1
#   .\install.ps1
#
# 安装策略（按优先级）：
#   1. 下载 GitHub Release 里的单文件 exe —— 不需要装 Python
#   2. 回退到 pipx install devclean —— 需要 Python，走 PyPI
#
# 安装完成后直接用：devclean --help

$ErrorActionPreference = "Stop"

# ===== 需要发布时改成你自己的仓库地址 =====
$Repo = "https://github.com/Steve1227-lab/devclean"
# ==========================================

$InstallDir = Join-Path $env:LOCALAPPDATA "devclean\bin"
$ExePath = Join-Path $InstallDir "devclean.exe"

function Write-Step($msg) { Write-Host "==> $msg" -ForegroundColor Cyan }
function Write-Warn($msg) { Write-Host "!!  $msg" -ForegroundColor Yellow }
function Write-Ok($msg)   { Write-Host "OK  $msg" -ForegroundColor Green }

# --- 0. 已经装过了？ ---
if (Get-Command devclean -ErrorAction SilentlyContinue) {
    Write-Ok "已经安装过了："
    devclean --version
    exit 0
}

# --- 1. 尝试下载单文件 exe ---
function Install-FromRelease {
    Write-Step "尝试下载单文件版本（无需 Python）"

    $api = "$Repo/releases/latest"
    try {
        $release = Invoke-RestMethod -Uri $api -Headers @{ "User-Agent" = "devclean-installer" } -TimeoutSec 30
    } catch {
        Write-Warn "无法访问 GitHub Release：$($_.Exception.Message)"
        return $false
    }

    $asset = $release.assets | Where-Object { $_.name -match '^devclean.*\.zip$' } | Select-Object -First 1
    if (-not $asset) {
        Write-Warn "Release 里没有找到 devclean 的压缩包"
        return $false
    }

    $tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("devclean-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $tmp -Force | Out-Null
    $zipPath = Join-Path $tmp "devclean.zip"

    try {
        Write-Step "下载 $($asset.name)"
        Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $zipPath -TimeoutSec 300
        Expand-Archive -Path $zipPath -DestinationPath $tmp -Force

        $exe = Get-ChildItem -Path $tmp -Recurse -Filter "devclean.exe" | Select-Object -First 1
        if (-not $exe) { throw "压缩包里没有 devclean.exe" }

        New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
        Copy-Item $exe.FullName $ExePath -Force
        Write-Ok "已安装到 $ExePath"
        return $true
    } catch {
        Write-Warn "下载失败：$($_.Exception.Message)"
        return $false
    } finally {
        Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

# --- 2. 回退：pipx ---
function Install-ViaPipx {
    Write-Step "回退方案：通过 pipx 安装（需要 Python）"

    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) {
        Write-Warn "未找到 Python，尝试用 winget 安装 Python 3.12"
        try {
            winget install --id Python.Python.3.12 -e --accept-package-agreements --accept-source-agreements | Out-Null
            $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                        [System.Environment]::GetEnvironmentVariable("Path", "User")
            $python = Get-Command python -ErrorAction SilentlyContinue
        } catch {
            Write-Warn "winget 安装 Python 失败"
            return $false
        }
    }
    if (-not $python) { return $false }

    if (-not (Get-Command pipx -ErrorAction SilentlyContinue)) {
        Write-Step "安装 pipx"
        python -m pip install --user pipx | Out-Null
        python -m pipx ensurepath | Out-Null
        $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "User") + ";" + $env:Path
    }

    Write-Step "pipx install devclean"
    & pipx install devclean --force
    if ($LASTEXITCODE -ne 0) {
        Write-Warn "pipx 安装失败（PyPI 上可能还没有发布该包）"
        return $false
    }
    return $true
}

# --- 3. 写 PATH ---
function Add-ToPath {
    param([string]$Dir)
    Write-Step "把 $Dir 加入用户 PATH"
    $userPath = [System.Environment]::GetEnvironmentVariable("Path", "User")
    if (-not $userPath) { $userPath = "" }
    if ($userPath -notlike "*$Dir*") {
        [System.Environment]::SetEnvironmentVariable("Path", "$userPath;$Dir", "User")
    }
    # 当前会话也生效
    if ($env:Path -notlike "*$Dir*") {
        $env:Path = "$env:Path;$Dir"
    }
}

# --- 执行 ---
$installed = $false

if (Install-FromRelease) {
    Add-ToPath -Dir $InstallDir
    $installed = $true
}

if (-not $installed) {
    if (Install-ViaPipx) {
        $installed = $true
    }
}

if (-not $installed) {
    Write-Host ""
    Write-Host "自动安装失败。你可以手动选择一种方式：" -ForegroundColor Red
    Write-Host "  1) 下载单文件版本（推荐，无需 Python）："
    Write-Host "     $Repo/releases/latest"
    Write-Host "  2) 自己装 Python 后执行： pipx install devclean"
    Write-Host "  3) 有源码的话： pip install -e ."
    exit 1
}

Write-Host ""
Write-Step "验证安装"
$cmd = Get-Command devclean -ErrorAction SilentlyContinue
if (-not $cmd -and (Test-Path $ExePath)) {
    Add-ToPath -Dir $InstallDir
    $cmd = Get-Command devclean -ErrorAction SilentlyContinue
}

if ($cmd) {
    Write-Ok "安装完成！"
    devclean --version
    Write-Host ""
    Write-Host "现在可以直接用：" -ForegroundColor Green
    Write-Host "  devclean              交互式清理"
    Write-Host "  devclean scan         只扫描不删除"
    Write-Host "  devclean doctor       诊断失效引用"
    Write-Host ""
    Write-Host "提示：新开的 cmd 窗口里才能直接用 devclean 命令。"
} else {
    Write-Ok "安装完成，但当前会话里命令还没进 PATH。"
    Write-Host "新开一个 cmd 窗口即可使用 devclean。"
}
