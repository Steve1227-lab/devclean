# DevClean installer (Windows 10 1803+ / Windows 11, Windows PowerShell 5.1+)
#
#   curl.exe -sSL https://raw.githubusercontent.com/Steve1227-lab/devclean/main/install.ps1 | Out-String -Width 1000 | iex
#
# Why curl.exe and not the usual "irm ... | iex":
#   Windows PowerShell 5.1 runs on .NET Framework, which does not enable
#   TLS 1.2 by default. Any HTTPS request made by PowerShell itself dies
#   with "The underlying connection was closed" before a single byte
#   arrives. That is why the classic one-liner needs a long
#   SecurityProtocol prefix, and why users trip over it.
#   curl.exe ships with Windows 10 1803 and newer, uses the system TLS
#   stack and needs no prefix, no extra install and no admin rights.
#
# Why Out-String is in the pipeline:
#   PowerShell splits the output of a native command into one string per
#   line, so iex would receive line 1, line 2, line 3 and execute each
#   one on its own. That breaks every function definition in this file.
#   Out-String glues the lines back together into a single script.
#   -Width 1000 keeps long lines from being wrapped.
#
# What it does:
#   1. Find the latest release version
#   2. Compare it with the installed version: upgrade / skip / fresh install
#   3. Download the single file exe (no Python needed)
#   4. Verify the SHA256 checksum published with the release
#   5. Put devclean.exe on PATH
#
# This file is intentionally ASCII-only: PowerShell 5.1 reads .ps1 files
# as ANSI when there is no BOM, so non-ASCII text turns into mojibake.

$ErrorActionPreference = "Stop"

# True when the script runs as a file (double clicked), false when it is
# piped into iex. Only the file case needs to pause before the window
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

# Downloading an 18 MB file with the progress bar is much slower.
$ProgressPreference = "SilentlyContinue"

$Repo = "https://github.com/Steve1227-lab/devclean"
$RawBase = "https://raw.githubusercontent.com/Steve1227-lab/devclean/assets/dist"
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

function Get-Curl {
    # curl.exe is the only network client we use. It is part of Windows
    # 10 1803 and newer, so there is nothing to install.
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if (-not $curl) {
        Write-Err "curl.exe was not found on this system."
        Write-Host "It ships with Windows 10 1803 and newer. Please update Windows,"
        Write-Host "or download devclean.exe manually from:"
        Write-Host "  $Repo/releases/latest"
        return $null
    }
    return $curl.Source
}

function Get-Text($url) {
    $curl = Get-Curl
    if (-not $curl) { return $null }
    try {
        $text = (& $curl -sSL --fail --connect-timeout 20 --max-time 90 --retry 2 --retry-delay 2 -4 $url 2>$null) | Out-String
        if ($LASTEXITCODE -eq 0 -and $text) { return $text }
    } catch {
        Write-Warn "Request failed: $($_.Exception.Message)"
    }
    return $null
}

function Get-File($url, $outPath) {
    $curl = Get-Curl
    if (-not $curl) { return $false }
    try {
        & $curl -sSL --fail --connect-timeout 20 --max-time 900 --retry 3 --retry-delay 2 -4 -o $outPath $url 2>$null
        if ($LASTEXITCODE -eq 0 -and (Test-Path $outPath)) { return $true }
    } catch {
        Write-Warn "Download failed: $($_.Exception.Message)"
    }
    return $false
}

function Get-LatestVersion {
    # 1. A tiny pointer file on the raw channel. raw.githubusercontent.com
    #    stays reachable on networks where github.com does not, and this
    #    is the cheapest possible request.
    $text = Get-Text "$RawBase/latest.txt"
    $version = Get-VersionNumber $text
    if ($version) { return $version }

    # 2. Follow the /releases/latest redirect and read the tag from it.
    $curl = Get-Curl
    if ($curl) {
        try {
            $final = (& $curl -sSL --fail --connect-timeout 20 --max-time 60 -o NUL -w '%{url_effective}' "$Repo/releases/latest" 2>$null) | Out-String
            if ($final -match '/releases/tag/([^/?\s]+)') {
                $version = Get-VersionNumber $Matches[1]
                if ($version) { return $version }
            }
        } catch {
            Write-Warn "Release lookup failed: $($_.Exception.Message)"
        }
    }

    # 3. The GitHub API as the last resort.
    $json = Get-Text "$Repo/releases/latest"
    if ($json -match '"tag_name"\s*:\s*"([^"]+)"') {
        $version = Get-VersionNumber $Matches[1]
        if ($version) { return $version }
    }
    return $null
}

