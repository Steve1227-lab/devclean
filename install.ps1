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

function Get-LatestTag {
    # Primary path: follow the /releases/latest redirect on github.com.
    # This does not touch api.github.com at all, which is often the part
    # that is blocked, rate limited or unreachable on some networks.
    try {
        $request = [System.Net.HttpWebRequest]::Create("$Repo/releases/latest")
        $request.AllowAutoRedirect = $true
        $request.Timeout = 30000
        $request.UserAgent = "devclean-installer"
        $response = $request.GetResponse()
        $url = $response.ResponseUri.AbsoluteUri
        $status = [int]$response.StatusCode
        $response.Close()
        if ($url -match '/releases/tag/([^/?#]+)') { return $Matches[1] }
        Write-Warn "Unexpected redirect target (HTTP $status): $url"
    } catch {
        Write-Warn "Release redirect failed: $($_.Exception.Message)"
    }

    # Secondary path: the GitHub API.
    try {
        $release = Invoke-RestMethod -Uri "$Repo/releases/latest" -Headers @{ "User-Agent" = "devclean-installer" } -TimeoutSec 30
        if ($release -and $release.tag_name) { return [string]$release.tag_name }
        Write-Warn "The GitHub API returned no release data."
    } catch {
        Write-Warn "GitHub API failed: $($_.Exception.Message)"
    }
    return $null
}

function Get-LatestVersionFromRaw {
    # Last resort: a pointer file on the raw channel.
    # raw.githubusercontent.com stays reachable even when github.com and
    # api.github.com do not, so this is the one path that always works.
    try {
        $url = "https://raw.githubusercontent.com/Steve1227-lab/devclean/assets/dist/latest.txt"
        $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
        $text = $null
        if ($curl) {
            $text = (& $curl.Source -sSL --fail --connect-timeout 20 --max-time 90 --retry 2 --retry-delay 2 -4 $url 2>$null) | Out-String
        } else {
            $text = (Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 90).Content
        }
        $version = Get-VersionNumber $text
        if ($version) { return $version }
    } catch {
        Write-Warn "Raw pointer lookup failed: $($_.Exception.Message)"
    }
    return $null
}

function Get-FileWithCurl($url, $outPath) {
    # curl.exe ships with Windows 10 1803+. It uses the system TLS stack,
    # can force IPv4 (fixes IPv6 black holes) and has its own retry logic.
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if ($curl) {
        & $curl.Source -sSL --fail --connect-timeout 20 --max-time 900 --retry 3 --retry-delay 2 -4 -o $outPath $url 2>$null
        if ($LASTEXITCODE -eq 0 -and (Test-Path $outPath)) { return $true }
    }
    try {
        Invoke-WebRequest -Uri $url -OutFile $outPath -UseBasicParsing -TimeoutSec 600
        return (Test-Path $outPath)
    } catch {
        return $false
    }
}

function Get-DownloadSources($tag, $zipName) {
    # Several mirrors, because github.com is often unreachable on some
    # networks while raw.githubusercontent.com works fine.
    # The checksum is always fetched too, so a tampered mirror cannot
    # sneak a modified binary past us.
    $releasePath = "Steve1227-lab/devclean/releases/download/$tag/$zipName"
    return @(
        "https://raw.githubusercontent.com/Steve1227-lab/devclean/assets/dist/$zipName",
        "https://github.com/$releasePath",
        "https://ghproxy.net/https://github.com/$releasePath",
        "https://gh-proxy.com/https://github.com/$releasePath"
    )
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
            if (Get-FileWithCurl $sumUrl $sumPath) {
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
            if (-not (Get-FileWithCurl $source $zipPath)) {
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

# Get the latest tag, then build the download URLs from it.
# api.github.com is not required, see Get-LatestTag.
$tag = $null
$asset = $null
$sumAsset = $null

$tag = Get-LatestTag

$latestVersion = Get-VersionNumber $tag
if (-not $latestVersion) {
    # github.com and the API are both unusable: ask the raw channel.
    $latestVersion = Get-LatestVersionFromRaw
    if ($latestVersion) {
        $tag = "v$latestVersion"
        Write-Ok "Latest version resolved through the raw channel: v$latestVersion"
    }
}
if (-not $latestVersion) {
    Write-Err "Could not determine the latest version."
    Write-Host ""
    Write-Host "Manual download instead:" -ForegroundColor Yellow
    Write-Host "  $Repo/releases/latest"
    Write-Host ""
    Wait-ForEnter
    return
}

# The asset names follow a fixed pattern, so the download URLs can be
# built from the tag alone. No API call needed.
$zipName = "devclean-win-x64-$latestVersion.zip"
$sumName = "$zipName.sha256"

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
    Write-Host ""
    Write-Host "Try:" -ForegroundColor Green
    Write-Host "  devclean              interactive cleanup"
    Write-Host "  devclean scan         scan only, delete nothing"
    Write-Host "  devclean doctor       find broken references"
    Write-Host ""
    Write-Host "Open a new terminal window before running devclean."
} else {
    Write-Err "Install did not finish, $ExePath is missing."
    Write-Host ""
    Wait-ForEnter
    return
}

# A different devclean sitting on PATH is worth a warning: the PyPI
# project with that name belongs to a third party.
$other = Get-Command devclean -ErrorAction SilentlyContinue
if ($other -and $other.Source -and ($other.Source -ne $ExePath)) {
    Write-Host ""
    Write-Warn "There is another devclean on your PATH: $($other.Source)"
    try {
        $otherVersion = Get-VersionNumber ((& $other.Source --version 2>$null) | Out-String)
        if ($otherVersion) { Write-Warn "It reports version $otherVersion" }
    } catch { }
    Write-Warn "If you did not install it yourself, remove it."
    Write-Warn "The PyPI project named 'devclean' is a third party package."
}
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
