# Install the Freefall screen agent as a bundled helper for Zoha's screen_task plugin.
#
#   powershell -ExecutionPolicy Bypass -File scripts\install_freefall.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\install_freefall.ps1 -Python 3.12   # pick a Python version
#   powershell -ExecutionPolicy Bypass -File scripts\install_freefall.ps1 -Force         # reinstall
#
# Freefall (https://github.com/walidboulanouar/freefall, MIT) is NOT copied into Zoha. This script installs
# the exact commit pinned in helpers\freefall.lock.json into its own venv at .helpers\freefall\venv
# (git-ignored), because Freefall pins its dependencies exactly and must not share Zoha's venv.
param([string]$Python = "", [switch]$Force)
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$lock = Get-Content (Join-Path $root "helpers\freefall.lock.json") -Raw | ConvertFrom-Json
$dir = Join-Path $root ".helpers\freefall"
$venv = Join-Path $dir "venv"
$exe = Join-Path $venv "Scripts\freefall.exe"
$stamp = Join-Path $dir "installed.txt"

if (-not $Force -and (Test-Path $exe) -and (Test-Path $stamp) -and ((Get-Content $stamp -Raw).Trim() -eq $lock.commit)) {
    Write-Host "Freefall $($lock.tag) ($($lock.commit.Substring(0,7))) is already installed in $venv"
    & $exe doctor
    Write-Host "`n(Missing API keys in the report above are fine: Zoha passes its own model settings to Freefall.)"
    exit 0
}

# Pick a Python: the one asked for, else the newest 3.11+ that the py launcher knows about.
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw "The Python launcher 'py' was not found. Install Python 3.11+ from python.org." }
if (-not $Python) {
    $versions = (& py -0) -join "`n" | Select-String -AllMatches -Pattern "-V:(\d+)\.(\d+)" | ForEach-Object { $_.Matches } |
        ForEach-Object { [version]"$($_.Groups[1].Value).$($_.Groups[2].Value)" } | Where-Object { $_ -ge [version]"3.11" } | Sort-Object -Descending
    if (-not $versions) { throw "Freefall needs Python 3.11 or newer. Install it from python.org, then run this again." }
    $Python = "$($versions[0].Major).$($versions[0].Minor)"
}
Write-Host "Installing Freefall $($lock.tag) (commit $($lock.commit.Substring(0,7))) with Python $Python into $venv"

if ($Force -and (Test-Path $venv)) { Remove-Item -Recurse -Force $venv }
New-Item -ItemType Directory -Force $dir | Out-Null
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) { & py "-$Python" -m venv $venv; if ($LASTEXITCODE) { throw "Could not create the venv." } }

$vpy = Join-Path $venv "Scripts\python.exe"
& $vpy -m pip install --disable-pip-version-check -q --upgrade pip
& $vpy -m pip install --disable-pip-version-check "freefall @ git+$($lock.repo)@$($lock.commit)"
if ($LASTEXITCODE) { throw "pip could not install Freefall. See the messages above." }
if (-not (Test-Path $exe)) { throw "Freefall installed, but $exe is missing." }

Set-Content -Path $stamp -Value $lock.commit -Encoding ascii
Write-Host "`nInstalled. Checking it with 'freefall doctor':"
& $exe doctor
Write-Host "`n(Missing API keys in the report above are fine: Zoha passes its own model settings to Freefall.)"
exit 0
