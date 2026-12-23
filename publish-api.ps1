<#
.SYNOPSIS
    Publish DevClean to GitHub without installing Git.

.DESCRIPTION
    Uses the GitHub REST API: create repo -> upload all source files -> create tag
    -> the Release workflow builds devclean.exe on windows-latest.
    Requires only PowerShell and network access.

.PARAMETER Token
    GitHub Personal Access Token (classic) with "repo" AND "workflow" scopes.
    Create one at https://github.com/settings/tokens

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File publish-api.ps1 -Token ghp_xxxxxxxx
#>
param(
    [Parameter(Mandatory = $true)][string]$Token,
    [string]$Owner = "Steve1227-lab",
    [string]$Repo = "devclean",
    [string]$SourceDir = ".",
    [string]$Tag = "v0.6.1"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Api = "https://api.github.com"
$Headers = @{
    "Authorization" = "Bearer $Token"
    "Accept" = "application/vnd.github+json"
    "X-GitHub-Api-Version" = "2022-11-28"
    "User-Agent" = "devclean-publisher"
}

function Invoke-Gh {
    param([string]$Method, [string]$Uri, $Body)
    $p = @{ Method = $Method; Uri = $Uri; Headers = $Headers }
    if ($null -ne $Body) {
        $p.Body = ($Body | ConvertTo-Json -Depth 10 -Compress)
        $p.ContentType = "application/json"
    }
    try { return Invoke-RestMethod @p } catch {
        $code = 0
        if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
        throw "GitHub API failed: $Method $Uri -> HTTP $code"
    }
}

function Test-GhOk {
    param([string]$Method, [string]$Uri)
    try { Invoke-Gh -Method $Method -Uri $Uri | Out-Null; return $true } catch { return $false }
}

Write-Host "==> verifying token" -ForegroundColor Cyan
$me = Invoke-Gh -Method GET -Uri "$Api/user"
Write-Host "    logged in as: $($me.login)"

$repoApi = "$Api/repos/$Owner/$Repo"
if (Test-GhOk -Method GET -Uri $repoApi) {
    Write-Host "==> repo already exists: $Owner/$Repo" -ForegroundColor Cyan
} else {
    Write-Host "==> creating repo $Owner/$Repo" -ForegroundColor Cyan
    Invoke-Gh -Method POST -Uri "$Api/user/repos" -Body @{
        name = $Repo
        description = "DevClean: disk cleanup CLI for developers"
        private = $false
        auto_init = $true
    } | Out-Null
    Start-Sleep -Seconds 3
}

$skipDirs = @(".git", "output", "deliverables", "attachments", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".home", ".mavis",
    ".plugin-cache", "dist", "build", ".venv")
$root = (Resolve-Path $SourceDir).Path
$files = @()
foreach ($item in Get-ChildItem -Path $root -Recurse -File -Force) {
    $rel = $item.FullName.Substring($root.Length).TrimStart("\", "/") -replace "\\", "/"
    $skip = $false
    foreach ($part in ($rel -split "/")) {
        if ($skipDirs -contains $part) { $skip = $true; break }
    }
    if ($skip) { continue }
    if ($item.Extension -eq ".pyc") { continue }
    if ($rel -match "\.egg-info/") { continue }
    $files += [pscustomobject]@{ Rel = $rel; Full = $item.FullName }
}

Write-Host "==> uploading $($files.Count) files" -ForegroundColor Cyan
$i = 0
foreach ($f in $files) {
    $i++
    $content = [Convert]::ToBase64String([System.IO.File]::ReadAllBytes($f.Full))
    $uri = "$repoApi/contents/$($f.Rel)"
    $sha = $null
    if (Test-GhOk -Method GET -Uri $uri) {
        try {
            $ex = Invoke-Gh -Method GET -Uri $uri
            if ($ex.sha) { $sha = $ex.sha }
        } catch { }
    }
    $body = @{ message = "publish: $($f.Rel)"; content = $content; branch = "main" }
    if ($sha) { $body.sha = $sha }
    Invoke-Gh -Method PUT -Uri $uri -Body $body | Out-Null
    if ($i % 20 -eq 0 -or $i -eq $files.Count) { Write-Host "    $i / $($files.Count)" }
}

Write-Host "==> creating tag $Tag" -ForegroundColor Cyan
$ref = Invoke-Gh -Method GET -Uri "$repoApi/git/ref/heads/main"
if (Test-GhOk -Method POST -Uri "$repoApi/git/refs") {
    Invoke-Gh -Method DELETE -Uri "$repoApi/git/refs/tags/$Tag" | Out-Null
}
Invoke-Gh -Method POST -Uri "$repoApi/git/refs" -Body @{
    ref = "refs/tags/$Tag"
    sha = $ref.object.sha
} | Out-Null

Write-Host ""
Write-Host "[OK] published" -ForegroundColor Green
Write-Host "  Actions: https://github.com/$Owner/$Repo/actions"
Write-Host "  Release: https://github.com/$Owner/$Repo/releases"
Write-Host "  install: irm https://raw.githubusercontent.com/$Owner/$Repo/main/install.ps1 | iex"
