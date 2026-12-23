# DevClean installer (Windows PowerShell 5.1+ and PowerShell 7)
#
#   irm https://raw.githubusercontent.com/Steve1227-lab/devclean/main/install.ps1 | iex
#
# What it does:
#   1. Ask GitHub for the latest release
#   2. Compare it with the installed version: upgrade / skip / fresh install
#   3. Download the single-file exe (no Python needed)
#   4. Verify the SHA256 checksum published with the release
#   5. Put devclean.exe on PATH
#
# This file is intentionally ASCII-only: PowerShell 5.1 reads .ps1 files
# as ANSI when there is no BOM, so non-ASCII text turns into mojibake.

$ErrorActionPreference = "Stop"

# True when the script runs as a file (double clicked), false for
# "irm ... | iex". Only the file case needs to pause before the window
# closes, otherwise the error would scroll away unseen.
$script:InvokedAsFile = [bool]$MyInvocation.MyCommand.Path

# Catch anything unexpected so the window does not just disappear.
trap {
    Write-Host ""
    Write-Host "XX  Unexpected error: $($_.Exception.Message)" -ForegroundColor Red
    if ($_.ScriptStackTrace) { Write-Host $_.ScriptStackTrace -ForegroundColor DarkGray }
    Wait-ForEnter
    break
}

# PowerShell 5.1 negotiates TLS 1.0 by default and GitHub refuses it,
# which makes every API call fail with a cryptic SSL error.
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
} catch { }
try {
    if (([Net.SecurityProtocolType]::Tls13 -band [Net.ServicePointManager]::SecurityProtocol) -eq 0) {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls13
    }
} catch { }

# Downloading a 18 MB file with the progress bar is much slower.
$ProgressPreference = "SilentlyContinue"

$Repo = "https://github.com/Steve1227-lab/devclean"
$InstallDir = Join-Path $env:LOCALAPPDATA "devclean\bin"
$ExePath = Join-Path $InstallDir "devclean.exe"

function Write-Step($msg) { Write-Host "==> $msg" -ForegroundColor Cyan }
function Write-Warn($msg) { Write-Host "!!  $msg" -ForegroundColor Yellow }
function Write-Ok($msg)   { Write-Host "OK  $msg" -ForegroundColor Green }
function Write-Err($msg)  { Write-Host "XX  $msg" -ForegroundColor Red }

function Get-VersionNumber($text) {
    if ($text -match '(\d+(?:\.\d+)+)') { return $Matches[1] }
    return $null
}

function Compare-Version($a, $b) {
    # -1 : a < b   0 : equal   1 : a > b
    $pa = $a.Split('.')
    $pb = $b.Split('.')
    $n = [Math]::Max($pa.Count, $pb.Count)
    for ($i = 0; $i -lt $n; $i++) {
        $x = 0
        $y = 0
        if ($i -lt $pa.Count) { $x = [int](($pa[$i] -replace '[^0-9]', '')) }
        if ($i -lt $pb.Count) { $y = [int](($pb[$i] -replace '[^0-9]', '')) }
        if ($x -ne $y) {
            if ($x -lt $y) { return -1 }
            return 1
        }
    }
    return 0
}

function Get-InstalledVersion {
    $candidates = @()
    if (Test-Path $ExePath) { $candidates += $ExePath }
    $cmd = Get-Command devclean -ErrorAction SilentlyContinue
    if ($cmd) { $candidates += $cmd.Source }
    foreach ($exe in $candidates) {
        try {
            $out = & $exe --version 2>$null | Out-String
            $found = Get-VersionNumber $out
            if ($found) { return $found }
        } catch {
            # ignore unreadable executables
        }
    }
    return $null
}

function Get-GitHubRelease {
    $api = "$Repo/releases/latest"
    return Invoke-RestMethod -Uri $api -Headers @{ "User-Agent" = "devclean-installer" } -TimeoutSec 30
}

function Get-RemoteFile($url, $outPath) {
    Invoke-WebRequest -Uri $url -OutFile $outPath -UseBasicParsing -TimeoutSec 300
}

function Get-LatestTagByRedirect {
    # Fallback when the GitHub API is unreachable: /releases/latest
    # redirects to /releases/tag/<tag>, and that tag carries the version.
    try {
        $request = [System.Net.HttpWebRequest]::Create("$Repo/releases/latest")
        $request.AllowAutoRedirect = $true
        $request.Timeout = 30000
        $request.UserAgent = "devclean-installer"
        $response = $request.GetResponse()
        $url = $response.ResponseUri.AbsoluteUri
        $response.Close()
        if ($url -match '/releases/tag/([^/?#]+)') { return $Matches[1] }
    } catch {
        Write-Warn "Redirect lookup failed: $($_.Exception.Message)"
    }
    return $null
}