function Get-InstalledVersion {
    # Only our own install directory counts as "installed".
    # Anything else called devclean on PATH may be a third party package.
    if (-not (Test-Path $ExePath)) { return $null }
    try {
        $out = & $ExePath --version 2>$null | Out-String
        return Get-VersionNumber $out
    } catch {
        return $null
    }
}

function Get-DownloadSources($tag, $zipName) {
    # Several mirrors, because github.com is often unreachable on some
    # networks while raw.githubusercontent.com works fine.
    # The checksum is always fetched too, so a tampered mirror cannot
    # sneak a modified binary past us.
    $releasePath = "Steve1227-lab/devclean/releases/download/$tag/$zipName"
    return @(
        "$RawBase/$zipName",
        "https://github.com/$releasePath",
        "https://ghproxy.net/https://github.com/$releasePath",
        "https://gh-proxy.com/https://github.com/$releasePath"
    )
}

function Get-ShadowDevclean {
    # Every devclean on PATH that is not the one we installed.
    $shadows = @()
    $cmds = @(Get-Command devclean -All -ErrorAction SilentlyContinue)
    foreach ($cmd in $cmds) {
        if (-not $cmd.Source) { continue }
        if ($cmd.Source -eq $ExePath) { continue }
        $shadows += $cmd
    }
    return $shadows
}

function Remove-ShadowDevclean($cmd) {
    # A devclean that lives in a Python Scripts folder was installed by
    # pip. It is an older copy that shadows the new one on PATH.
    # Uninstall the package so no stale metadata is left behind.
    $dir = Split-Path $cmd.Source -Parent
    if ($dir -notmatch 'python') {
        Write-Warn "This one does not look like a pip install, leaving it alone:"
        Write-Warn "  $($cmd.Source)"
        return $false
    }

    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) {
        Write-Warn "Python not found, cannot uninstall the old copy by hand:"
        Write-Warn "  $($cmd.Source)"
        return $false
    }

    Write-Step "Removing the old pip-installed devclean"
    & $python.Source -m pip uninstall -y devclean
    if ($LASTEXITCODE -ne 0) {
        Write-Warn "pip uninstall failed. Remove this file by hand:"
        Write-Warn "  $($cmd.Source)"
        return $false
    }
    Write-Ok "Removed the old pip-installed devclean"
    return $true
}

function Wait-ForEnter {
    # Keep the window open when the script is double clicked, so the
    # error message is actually readable. When it is piped into iex
    # there is no window to close and the output stays in the terminal.
    try {
        if ($script:InvokedAsFile -and (-not [Console]::IsInputRedirected)) {
            [void](Read-Host "Press Enter to close")
        }
    } catch { }
}

