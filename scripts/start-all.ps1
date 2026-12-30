# Smart Residence — Portable Local Launcher (Windows PowerShell)
# Resolves all paths relative to repository root (ZERO hardcoded machine paths).
param(
    [string]$PythonExe = "",
    [switch]$WithMobile
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$WebDir = Join-Path $RepoRoot "management-web"
$MobileDir = Join-Path $RepoRoot "resident-mobile"

if (-not $PythonExe) {
    $candidates = @(
        (Join-Path $BackendDir ".venv\Scripts\python.exe"),
        (Join-Path $RepoRoot ".venv\Scripts\python.exe"),
        (Join-Path (Split-Path $RepoRoot -Parent) "04_mo_hinh_hoc_sau\.venv_cuda\Scripts\python.exe"),
        "python"
    )
    foreach ($c in $candidates) {
        if ($c -eq "python" -or (Test-Path $c)) {
            $PythonExe = $c
            break
        }
    }
}

Write-Host "[Smart Residence] Repo root : $RepoRoot" -ForegroundColor Cyan
Write-Host "[Smart Residence] Python    : $PythonExe" -ForegroundColor Cyan

# 1. Start FastAPI Backend
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$BackendDir'; & '$PythonExe' -m uvicorn app.main:app --host 0.0.0.0 --port 8000"

# 2. Start Management Web (React + Vite)
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$WebDir'; npm run dev"

# 3. Optional Resident Mobile (React Native + Expo)
if ($WithMobile) {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$MobileDir'; npx expo start"
}

Write-Host "[Smart Residence] Services launched." -ForegroundColor Green
Write-Host "  Backend API     : http://127.0.0.1:8000/api/health"
Write-Host "  Management Web  : http://localhost:5173"
if ($WithMobile) {
    Write-Host "  Resident Mobile : Expo Dev Server (port 8081)"
}
