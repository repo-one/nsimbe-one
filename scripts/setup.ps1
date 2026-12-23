<#
.SYNOPSIS
  Prepare a fresh checkout: Python venv, backend dependencies, frontend dependencies.
.DESCRIPTION
  Idempotent. Creates backend\.venv with a Python 3.13 interpreter you name (on Windows, avoid the
  bare `python` on PATH if it is the Microsoft Store stub), installs backend\requirements.txt into it, runs
  `npm ci` in frontend\, then prints the tool versions in use.
  Usage (from anywhere):  powershell -File scripts\setup.ps1 -BasePython <path to python.exe 3.13>
  or set $env:NSIMBE_BASE_PYTHON to that path first. Without either, `py -3.13` is used if present.
#>
[CmdletBinding()]
param(
  [string]$BasePython = $env:NSIMBE_BASE_PYTHON
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $Root 'backend\.venv\Scripts\python.exe'

function Invoke-Checked([string]$What, [scriptblock]$Block) {
  & $Block
  if ($LASTEXITCODE -ne 0) { throw "$What failed with exit code $LASTEXITCODE" }
}

if (-not $BasePython) {
  $launcher = Get-Command py -ErrorAction SilentlyContinue
  if ($launcher) { try { $BasePython = (& py -3.13 -c 'import sys; print(sys.executable)' 2>$null) } catch { $BasePython = $null } }
}
if (-not $BasePython -or -not (Test-Path $BasePython)) {
  throw "Base Python 3.13 not found ('$BasePython'). Pass -BasePython <path> or set NSIMBE_BASE_PYTHON."
}

if (Test-Path $VenvPython) {
  Write-Host "backend\.venv already exists; reusing it."
} else {
  Write-Host "Creating backend\.venv with $BasePython"
  Invoke-Checked 'venv creation' { & $BasePython -m venv (Join-Path $Root 'backend\.venv') }
}

Write-Host "Installing backend requirements"
Invoke-Checked 'pip install' { & $VenvPython -m pip install --disable-pip-version-check -r (Join-Path $Root 'backend\requirements.txt') }

Write-Host "Installing frontend dependencies (npm ci)"
Push-Location (Join-Path $Root 'frontend')
try { Invoke-Checked 'npm ci' { npm ci } } finally { Pop-Location }

Write-Host ""
& (Join-Path $PSScriptRoot 'versions.ps1')
