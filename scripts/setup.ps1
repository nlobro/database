param(
    [string]$PgBin = 'C:\Program Files\PostgreSQL\18\bin',
    [ValidateRange(1024,65535)][int]$Port = 45487,
    [string]$Archive
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$python = Join-Path $project '.venv\Scripts\python.exe'
$psql = Join-Path $PgBin 'psql.exe'

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable failed (exit code $LASTEXITCODE)" }
}

if (-not (Test-Path -LiteralPath $python)) {
    Invoke-Checked 'py.exe' @('-3.12', '-m', 'venv', (Join-Path $project '.venv'))
}
Invoke-Checked $python @('-m', 'pip', 'install', '-r', (Join-Path $project 'requirements.txt'))

& (Join-Path $PSScriptRoot 'start_local.ps1') -PgBin $PgBin -Port $Port -InitializeDatabase
$load = @((Join-Path $project 'python\load_dataset.py'))
if ($Archive) { $load += @('--archive', (Resolve-Path -LiteralPath $Archive).Path) }
else { $load += '--download' }
Invoke-Checked $python $load
Invoke-Checked $psql @('-X', '-v', 'ON_ERROR_STOP=1', '-f', (Join-Path $project 'sql\indexes.sql'))
Invoke-Checked $python @((Join-Path $project 'python\validate_data.py'))