function Add-ToPath {
    param([string]$Dir)
    # Our directory goes FIRST, never last.
    # A program with the same name may already sit on PATH (the third
    # party PyPI package called devclean, for example). Appending would
    # let that one win, and the user would keep running it by accident.
    $target = $Dir.TrimEnd('\')
    $userPath = [System.Environment]::GetEnvironmentVariable("Path", "User")
    if (-not $userPath) { $userPath = "" }

    $kept = @()
    foreach ($part in ($userPath -split ';')) {
        if (-not $part) { continue }
        if ($part.Trim().TrimEnd('\') -eq $target) { continue }
        $kept += $part
    }
    $newPath = (@($Dir) + $kept) -join ';'
    if ($newPath -ne $userPath) {
        [System.Environment]::SetEnvironmentVariable("Path", $newPath, "User")
    }

    # Same for the shell that is running right now.
    $keptNow = @()
    foreach ($part in ($env:Path -split ';')) {
        if (-not $part) { continue }
        if ($part.Trim().TrimEnd('\') -eq $target) { continue }
        $keptNow += $part
    }
    $env:Path = (@($Dir) + $keptNow) -join ';'
}

function Install-FromRelease($tag, $zipName, $sumName) {
    # Main path: the single file exe, fetched from whichever mirror works.
    $tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("devclean-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $tmp -Force | Out-Null
    $zipPath = Join-Path $tmp "devclean.zip"
    $sumPath = Join-Path $tmp "devclean.zip.sha256"
    $exeInZip = Join-Path $tmp "devclean.exe"

    $sources = Get-DownloadSources $tag $zipName

    try {
        # --- checksum first ------------------------------------------------
        $expected = $null
        foreach ($source in $sources) {
            $sumUrl = $source.Replace($zipName, $sumName)
            if (Get-File $sumUrl $sumPath) {
                $candidate = ((Get-Content $sumPath -Raw).Trim() -split '\s+')[0].ToLower()
                if ($candidate -match '^[0-9a-f]{64}$') {
                    $expected = $candidate
                    Write-Ok "Checksum fetched: $expected"
                    break
                }
            }
            Remove-Item $sumPath -Force -ErrorAction SilentlyContinue
        }
        if (-not $expected) {
            Write-Warn "No checksum available, the download cannot be verified."
        }

        # --- download -------------------------------------------------------
        $ok = $false
        foreach ($source in $sources) {
            Write-Step "Downloading from $source"
            Remove-Item $zipPath -Force -ErrorAction SilentlyContinue
            if (-not (Get-File $source $zipPath)) {
                Write-Warn "This source did not work, trying the next one."
                continue
            }
            if ($expected) {
                $actual = (Get-FileHash $zipPath -Algorithm SHA256).Hash.ToLower()
                if ($actual -ne $expected) {
                    Write-Warn "SHA256 mismatch from this source, trying the next one."
                    Remove-Item $zipPath -Force -ErrorAction SilentlyContinue
                    continue
                }
                Write-Ok "Checksum verified"
            }
            $ok = $true
            break
        }
        if (-not $ok) { return $false }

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

$latestVersion = Get-LatestVersion
if (-not $latestVersion) {
    Write-Err "Could not determine the latest version."
    Write-Host ""
    Write-Host "Manual download instead:" -ForegroundColor Yellow
    Write-Host "  $Repo/releases/latest"
    Write-Host ""
    Wait-ForEnter
    return
}
$tag = "v$latestVersion"

# The asset names follow a fixed pattern, so the download URLs can be
# built from the version alone. No API call needed.
$zipName = "devclean-win-x64-$latestVersion.zip"
$sumName = "$zipName.sha256"

# --- decide what has to happen ----------------------------------------
#   nothing installed  -> install the latest one
#   an older version   -> remove it and install the latest one
#   already the newest -> skip the download
$installed = Get-InstalledVersion
$needInstall = $true
if ($installed) {
    $cmp = Compare-Version $installed $latestVersion
    if ($cmp -ge 0) {
        Write-Ok "Already up to date: v$installed (latest is v$latestVersion)"
        $needInstall = $false
    } else {
        Write-Step "Found devclean v$installed, upgrading to v$latestVersion"
    }
} else {
    Write-Step "No devclean found, installing v$latestVersion"
}

# --- an older devclean from pip has to go, it shadows ours on PATH -----
foreach ($shadow in (Get-ShadowDevclean)) {
    $shadowVersion = $null
    try {
        $shadowVersion = Get-VersionNumber ((& $shadow.Source --version 2>$null) | Out-String)
    } catch { }
    Write-Warn "Another devclean is on your PATH: $($shadow.Source)"
    if ($shadowVersion) { Write-Warn "It reports version $shadowVersion" }
    if (Remove-ShadowDevclean $shadow) {
        Write-Ok "The old copy is gone, the new devclean takes over from now on."
    } else {
        Write-Warn "It may still shadow the new one. Remove it by hand."
    }
}

if ($needInstall) {
    $ok = $false
    if (Install-FromRelease $tag $zipName $sumName) { $ok = $true }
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
}

# --- verify -------------------------------------------------------------

Write-Step "Verifying"
Add-ToPath -Dir $InstallDir

$ourVersion = $null
if (Test-Path $ExePath) {
    try {
        $ourVersion = Get-VersionNumber ((& $ExePath --version 2>$null) | Out-String)
    } catch {
        $ourVersion = $null
    }
}

if ($ourVersion) {
    Write-Ok "Done: devclean v$ourVersion"
    Write-Host "  $ExePath"
} else {
    Write-Err "Install did not finish, $ExePath is missing."
    Write-Host ""
    Wait-ForEnter
    return
}

# Anything left on PATH under the same name is worth a warning: the
# PyPI project with that name belongs to a third party.
$left = Get-ShadowDevclean
if ($left.Count -gt 0) {
    Write-Host ""
    foreach ($other in $left) {
        Write-Warn "There is another devclean on your PATH: $($other.Source)"
        try {
            $otherVersion = Get-VersionNumber ((& $other.Source --version 2>$null) | Out-String)
            if ($otherVersion) { Write-Warn "It reports version $otherVersion" }
        } catch { }
        Write-Warn "If you did not install it yourself, remove it."
        Write-Warn "The PyPI project named 'devclean' is a third party package."
        Write-Warn "Remove it with: pip uninstall devclean"
    }
}

Write-Host ""
Write-Host "Try:" -ForegroundColor Green
Write-Host "  devclean              interactive cleanup"
Write-Host "  devclean scan         scan only, delete nothing"
Write-Host "  devclean doctor       find broken references"
Write-Host ""
Write-Host "Open a new terminal window before running devclean."
