<#
.SYNOPSIS
  Print the environment versions in one table (Python, Node, npm, git, SQLite, Edge).
.DESCRIPTION
  Reads each version from the real tool; a tool that is missing shows "not found".
  Python and SQLite come from backend\.venv when it exists, otherwise from NSIMBE_BASE_PYTHON if set.
  Usage:  powershell -File scripts\versions.ps1
#>
$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot
$BasePython = $env:NSIMBE_BASE_PYTHON
$Venv = Join-Path $Root 'backend\.venv\Scripts\python.exe'
$Py = if (Test-Path $Venv) { $Venv } elseif ($BasePython -and (Test-Path $BasePython)) { $BasePython } else { $null }

function Get-Version([scriptblock]$Block) {
  try { $out = & $Block 2>$null; if ($out) { return (($out | Select-Object -First 1) -as [string]).Trim() } } catch { }
  return 'not found'
}

$edge = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
$rows = @(
  [pscustomobject]@{ Tool = 'Python'; Version = if ($Py) { Get-Version { & $Py --version } } else { 'not found' } },
  [pscustomobject]@{ Tool = 'SQLite (library)'; Version = if ($Py) { Get-Version { & $Py -c 'import sqlite3; print(sqlite3.sqlite_version)' } } else { 'not found' } },
  [pscustomobject]@{ Tool = 'Node'; Version = Get-Version { node --version } },
  [pscustomobject]@{ Tool = 'npm'; Version = Get-Version { npm --version } },
  [pscustomobject]@{ Tool = 'git'; Version = Get-Version { git --version } },
  [pscustomobject]@{ Tool = 'Microsoft Edge'; Version = if (Test-Path $edge) { (Get-Item $edge).VersionInfo.ProductVersion } else { 'not found' } }
)
$rows | Format-Table -AutoSize
