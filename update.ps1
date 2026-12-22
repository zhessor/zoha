# Update Zoha to the newest version. Close Zoha first (right-click her tray icon > Quit), then run:
#   powershell -ExecutionPolicy Bypass -File update.ps1
#
# It gets the new code, installs new packages, and lists new settings. Your .env, your data folder and your own plugins
# are kept. It never overwrites a file you changed: it stops and tells you instead.
param([switch]$AfterPull)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Get-ZohaVersion { ((Get-Content "zoha\__init__.py" -Raw) -replace '(?s).*__version__\s*=\s*"([^"]+)".*', '$1').Trim() }

if (-not $AfterPull) {
    if (-not (Get-Command git -ErrorAction SilentlyContinue) -or -not (Test-Path ".git")) {
        Write-Host "This folder wasn't made with 'git clone', so it can't update itself." -ForegroundColor Yellow
        Write-Host "See 'If you downloaded the ZIP' in docs/updating.md. It takes two minutes."
        exit 1
    }
    $branch = (& git rev-parse --abbrev-ref HEAD).Trim()
    if ($branch -ne "main") {
        Write-Host "You're on the branch '$branch'. Run 'git checkout main' first, then this again." -ForegroundColor Yellow
        exit 1
    }
    $changed = @(& git status --porcelain --untracked-files=no)
    if ($changed.Count -gt 0) {
        Write-Host "You changed these files, so nothing was updated:" -ForegroundColor Yellow
        $changed | ForEach-Object { Write-Host "  $_" }
        Write-Host "To keep your changes:  git stash   then run this again, then   git stash pop"
        exit 1
    }
    $before = Get-ZohaVersion
    Write-Host "Getting the newest version..." -ForegroundColor Cyan
    & git pull --ff-only origin main
    if ($LASTEXITCODE -ne 0) { Write-Host "Couldn't get the update. Check your internet and the message above." -ForegroundColor Red; exit 1 }
    Write-Host ("Zoha {0} -> {1}" -f $before, (Get-ZohaVersion)) -ForegroundColor Green
    & (Join-Path $PSScriptRoot "update.ps1") -AfterPull      # the rest runs from the new copy of this file
    exit $LASTEXITCODE
}

$py = Join-Path "venv" (Join-Path "Scripts" "python.exe")
if (-not (Test-Path $py)) { $py = "python" }

Write-Host "Installing new packages..." -ForegroundColor Cyan
& $py -m pip install -q -r requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Host "A package didn't install. Is Zoha still open? Close her and run this again." -ForegroundColor Red; exit 1 }

& $py -c "import importlib.util as u, sys; sys.exit(0 if u.find_spec('pyaec') or u.find_spec('mcp') else 1)"
$extras = ($LASTEXITCODE -eq 0)
if (-not $extras) {
    $extras = (Read-Host "Install the optional extras (ignores music from your speakers, adds MCP tools)? (y/n)") -match "^[yY]"
}
if ($extras) {
    & $py -m pip install -q -r requirements-extras.txt
    if ($LASTEXITCODE -ne 0) { Write-Host "The extras didn't install. Zoha works without them." -ForegroundColor Yellow }
}

# The screen agent is pinned to one version; reinstall it only when that pin moved
$stamp = Join-Path ".helpers" (Join-Path "freefall" "installed.txt")
if (Test-Path $stamp) {
    $want = (Get-Content (Join-Path "helpers" "freefall.lock.json") -Raw | ConvertFrom-Json).commit
    if ((Get-Content $stamp -Raw).Trim() -ne $want) { & (Join-Path "scripts" "install_freefall.ps1") -Force }
}

if (Test-Path ".env") { & $py (Join-Path "scripts" "update_env.py") }

Write-Host ""
Write-Host ("Done. You're on Zoha {0}. What's new: CHANGELOG.md" -f (Get-ZohaVersion)) -ForegroundColor Green
Write-Host "Start her with:  $py gui.py"
exit 0
