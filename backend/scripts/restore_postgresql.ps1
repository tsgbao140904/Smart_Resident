# Smart Residence Official PostgreSQL 17 Restore Script (Section 46)
# Verifies SHA-256 checksum BEFORE restoring into target database via pg_restore!
param(
    [Parameter(Mandatory=$true)][string]$DumpFile,
    [Parameter(Mandatory=$true)][string]$TargetDatabase,
    [switch]$CleanExisting
)

$ErrorActionPreference = "Stop"
$BackendDir = Split-Path -Parent $PSScriptRoot
$EnvPath = Join-Path $BackendDir ".env"
if (Test-Path $EnvPath) {
    foreach ($line in (Get-Content $EnvPath)) {
        if ($line -match "^([A-Z0-9_]+)=(.+)$") {
            [Environment]::SetEnvironmentVariable($matches[1], $matches[2], "Process")
        }
    }
}

if (-not (Test-Path $DumpFile)) { throw "Backup dump not found: $DumpFile" }
$ManifestPath = "${DumpFile}.manifest.json"
if (Test-Path $ManifestPath) {
    $Man = Get-Content $ManifestPath -Raw | ConvertFrom-Json
    $ActualHash = (Get-FileHash -Path $DumpFile -Algorithm SHA256).Hash.ToLower()
    if ($ActualHash -ne $Man.sha256) {
        throw "BACKUP SHA-256 MISMATCH! Expected $($Man.sha256), got $ActualHash"
    }
    Write-Output "[VERIFIED SHA-256] $ActualHash"
}

$PgBin = if ($env:PG_BIN_DIR) { $env:PG_BIN_DIR } else { "D:\Program Files\PostgreSQL\17\bin" }
$PgRestore = Join-Path $PgBin "pg_restore.exe"
$PgHost = if ($env:PG_HOST) { $env:PG_HOST } else { "127.0.0.1" }
$PgPort = if ($env:PG_PORT) { $env:PG_PORT } else { "5432" }

# Extract migrator credentials from MIGRATION_DATABASE_URL
if ($env:MIGRATION_DATABASE_URL -match "://([^:]+):([^@]+)@") {
    $PgUser = $matches[1]
    $env:PGPASSWORD = $matches[2]
} else {
    throw "MIGRATION_DATABASE_URL missing or malformed in .env"
}

$ArgsList = @("-h", $PgHost, "-p", $PgPort, "-U", $PgUser, "-d", $TargetDatabase, "--no-owner", "--no-acl", "--single-transaction")
if ($CleanExisting) { $ArgsList += @("--clean", "--if-exists") }
$ArgsList += $DumpFile

& $PgRestore @ArgsList
if ($LASTEXITCODE -ne 0) { throw "pg_restore failed with exit code $LASTEXITCODE" }
Write-Output "[PG RESTORE OK] Restored $DumpFile -> $TargetDatabase cleanly!"
