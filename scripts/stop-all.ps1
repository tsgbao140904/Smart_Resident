# Smart Residence — Safe Local Stop Script (only stops uvicorn/vite/expo bound to local dev ports)
$ErrorActionPreference = "SilentlyContinue"
$ports = @(8000, 5173, 8081)
foreach ($p in $ports) {
    $conns = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        $proc = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
        if ($proc -and $proc.ProcessName -in @("python", "node")) {
            Write-Host "Stopping $($proc.ProcessName) (PID $($proc.Id)) on port $p..." -ForegroundColor Yellow
            Stop-Process -Id $proc.Id -Force
        }
    }
}
Write-Host "[Smart Residence] Dev servers stopped. PostgreSQL was NOT touched." -ForegroundColor Green
