<#
.SYNOPSIS
  Start the API (uvicorn, 127.0.0.1:8000) and the web app (Vite, 127.0.0.1:5173) in two windows.
.DESCRIPTION
  Each server runs in its own PowerShell window so its log stays visible; close the window to
  stop it. The database must already exist: run scripts\reset-db.ps1 first. Environment
  variables set in this shell (NSIMBE_DATABASE_URL etc.) are inherited by both windows.
  Usage:  powershell -File scripts\dev.ps1
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { throw "backend\.venv not found. Run scripts\setup.ps1 first." }
if (-not (Test-Path (Join-Path $Root 'frontend\node_modules'))) { throw "frontend\node_modules not found. Run scripts\setup.ps1 first." }

$api = "Set-Location '$Root\backend'; `$Host.UI.RawUI.WindowTitle = 'Nsimbe One API'; & '$Python' -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"
$web = "Set-Location '$Root\frontend'; `$Host.UI.RawUI.WindowTitle = 'Nsimbe One web'; npm run dev -- --host 127.0.0.1"
Start-Process powershell -ArgumentList '-NoExit', '-Command', $api
Start-Process powershell -ArgumentList '-NoExit', '-Command', $web

Write-Host "API:     http://127.0.0.1:8000  (health: http://127.0.0.1:8000/api/v1/health)"
Write-Host "Web app: http://127.0.0.1:5173"