function Wait-ForEnter {
    # Keep the window open when the script is double clicked, so the
    # error message is actually readable. With "irm | iex" there is no
    # window to close and the output stays in the terminal.
    try {
        if ($script:InvokedAsFile -and (-not [Console]::IsInputRedirected)) {
            [void](Read-Host "Press Enter to close")
        }
    } catch { }
}

function Add-ToPath {
    param([string]$Dir)
    $userPath = [System.Environment]::GetEnvironmentVariable("Path", "User")
    if (-not $userPath) { $userPath = "" }
    if ($userPath -notlike "*$Dir*") {
        [System.Environment]::SetEnvironmentVariable("Path", "$userPath;$Dir", "User")
    }
    if ($env:Path -notlike "*$Dir*") {
        $env:Path = "$env:Path;$Dir"
    }
}

function Install-FromRelease($asset, $release) {
    # Main path: single file exe from our own GitHub release.
    $tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("devclean-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $tmp -Force | Out-Null
    $zipPath = Join-Path $tmp "devclean.zip"
    $exeInZip = Join-Path $tmp "devclean.exe"

    try {
        Write-Step "Downloading $($asset.name)"
        Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $zipPath -UseBasicParsing -TimeoutSec 300

        # --- checksum ----------------------------------------------------
        $sumAsset = $release.assets | Where-Object { $_.name -eq ($asset.name + ".sha256") } | Select-Object -First 1
        if ($sumAsset) {
            $sumPath = Join-Path $tmp "devclean.zip.sha256"
            Invoke-WebRequest -Uri $sumAsset.browser_download_url -OutFile $sumPath -UseBasicParsing -TimeoutSec 60
            $expected = ((Get-Content $sumPath -Raw).Trim() -split '\s+')[0].ToLower()
            $actual = (Get-FileHash $zipPath -Algorithm SHA256).Hash.ToLower()
            if ($expected -ne $actual) {
                Write-Err "SHA256 mismatch - the download looks tampered with."
                Write-Host "  expected: $expected"
                Write-Host "  actual:   $actual"
                Write-Host "Nothing was installed."
                return $false
            }
            Write-Ok "Checksum verified"
        } else {
            Write-Warn "This release has no checksum file, skipping verification."
        }

        Expand-Archive -Path $zipPath -DestinationPath $tmp -Force
        if (-not (Test-Path $exeInZip)) { throw "devclean.exe is missing from the archive" }

        New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
        # An old devclean.exe may still be running and locked on Windows.
        # Try to remove it first so the upgrade can overwrite it.
        if (Test-Path $ExePath) {
            try { Remove-Item $ExePath -Force -ErrorAction Stop } catch { }
        }
        Copy-Item $exeInZip $ExePath -Force
        Add-ToPath -Dir $InstallDir
        Write-Ok "Installed to $ExePath"
        return $true
    } catch {
        Write-Err "Release install failed: $($_.Exception.Message)"
        Write-Host "If devclean is running right now, close it and run this again."
        return $false
    } finally {
        Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Install-FromSource {
    # Safe fallback: install from our own repository, no PyPI involved.
    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) {
        Write-Warn "Python not found, skipping the source fallback."
        return $false
    }
    Write-Step "Falling back to installing from the DevClean source tree"
    $url = "https://github.com/Steve1227-lab/devclean/archive/refs/heads/main.zip"
    & python -m pip install --user $url
    if ($LASTEXITCODE -ne 0) {
        Write-Err "Source install failed."
        return $false
    }
    return $true
}

function Install-ViaPyPI {
    # DANGEROUS: the PyPI project named "devclean" is a THIRD PARTY package.
    # It is not published by us and has been reported as malicious.
    # Only offered as a last resort, behind an explicit confirmation.
    Write-Warn "The PyPI project 'devclean' is NOT ours."
    Write-Warn "It is a third-party package that has been reported as malicious."
    Write-Warn "Installing it can compromise this machine."
    Write-Host ""
    try {
        $answer = Read-Host "Type I-ACCEPT-THE-RISK to install it anyway (anything else aborts)"
    } catch {
        Write-Warn "No interactive input, skipping."
        return $false
    }
    if ($answer -ne "I-ACCEPT-THE-RISK") {
        Write-Warn "Aborted."
        return $false
    }

    $pipx = Get-Command pipx -ErrorAction SilentlyContinue
    if (-not $pipx) {
        Write-Step "Installing pipx"
        python -m pip install --user pipx | Out-Null
        python -m pipx ensurepath | Out-Null
        $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "User") + ";" + $env:Path
    }
    & pipx install devclean --force
    if ($LASTEXITCODE -ne 0) {
        Write-Err "pipx install failed."
        return $false
    }
    return $true
}

# --- main ---------------------------------------------------------------

Write-Step "Looking up the latest release"

# The GitHub API gives us the release metadata. If it is unreachable we
# still want to install: /releases/latest redirects to /releases/tag/<tag>
# and the download URLs can be built from that tag.
$tag = $null
$asset = $null
$sumAsset = $null

try {
    $release = Invoke-RestMethod -Uri "$Repo/releases/latest" -Headers @{ "User-Agent" = "devclean-installer" } -TimeoutSec 30
    $tag = [string]$release.tag_name
    $asset = $release.assets | Where-Object { $_.name -match '^devclean.*[.]zip$' } | Select-Object -First 1
    if ($asset) {
        $sumAsset = $release.assets | Where-Object { $_.name -eq ($asset.name + ".sha256") } | Select-Object -First 1
    }
} catch {
    Write-Warn "GitHub API is not reachable: $($_.Exception.Message)"
    Write-Warn "Trying the release redirect instead."
    $tag = Get-LatestTagByRedirect
    if ($tag) {
        $ver = Get-VersionNumber $tag
        if ($ver) {
            $name = "devclean-win-x64-$ver.zip"
            $base = "$Repo/releases/download/$tag/$name"
            $asset = [pscustomobject]@{ name = $name; browser_download_url = $base }
            $sumAsset = [pscustomobject]@{ name = ($name + ".sha256"); browser_download_url = ($base + ".sha256") }
        }
    }
}

$latestVersion = Get-VersionNumber $tag
if (-not $latestVersion) {
    Write-Err "Could not determine the latest version."
    Write-Host ""
    Write-Host "Manual download instead:" -ForegroundColor Yellow
    Write-Host "  $Repo/releases/latest"
    Write-Host ""
    Wait-ForEnter
    return
}

if (-not $asset) {
    Write-Err "No devclean zip found in the latest release."
    Write-Host ""
    Wait-ForEnter
    return
}

$installed = Get-InstalledVersion
if ($installed) {
    $cmp = Compare-Version $installed $latestVersion
    if ($cmp -ge 0) {
        Write-Ok "Already up to date: v$installed (latest is v$latestVersion)"
        Write-Host ""
        Wait-ForEnter
        return
    }
    Write-Step "Upgrading v$installed -> v$latestVersion"
} else {
    Write-Step "Installing v$latestVersion"
}

$ok = $false
if (Install-FromRelease $asset $release) { $ok = $true }
if (-not $ok) { if (Install-FromSource) { $ok = $true } }
if (-not $ok) { if (Install-ViaPyPI) { $ok = $true } }

if (-not $ok) {
    Write-Host ""
    Write-Host "Automatic install failed. Pick one:" -ForegroundColor Red
    Write-Host "  1) Download the single file exe (recommended, no Python):"
    Write-Host "     $Repo/releases/latest"
    Write-Host "  2) Install from source with Python:"
    Write-Host "     pip install https://github.com/Steve1227-lab/devclean/archive/refs/heads/main.zip"
    Write-Host ""
    Wait-ForEnter
    return
}

# --- verify -------------------------------------------------------------

Write-Step "Verifying"
$cmd = Get-Command devclean -ErrorAction SilentlyContinue
if (-not $cmd) { Add-ToPath -Dir $InstallDir; $cmd = Get-Command devclean -ErrorAction SilentlyContinue }

if ($cmd) {
    Write-Ok "Done."
    devclean --version
    Write-Host ""
    Write-Host "Try:" -ForegroundColor Green
    Write-Host "  devclean              interactive cleanup"
    Write-Host "  devclean scan         scan only, delete nothing"
    Write-Host "  devclean doctor       find broken references"
    Write-Host ""
    Write-Host "Open a new terminal window before running devclean."
} else {
    Write-Ok "Installed, but devclean is not on PATH yet."
    Write-Host "Open a new terminal window and run: devclean --version"
}
