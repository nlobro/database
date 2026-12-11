param(
    [string]$PgBin = 'C:\Program Files\PostgreSQL\18\bin',
    [ValidateRange(1024,65535)][int]$Port = 45487,
    [switch]$InitializeDatabase
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$data = Join-Path $project '.pgdata'
$log = Join-Path $project '.pglog'
$env:PGHOST = '127.0.0.1'
$env:PGPORT = [string]$Port
$env:PGDATABASE = 'retail_course'
$env:PGUSER = 'retail_lab'
$env:PGCLIENTENCODING = 'UTF8'
$env:PYTHONUTF8 = '1'

function Invoke-Pg {
    param([string]$Name, [string[]]$Arguments)
    & (Join-Path $PgBin ($Name + '.exe')) @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Name failed (exit code $LASTEXITCODE)" }
}

$envFile = Join-Path $project '.env'
if (-not $env:PGPASSWORD -and (Test-Path -LiteralPath $envFile)) {
    $passwordLine = Get-Content -Encoding UTF8 -LiteralPath $envFile |
        Where-Object { $_.StartsWith('PGPASSWORD=') } | Select-Object -First 1
    if ($passwordLine) { $env:PGPASSWORD = $passwordLine.Substring(11) }
}
if (-not $env:PGPASSWORD) {
    $securePassword = Read-Host 'PostgreSQL password for retail_lab (create or enter existing)' -AsSecureString
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
    try { $env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
}
if (-not $env:PGPASSWORD) { throw 'A non-empty password is required' }

if (-not (Test-Path -LiteralPath (Join-Path $data 'PG_VERSION'))) {
    $secret = [IO.Path]::GetTempFileName()
    try {
        [IO.File]::WriteAllText($secret, $env:PGPASSWORD, [Text.UTF8Encoding]::new($false))
        Invoke-Pg 'initdb' @('-D', $data, '-U', $env:PGUSER, '-A', 'scram-sha-256',
                            "--pwfile=$secret", '--locale=C', '-E', 'UTF8')
    }
    finally { Remove-Item -LiteralPath $secret -Force }
}

& (Join-Path $PgBin 'pg_ctl.exe') -D $data status *> $null
if ($LASTEXITCODE -ne 0) {
    Invoke-Pg 'pg_ctl' @('-D', $data, '-l', $log, '-o',
        "-p $Port -h 127.0.0.1 -c shared_preload_libraries=pg_stat_statements -c shared_buffers=256MB",
        '-w', 'start')
}

$psql = Join-Path $PgBin 'psql.exe'
# Compare process IDs so the check works with non-ASCII paths and different consoles.
$pidSql = "SELECT (regexp_match(encode(pg_read_binary_file('postmaster.pid', 0, 32), 'escape'), '^[0-9]+'))[1]"
$serverPid = & $psql -X -v ON_ERROR_STOP=1 -d postgres -Atc $pidSql
if ($LASTEXITCODE -ne 0) { throw 'Unable to connect to the project cluster. Verify the password and port.' }
$localPid = (Get-Content -LiteralPath (Join-Path $data 'postmaster.pid') -TotalCount 1).Trim()
if (-not $serverPid -or $serverPid -ne $localPid) { throw 'The selected port belongs to another PostgreSQL cluster.' }

if ($InitializeDatabase) {
    $exists = & $psql -X -v ON_ERROR_STOP=1 -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname='retail_course'"
    if ($LASTEXITCODE -ne 0) { throw 'Unable to inspect the local cluster. Verify the password and port.' }
    if ($exists -ne '1') { Invoke-Pg 'createdb' @('retail_course') }
    $arguments = @('-X', '-v', 'ON_ERROR_STOP=1', '-d', $env:PGDATABASE,
                   '-c', 'CREATE EXTENSION IF NOT EXISTS pg_stat_statements;')
    foreach ($name in @('schema.sql','views.sql','triggers_functions.sql','roles.sql')) {
        $arguments += @('-f', (Join-Path $project "sql\$name"))
    }
    Invoke-Pg 'psql' $arguments
}

Write-Host "PostgreSQL: $($env:PGHOST):$Port / $($env:PGDATABASE)"
