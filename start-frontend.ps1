# Start frontend (run in Terminal 2 AFTER backend is up)
Set-Location $PSScriptRoot\frontend
if (-not (Test-Path .\node_modules)) { npm install }

# Kill stale Vite on 5173 if present
$p = Get-NetTCPConnection -LocalPort 5173 -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty OwningProcess
if ($p) {
    Write-Host "Stopping old process on port 5173 (PID $p)"
    Stop-Process -Id $p -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
}

Write-Host "Waiting for backend..."
for ($i = 0; $i -lt 15; $i++) {
    try {
        $r = Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/ready" -UseBasicParsing -TimeoutSec 2
        if ($r.StatusCode -eq 200) { break }
    } catch { Start-Sleep -Seconds 1 }
}

Write-Host "Starting dashboard on http://localhost:5173"
npm run dev
