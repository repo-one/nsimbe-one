<#
.SYNOPSIS
  Rebuild the demo database: alembic upgrade head, then seed --reset.
.DESCRIPTION
  Targets data\db\nsimbe.sqlite3 unless NSIMBE_DATABASE_URL is set (for example
  sqlite:///C:/temp/scratch.sqlite3). The seed gives every synthetic user one shared password,
  read from NSIMBE_DEMO_PASSWORD (12+ characters). This script never sets or stores it:
    $env:NSIMBE_DEMO_PASSWORD = "<choose a local password, 12+ chars>"
  -DemoDate (YYYY-MM-DD) overrides the demonstration date for this run
  (default: NSIMBE_DEMO_DATE or 2026-11-16).
  Usage:  powershell -File scripts\reset-db.ps1 [-DemoDate 2026-11-16]
#>
[CmdletBinding()]
param(
  [ValidatePattern('^\d{4}-\d{2}-\d{2}$')]
  [string]$DemoDate
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Python = Join-Path $Backend '.venv\Scripts\python.exe'

if (-not (Test-Path $Python)) { throw "backend\.venv not found. Run scripts\setup.ps1 first." }
if (-not $env:NSIMBE_DEMO_PASSWORD -or $env:NSIMBE_DEMO_PASSWORD.Length -lt 12) {
  [Console]::Error.WriteLine("NSIMBE_DEMO_PASSWORD is not set (or is shorter than 12 characters). Set it in this shell, e.g.:`n" +
    '  $env:NSIMBE_DEMO_PASSWORD = "<choose a local password, 12+ chars>"')
  exit 2
}

$target = if ($env:NSIMBE_DATABASE_URL) { $env:NSIMBE_DATABASE_URL } else { 'data\db\nsimbe.sqlite3 (default)' }
Write-Host "Database: $target"

Push-Location $Backend
try {
  & $Python -m alembic upgrade head
  if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head failed (exit $LASTEXITCODE)" }
  $seedArgs = @('-m', 'app.demo_data.seed', '--reset')
  if ($DemoDate) { $seedArgs += @('--demo-date', $DemoDate) }
  & $Python @seedArgs
  if ($LASTEXITCODE -ne 0) { throw "seed failed (exit $LASTEXITCODE)" }
} finally { Pop-Location }
