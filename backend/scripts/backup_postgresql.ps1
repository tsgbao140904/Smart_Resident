# Smart Residence Official PostgreSQL 17 Backup Script (Section 46)
# Uses dedicated least-privilege `sr_backup` role + pg_dump custom compressed format (-Fc) + SHA-256 manifest.
param(
    [string]$DatabaseName = "smart_residence",
    [string]$BackupDir = "",
    [int]$RetainCount = 14
)

$ErrorActionPreference = "Stop"
$BackendDir = Split-Path -Parent $PSScriptRoot
if (-not $BackupDir) { $BackupDir = Join-Path $BackendDir "data\backups" }
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null

# Load environment from backend/.env (NEVER hardcode passwords!)
$EnvPath = Join-Path $BackendDir ".env"
if (Test-Path $EnvPath) {
    foreach ($line in (Get-Content $EnvPath)) {
        if ($line -match "^([A-Z0-9_]+)=(.+)$") {
            [Environment]::SetEnvironmentVariable($matches[1], $matches[2], "Process")
        }
    }
}

$PgBin = if ($env:PG_BIN_DIR) { $env:PG_BIN_DIR } else { "D:\Program Files\PostgreSQL\17\bin" }
$PgDump = Join-Path $PgBin "pg_dump.exe"
$PgHost = if ($env:PG_HOST) { $env:PG_HOST } else { "127.0.0.1" }
$PgPort = if ($env:PG_PORT) { $env:PG_PORT } else { "5432" }
$PgUser = if ($env:BACKUP_DATABASE_USER) { $env:BACKUP_DATABASE_USER } else { "sr_backup" }
$env:PGPASSWORD = $env:BACKUP_DATABASE_PASSWORD

$Ts = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$OutFile = Join-Path $BackupDir "${DatabaseName}_${Ts}.pg.dump"

& $PgDump -h $PgHost -p $PgPort -U $PgUser -d $DatabaseName -Fc -Z 6 --no-owner --no-acl -f $OutFile
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed with exit code $LASTEXITCODE" }

$Hash = (Get-FileHash -Path $OutFile -Algorithm SHA256).Hash.ToLower()
$Size = (Get-Item $OutFile).Length
$Manifest = @{
    backup_id = [System.IO.Path]::GetFileNameWithoutExtension($OutFile)
    database = $DatabaseName
    created_utc = $Ts
    file_name = [System.IO.Path]::GetFileName($OutFile)
    size_bytes = $Size
    sha256 = $Hash
    pg_dump_version = (& $PgDump --version)
    role_used = $PgUser
} | ConvertTo-Json -Depth 4
$ManifestPath = "${OutFile}.manifest.json"
[System.IO.File]::WriteAllText($ManifestPath, $Manifest, [System.Text.UTF8Encoding]::new($false))

# Rotation policy (keep latest N backups)
$OldBackups = Get-ChildItem $BackupDir -Filter "${DatabaseName}_*.pg.dump" | Sort-Object LastWriteTime -Descending | Select-Object -Skip $RetainCount
foreach ($f in $OldBackups) {
    Remove-Item $f.FullName -Force -ErrorAction SilentlyContinue
    Remove-Item "$($f.FullName).manifest.json" -Force -ErrorAction SilentlyContinue
}

Write-Output "[PG BACKUP OK] $OutFile | $Size bytes | SHA-256=$Hash"
